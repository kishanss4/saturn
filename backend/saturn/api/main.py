import asyncio
import json
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, BeforeValidator, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload
from starlette.concurrency import run_in_threadpool

from saturn.config import ROOT, settings
from saturn.db.models import Review, Run, Sentiment, Subject, TextCheck, Trust
from saturn.db.session import get_session, open_session
from saturn.insights import overview
from saturn.jobs import queue
from saturn.scraping.fetcher import Fetcher, SourceError
from saturn.sources import registry
from saturn.sources.base import clean

ACTIVE = ("queued", "running")


@asynccontextmanager
async def lifespan(_: FastAPI):
    sync_app = queue.app.with_connector(queue.app.connector.get_sync_connector())
    with sync_app.open():
        yield {"queue": sync_app}


api = FastAPI(title="SATURN", lifespan=lifespan)
Db = Annotated[Session, Depends(get_session)]


def defer(session: Session, task, **arguments) -> None:
    """Queue the job and commit, together, so neither can exist without the other."""
    connection = session.connection().connection.driver_connection
    task.configure(connection=connection).defer(**arguments)
    session.commit()


def cleaned(text: str) -> str:
    return clean(text).strip()


CleanText = Annotated[str, BeforeValidator(cleaned)]


class AnalysisRequest(BaseModel):
    query: Annotated[CleanText, StringConstraints(min_length=1, max_length=500)]
    limit: int = Field(1000, ge=10)


class CheckRequest(BaseModel):
    text: Annotated[CleanText, StringConstraints(min_length=1, max_length=10_000)]


def found(session: Session, table, key: int):
    row = session.get(table, key)
    if row is None:
        raise HTTPException(404, "Not found.")
    return row


@api.get("/api/health")
def health(session: Db):
    session.execute(select(1))
    return {"ok": True}


@api.get("/api/search")
def search(q: Annotated[str, Query(min_length=2, max_length=100)]):
    with Fetcher() as fetcher:
        try:
            return [
                {"source": source.name, "source_label": source.label, **item.__dict__}
                for source in registry.SOURCES.values()
                for item in source.search(fetcher, q)[:8]
            ]
        except SourceError as error:
            raise HTTPException(502, str(error)) from error


@api.post("/api/analyses", status_code=202)
def start(request: AnalysisRequest, session: Db):
    matched = registry.match(request.query)
    if not matched:
        raise HTTPException(422, "Paste a Steam store link, or search for a game and pick it from the list.")
    source, external_id = matched
    with Fetcher() as fetcher:
        try:
            info = source.lookup(fetcher, external_id)
        except SourceError as error:
            raise HTTPException(502, str(error)) from error
    details = {"name": info.name, "url": info.url, "image_url": info.image_url}
    subject_id = session.scalar(
        insert(Subject)
        .values(source=source.name, external_id=external_id, platform_totals={}, trust_summary={}, **details)
        .on_conflict_do_update(index_elements=["source", "external_id"], set_=details)
        .returning(Subject.id)
    )
    # The upsert holds a row lock, so two requests cannot both see "no active run".
    run = session.scalar(select(Run).where(Run.subject_id == subject_id, Run.status.in_(ACTIVE)))
    if run:
        session.commit()
        return run_view(run)
    run = Run(subject_id=subject_id, requested=min(request.limit, settings().max_reviews_per_run))
    session.add(run)
    session.flush()
    defer(session, queue.run_analysis, run_id=run.id)
    return run_view(run)


@api.get("/api/runs/{run_id}")
def get_run(run_id: int, session: Db):
    return run_view(found(session, Run, run_id))


@api.get("/api/runs/{run_id}/events")
async def run_events(run_id: int):
    def read():
        with open_session() as session:
            run = session.get(Run, run_id)
            return run and run_view(run)

    if not await run_in_threadpool(read):
        raise HTTPException(404, "Not found.")

    async def stream():
        previous = None
        while True:
            view = await run_in_threadpool(read)
            if view != previous:
                yield f"data: {json.dumps(view)}\n\n"
                previous = view
            if not view or view["status"] not in ACTIVE:
                return
            await asyncio.sleep(0.7)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


def run_view(run: Run) -> dict:
    fields = (
        "id",
        "subject_id",
        "status",
        "stage",
        "requested",
        "fetched",
        "added",
        "done",
        "total",
        "error",
        "note",
    )
    return {name: getattr(run, name) for name in fields}


@api.get("/api/subjects")
def subjects(session: Db):
    counts = (
        select(Review.subject_id, func.count().label("n"), func.avg(overview.POSITIVE).label("share"))
        .group_by(Review.subject_id)
        .subquery()
    )
    rows = session.execute(
        select(Subject, counts.c.n, counts.c.share)
        .join(counts, counts.c.subject_id == Subject.id)
        .order_by(Subject.created_at.desc())
        .limit(50)
    )
    return [
        {**subject_view(subject), "reviews": count, "positive_share": share} for subject, count, share in rows
    ]


def subject_view(subject: Subject) -> dict:
    fields = ("id", "source", "name", "url", "image_url", "platform_totals")
    return {
        **{name: getattr(subject, name) for name in fields},
        "source_label": registry.SOURCES[subject.source].label,
    }


