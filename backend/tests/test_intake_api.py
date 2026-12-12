"""Pages and files sent by the user, and the safety report, through the API on a real database."""

import base64
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from saturn.analysis.sentiment import Feeling
from saturn.api.main import MAX_UPLOAD, api
from saturn.db.models import OfficialRecord, RawPage, Review, Run
from saturn.jobs import pipeline
from saturn.safety import hazards, records, store
from saturn.scraping.fetcher import SourceError
from saturn.sources.base import Found, Page, RawReview
from saturn.sources.registry import SOURCES
from saturn.trust import ai_text

PAGE = (Path(__file__).parent / "pages" / "metacritic_movie.html").read_text(encoding="utf8")
LINK = "https://www.metacritic.com/movie/dune-part-two/user-reviews/"
TOKEN = {"X-Saturn-Token": "test-token"}
CAPTURE = {"url": LINK, "html": PAGE}


@pytest.fixture
def client(session, monkeypatch):
    calm = Feeling("neutral", 0.0, 0.5)
    monkeypatch.setattr(pipeline.sentiment, "analyse", lambda texts, progress=None: [calm] * len(texts))
    monkeypatch.setattr(ai_text, "score", lambda items: [None] * len(items))
    monkeypatch.setattr(hazards, "entailment", lambda texts: [0.99 if "burned" in t else 0.0 for t in texts])
    with TestClient(api) as client:
        yield client


def finish(session, subject_id: int) -> None:
    run = session.scalar(select(Run).where(Run.subject_id == subject_id).order_by(Run.id.desc()))
    pipeline.execute(session, run)


def test_a_captured_page_becomes_a_product(client, session):
    reply = client.post("/api/captures", json=CAPTURE, headers=TOKEN)
    assert reply.status_code == 202
    body = reply.json()
    assert body["found"] == body["added"] > 0
    finish(session, body["subject_id"])
    product = client.get(f"/api/subjects/{body['subject_id']}").json()
    assert (product["run"]["status"], product["overview"]["total"]) == ("done", body["found"])
    assert product["source_label"] == "metacritic.com"
    # The page may name the person who sent it, so it must not be kept.
    assert session.scalar(select(func.count(RawPage.id))) == 0
    assert client.post("/api/captures", json=CAPTURE, headers=TOKEN).json()["added"] == 0


def test_reviews_without_a_rating_do_not_count_as_negative(client, session):
    def sent(name: str, text: str) -> dict:
        body = {"name": name, "content": base64.b64encode(text.encode()).decode()}
        subject_id = client.post("/api/files", json=body).json()["subject_id"]
        finish(session, subject_id)
        listed = {s["id"]: s for s in client.get("/api/subjects").json()}[subject_id]
        page = client.get(f"/api/subjects/{subject_id}").json()["overview"]
        return {"list": listed["positive_share"], "page": page["positive_share"]}

    unrated = "text\nIt stopped working after a week\nThe lid does not close\n"
    assert sent("unrated.csv", unrated) == {"list": None, "page": None}
    mixed = "text,rating\nGreat kettle and it boils fast,5\nIt is fine I suppose,3\nNo stars from me,\n"
    assert sent("mixed.csv", mixed) == {"list": 0.5, "page": 0.5}


def test_captures_need_the_token(client, session):
    for headers in ({}, {"X-Saturn-Token": "wrong"}):
        assert client.post("/api/captures", json=CAPTURE, headers=headers).status_code == 401
    assert session.scalar(select(func.count(Review.id))) == 0


def test_a_page_without_reviews_says_so(client):
    reply = client.post("/api/captures", json={"url": LINK, "html": "<p>hello</p>"}, headers=TOKEN)
    assert (reply.status_code, reply.json()["detail"]) == (422, "No reviews were found in the page.")


