"""On a public server, strangers can read everything but only the owner can make it collect."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from saturn.api import main
from saturn.api.main import api
from saturn.config import settings
from saturn.db.models import Question, Subject


@pytest.fixture
def client(session):
    with TestClient(api) as client:
        yield client


@pytest.fixture
def public(monkeypatch):
    monkeypatch.setattr(settings(), "owner_key", "owner-secret")


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "/api/analyses", {"query": "https://store.steampowered.com/app/620/", "limit": 100}),
        ("get", "/api/search?q=portal", None),
    ],
)
def test_strangers_cannot_make_a_public_server_collect(client, public, method, path, body):
    for key in ({}, {"X-Saturn-Owner": "a guess"}):
        answer = client.request(method, path, json=body, headers=key)
        assert answer.status_code == 403
        assert "owner" in answer.json()["detail"]


def test_strangers_cannot_upload_to_a_public_server(client, public):
    sent = client.post("/api/files", files={"file": ("reviews.csv", b"text\nGood kettle", "text/csv")})
    assert sent.status_code == 403


def test_the_owner_key_opens_collection(client, public, monkeypatch):
    monkeypatch.setattr(main.registry, "match", lambda query: None)  # stop before any fetching
    answer = client.post(
        "/api/analyses", json={"query": "nothing", "limit": 100}, headers={"X-Saturn-Owner": "owner-secret"}
    )
    assert answer.status_code == 422


def test_without_an_owner_key_nothing_is_locked(client, monkeypatch):
    monkeypatch.setattr(main.registry, "match", lambda query: None)
    assert client.post("/api/analyses", json={"query": "nothing", "limit": 100}).status_code == 422


def test_questions_stop_piling_up_while_the_worker_is_away(client, session, public):
    subject = Subject(source="file", external_id="kettle", name="Kettle")
    session.add(subject)
    session.flush()
    session.add_all(Question(subject_id=subject.id, text=f"Question {n}?") for n in range(main.WAITING))
    session.commit()
    asked = client.post(f"/api/subjects/{subject.id}/questions", json={"text": "Is it loud?"})
    assert asked.status_code == 429


def test_health_says_whether_the_analysis_machine_is_online(client, session, public):
    assert client.get("/api/health").json() == {"ok": True, "owner_required": True, "worker_online": False}
    session.execute(
        text("insert into procrastinate_workers (last_heartbeat) values (:at)"), {"at": datetime.now(UTC)}
    )
    session.commit()
    assert client.get("/api/health").json()["worker_online"] is True
    session.execute(
        text("update procrastinate_workers set last_heartbeat = :at"),
        {"at": datetime.now(UTC) - timedelta(minutes=5)},
    )
    session.commit()
    assert client.get("/api/health").json()["worker_online"] is False
