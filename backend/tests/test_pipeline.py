"""Collect, analyse and read back through the API, on a real database."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from saturn.analysis.sentiment import Feeling
from saturn.api.main import api
from saturn.cli import _run
from saturn.db.models import RawPage, Review, Run, Subject
from saturn.jobs import pipeline, queue
from saturn.scraping.fetcher import SourceError
from saturn.sources.base import Found, Page, RawReview
from saturn.sources.registry import SOURCES
from saturn.trust import ai_text

START = datetime(2026, 3, 1, tzinfo=UTC)
PITCH = "Absolutely the best purchase I have made this year, everyone should own a copy"


def make_reviews() -> list[RawReview]:
    honest = [
        RawReview(
            f"h{n}",
            f"Level {n} was {'fun' if n % 4 else 'bad'}, I reached stage {n * 7}.",
            f"author{n}",
            rating=float(n % 4 != 0),
            language="english",
            written_at=START + timedelta(hours=9 * n),
            meta={"minutes_at_review": 600, "author_reviews": 12},
        )
        for n in range(40)
    ]
    copied = [
        RawReview(
            f"c{n}",
            PITCH,
            f"farm{n}",
            rating=1.0,
            language="english",
            written_at=START + timedelta(days=3, minutes=n),
            meta={"minutes_at_review": 2, "author_reviews": 1},
        )
        for n in range(5)
    ]
    return honest + copied


class FakeSteam:
    name, label, kind, continuous = "steam", "Steam", "reviews", True
    reviews: list[RawReview] = []

    def match(self, query):
        return query if query.isdigit() else None

    def lookup(self, fetcher, external_id):
        return Found(external_id, "Test Game", "https://store.steampowered.com/app/1/")

    def search(self, fetcher, query):
        return [Found("1", "Test Game")]

    def pages(self, fetcher, external_id, limit):
        for start in range(0, len(self.reviews), 20):
            yield Page("u", "{}", self.reviews[start : start + 20], {"positive": 90, "negative": 10})


@pytest.fixture
def steam(monkeypatch):
    fake = FakeSteam()
    fake.reviews = make_reviews()
    monkeypatch.setitem(SOURCES, "steam", fake)
    monkeypatch.setattr(
        pipeline.sentiment,
        "analyse",
        lambda texts, progress=None: [
            Feeling("negative", -0.6, 0.8) if "bad" in t else Feeling("positive", 0.6, 0.8) for t in texts
        ],
    )
    monkeypatch.setattr(ai_text, "score", lambda items: [None] * len(items))
    return fake


@pytest.fixture
def client(session):
    with TestClient(api) as client:
        yield client


def analyse(client, session) -> dict:
    run = client.post("/api/analyses", json={"query": "1", "limit": 100}).json()
    pipeline.execute(session, session.get(Run, run["id"]))
    return run


def test_from_link_to_evidence(client, session, steam):
    run = analyse(client, session)
    product = client.get(f"/api/subjects/{run['subject_id']}").json()
    overview = product["overview"]

    assert product["run"]["status"] == "done"
    assert overview["total"] == 45
    assert overview["positive_share"] == pytest.approx(35 / 45)
    # Leaving out the five copied reviews must lower the score to the honest 30 of 40.
    assert overview["tiers"]["strong"] == 5
    assert overview["trusted"]["positive_share"] == pytest.approx(30 / 40)
    assert sum(p["count"] for p in overview["trend"]["points"]) == 45
    assert [c["authors"] for c in product["trust"]["clusters"]] == [5]

    url = f"/api/subjects/{run['subject_id']}/reviews"
    flagged = client.get(url, params={"tier": "strong"}).json()
    assert flagged["total"] == 5
    assert {s["code"] for s in flagged["items"][0]["trust"]["signals"]} >= {"copied_text", "barely_used"}
    assert client.get(url, params={"signal": "copied_text"}).json()["total"] == 5
    assert client.get(url, params={"cluster": 1}).json()["total"] == 5
    assert client.get(url, params={"sentiment": "negative"}).json()["total"] == 10
    assert client.get(url, params={"q": "%"}).json()["total"] == 0


def test_ring_points_open_their_reviews(client, session, steam):
    run = analyse(client, session)
    points = client.get(f"/api/subjects/{run['subject_id']}/ring").json()
    assert len(points) == 45
    key, _, score, tier = next(p for p in points if p[3] == "strong")
    review = client.get(f"/api/reviews/{key}").json()
    assert (review["trust"]["tier"], review["sentiment"]["score"], review["text"]) == (tier, score, PITCH)


def test_every_signal_count_matches_its_filter(client, session, steam):
    run = analyse(client, session)
    signals = client.get(f"/api/subjects/{run['subject_id']}").json()["trust"]["signals"]
    for code, expected in signals.items():
        found = client.get(f"/api/subjects/{run['subject_id']}/reviews", params={"signal": code}).json()
        assert found["total"] == expected, code


def test_second_run_adds_only_new_reviews(client, session, steam):
    analyse(client, session)
    steam.reviews = [*steam.reviews, RawReview("new", "A new and decent review.", "z", rating=1.0)]
    run = analyse(client, session)
    view = client.get(f"/api/runs/{run['id']}").json()
    assert (view["fetched"], view["added"]) == (46, 1)
    assert session.scalar(select(func.count(Review.id))) == 46
    assert session.scalar(select(func.count(Subject.id))) == 1


def test_one_active_run_per_product(client, session, steam):
    first = client.post("/api/analyses", json={"query": "1"}).json()
    second = client.post("/api/analyses", json={"query": "1"}).json()
    assert first["id"] == second["id"]


def test_no_reviews_is_reported_as_a_failure(client, session, steam):
    steam.reviews = []
    run = client.post("/api/analyses", json={"query": "1"}).json()
    with pytest.raises(SourceError, match="no reviews"):
        pipeline.execute(session, session.get(Run, run["id"]))


def test_reviewer_page(client, session, steam):
    analyse(client, session)
    profile = client.get("/api/reviewers/farm1").json()
    assert (profile["collected"], profile["products"], profile["flagged"]) == (1, 1, 1)
    assert client.get("/api/reviewers/nobody").status_code == 404


def test_bad_input(client, session, steam):
    assert client.post("/api/analyses", json={"query": "a kettle"}).status_code == 422
    assert client.post("/api/analyses", json={"query": " "}).status_code == 422
    assert client.get("/api/subjects/999").status_code == 404


def test_raw_pages_are_kept(client, session, steam):
    analyse(client, session)
    assert session.scalar(select(func.count(RawPage.id))) == 3


def work() -> None:
    """Run every waiting job on a real worker, then stop."""

    async def run():
        async with queue.app.open_async():
            await queue.app.run_worker_async(wait=False, install_signal_handlers=False)

    _run(run())


def test_the_worker_finishes_a_queued_run(client, session, steam):
    run = client.post("/api/analyses", json={"query": "1", "limit": 100}).json()
    work()
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "done"


def test_the_worker_reports_a_failed_source(client, session, steam):
    steam.reviews = []
    run = client.post("/api/analyses", json={"query": "1"}).json()
    work()
    view = client.get(f"/api/runs/{run['id']}").json()
    assert (view["status"], view["error"]) == ("failed", "Steam returned no reviews for this product.")


def test_text_check_goes_through_the_worker(client, session, steam):
    check = client.post("/api/checks", json={"text": "Use my code SAVE20 \x00 now"}).json()
    assert client.get(f"/api/checks/{check['id']}").json()["done"] is False
    work()
    result = client.get(f"/api/checks/{check['id']}").json()["result"]
    assert [s["code"] for s in result["signals"]] == ["promotion"]


def test_a_run_whose_worker_died_is_picked_up_again(client, session, steam):
    run = client.post("/api/analyses", json={"query": "1", "limit": 100}).json()
    session.execute(text("UPDATE procrastinate_jobs SET status = 'doing', worker_id = NULL"))
    session.execute(text("UPDATE runs SET status = 'running'"))
    session.commit()

    async def recover():
        async with queue.app.open_async():
            await queue.recover(0)

    _run(recover())
    work()
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "done"


def test_a_run_without_a_job_does_not_block_its_product(client, session, steam):
    run = client.post("/api/analyses", json={"query": "1"}).json()
    session.execute(text("DELETE FROM procrastinate_jobs"))
    session.commit()
    queue.close_orphans()
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "failed"
    assert client.post("/api/analyses", json={"query": "1"}).json()["id"] != run["id"]


def test_an_edited_review_is_scored_again(client, session, steam):
    analyse(client, session)
    edited = replace(steam.reviews[1], body="Now it is bad and I regret it.", rating=0.0)
    steam.reviews = [steam.reviews[0], edited, *steam.reviews[2:]]
    run = analyse(client, session)
    url = f"/api/subjects/{run['subject_id']}/reviews"
    item = client.get(url, params={"q": "regret"}).json()["items"][0]
    assert (item["rating"], item["sentiment"]["label"]) == (0.0, "negative")
    assert client.get(f"/api/runs/{run['id']}").json()["added"] == 0


def test_both_scores_describe_the_same_reviews(client, session, steam):
    run = analyse(client, session)
    late = [RawReview(f"late{n}", f"Not assessed yet {n}", f"l{n}", rating=0.0) for n in range(50)]
    pipeline.save(session, run["subject_id"], late)
    session.commit()
    overview = client.get(f"/api/subjects/{run['subject_id']}").json()["overview"]
    assert overview["waiting"] == 50
    assert overview["positive_share"] == pytest.approx(35 / 45)


def test_events_end_with_the_run(client, session, steam):
    run = analyse(client, session)
    lines = [line for line in client.get(f"/api/runs/{run['id']}/events").text.splitlines() if line]
    assert json.loads(lines[-1].removeprefix("data: "))["status"] == "done"