@api.get("/api/subjects/{subject_id}")
def subject_overview(subject_id: int, session: Db):
    subject = found(session, Subject, subject_id)
    latest = session.scalar(select(Run).where(Run.subject_id == subject_id).order_by(Run.id.desc()).limit(1))
    return {
        **subject_view(subject),
        "run": latest and run_view(latest),
        "overview": overview.build(session, subject),
        "trust": subject.trust_summary,
    }


@api.get("/api/subjects/{subject_id}/ring")
def ring(subject_id: int, session: Db):
    """The newest reviews as [id, unix time, sentiment score, tier], for the ring view."""
    found(session, Subject, subject_id)
    rows = session.execute(
        select(Review.id, Review.written_at, Sentiment.score, Trust.tier)
        .join(Sentiment, Sentiment.review_id == Review.id)
        .join(Trust, Trust.review_id == Review.id)
        .where(Review.subject_id == subject_id, Review.written_at.is_not(None))
        .order_by(Review.written_at.desc(), Review.id)
        .limit(5000)
    )
    return [[key, int(at.timestamp()), round(score, 3), tier] for key, at, score, tier in rows]


@api.get("/api/reviews/{review_id}")
def review(review_id: int, session: Db):
    return review_view(found(session, Review, review_id))


@api.get("/api/subjects/{subject_id}/reviews")
def reviews(
    subject_id: int,
    session: Db,
    tier: Literal["clear", "some", "strong"] | None = None,
    sentiment: Literal["positive", "neutral", "negative"] | None = None,
    signal: Annotated[str | None, Query(max_length=40)] = None,
    cluster: int | None = None,
    reviewer: Annotated[str | None, Query(max_length=32)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    sort: Literal["newest", "risk"] = "newest",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    found(session, Subject, subject_id)
    query = select(Review).outerjoin(Sentiment).outerjoin(Trust, Trust.review_id == Review.id)
    query = query.where(Review.subject_id == subject_id)
    if tier:
        query = query.where(Trust.tier == tier)
    if sentiment:
        query = query.where(Sentiment.label == sentiment)
    if signal:
        query = query.where(Trust.signals.contains([{"code": signal}]))
    if cluster is not None:
        query = query.where(Trust.cluster == cluster)
    if reviewer:
        query = query.where(Review.author_hash == reviewer)
    if q:
        query = query.where(Review.body.icontains(q, autoescape=True))
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    order = [Trust.risk.desc().nulls_last()] if sort == "risk" else []
    rows = session.scalars(
        query.options(joinedload(Review.sentiment), joinedload(Review.trust))
        .order_by(*order, Review.written_at.desc().nulls_last(), Review.id)
        .offset((page - 1) * size)
        .limit(size)
    )
    return {"total": total, "page": page, "size": size, "items": [review_view(r) for r in rows]}


def review_view(review: Review) -> dict:
    feeling, trust = review.sentiment, review.trust
    return {
        "id": review.id,
        "text": review.body,
        "rating": review.rating,
        "language": review.language,
        "written_at": review.written_at,
        "reviewer": review.author_hash,
        "meta": review.meta,
        "sentiment": feeling
        and {"label": feeling.label, "score": feeling.score, "confidence": feeling.confidence},
        "trust": trust
        and {
            "risk": trust.risk,
            "tier": trust.tier,
            "signals": trust.signals,
            "cluster": trust.cluster,
            "ai_checked": trust.ai_score is not None,
        },
    }


@api.get("/api/reviewers/{author_hash}")
def reviewer_profile(author_hash: str, session: Db):
    """What one pseudonymous account has posted on products SATURN has collected."""
    rows = session.execute(
        select(Review, Subject)
        .join(Subject, Subject.id == Review.subject_id)
        .options(joinedload(Review.sentiment), joinedload(Review.trust))
        .where(Review.author_hash == author_hash)
        .order_by(Review.written_at.desc())
        .limit(100)
    ).all()
    if not rows:
        raise HTTPException(404, "Not found.")
    newest = rows[0][0]
    return {
        "reviewer": author_hash,
        "platform_reviews": newest.meta.get("author_reviews"),
        "collected": len(rows),
        "products": len({subject.id for _, subject in rows}),
        "flagged": sum(bool(r.trust and r.trust.tier == "strong") for r, _ in rows),
        "reviews": [{**review_view(r), "subject": {"id": s.id, "name": s.name}} for r, s in rows],
    }


@api.get("/api/lab")
def lab():
    """Results of attacking our own checks. Written by research/lab.py."""
    try:
        return json.loads((ROOT / "docs" / "lab" / "results.json").read_text(encoding="utf8"))
    except FileNotFoundError as error:
        raise HTTPException(404, "The lab has not been run yet.") from error


@api.post("/api/checks", status_code=202)
def start_check(request: CheckRequest, session: Db):
    check = TextCheck(text=request.text)
    session.add(check)
    session.flush()
    defer(session, queue.run_text_check, check_id=check.id)
    return {"id": check.id}


@api.get("/api/checks/{check_id}")
def get_check(check_id: int, session: Db):
    check = found(session, TextCheck, check_id)
    return {
        "id": check.id,
        "done": bool(check.result or check.error),
        "result": check.result,
        "error": check.error,
    }