def test_uploads_are_limited_and_must_be_json(client):
    huge = b'{"name": "a.csv", "content": "' + b"A" * MAX_UPLOAD + b'"}'
    json_type, text_type = {"content-type": "application/json"}, {"content-type": "text/plain"}
    assert client.post("/api/files", content=huge, headers=json_type).status_code == 413
    # A form on another website can send this type without asking; JSON it cannot.
    assert client.post("/api/files", content=b"{}", headers=text_type).status_code == 415


def test_other_host_names_are_refused(client):
    assert client.get("/api/subjects", headers={"host": "attacker.example"}).status_code == 400


def test_a_file_becomes_a_product(client):
    text = "text,rating,date\nGreat kettle and it boils fast,5,2026-01-04\nIt burned my hand,1,2026-01-09\n"
    body = {"name": "kettle.csv", "content": base64.b64encode(text.encode()).decode()}
    reply = client.post("/api/files", json=body).json()
    assert (reply["name"], reply["found"]) == ("kettle", 2)


class Kettles:
    name, label, kind, continuous = "web", "Web page", "reviews", False

    def match(self, query):
        return query if query.startswith("http") else None

    def lookup(self, fetcher, external_id):
        return Found(external_id, "Acme Kettle", external_id)

    def search(self, fetcher, query):
        return []

    def pages(self, fetcher, external_id, limit):
        harm = ["burned my hand", "burned my arm", "burned the kids"]
        reviews = [
            RawReview(
                str(n),
                f"Day {n}: the handle {text}.",
                f"author{n}",
                rating=0.0,
                language="en",
                written_at=datetime(2026, 1, 1 + 10 * n, tzinfo=UTC),
            )
            for n, text in enumerate(harm)
        ]
        yield Page("u", "[]", reviews)


@pytest.fixture
def recall(monkeypatch):
    monkeypatch.setitem(SOURCES, "web", Kettles())
    found = records.Record(
        "CPSC", "1", date(2026, 2, 1), "Acme Kettles Recalled", "Burns", ["fire"], "u", "possible"
    )
    answers = [records.Lookup([found]), records.Lookup(error="Could not check CPSC recalls: down.")]
    monkeypatch.setattr(store, "_recalls", lambda subject: answers.pop(0))


def analyse(client, session) -> int:
    run = client.post("/api/analyses", json={"query": "https://shop.example/kettle"}).json()
    pipeline.execute(session, session.get(Run, run["id"]))
    return run["subject_id"]


def test_safety_report_and_a_failed_lookup_keeps_old_recalls(client, session, recall):
    subject = analyse(client, session)
    report = client.get(f"/api/subjects/{subject}/safety").json()
    group = report["hazards"][0]
    assert (group["category"], group["level"], group["independent"]) == ("fire", "repeated", 3)
    assert group["possible_record_ids"] == ["1"]  # a name match never makes a hazard official
    assert report["records_error"] is None
    burns = client.get(f"/api/subjects/{subject}/reviews?hazard=fire").json()
    assert sorted(r["id"] for r in burns["items"]) == sorted(group["review_ids"])
    assert client.get(f"/api/subjects/{subject}/reviews?hazard=shock").json()["total"] == 0

    analyse(client, session)
    report = client.get(f"/api/subjects/{subject}/safety").json()
    assert report["records_error"].startswith("Could not check")
    assert [r["record_id"] for r in report["records"]] == ["1"]
    assert session.scalar(select(func.count(OfficialRecord.id))) == 1


def test_one_broken_source_does_not_hide_the_others(client, monkeypatch):
    def fail(fetcher, query):
        raise SourceError("down")

    monkeypatch.setattr(SOURCES["steam"], "search", fail)
    monkeypatch.setattr(SOURCES["vehicles"], "search", lambda fetcher, query: [Found("1", "2022 CAR")])
    assert [i["name"] for i in client.get("/api/search?q=car").json()] == ["2022 CAR"]
    monkeypatch.setattr(SOURCES["vehicles"], "search", fail)
    assert client.get("/api/search?q=car").status_code == 502
