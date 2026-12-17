import asyncio
import hmac
import json
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import StreamingResponse
from pydantic import (
    Base64Bytes,
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
    ValidationError,
)
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload
from starlette.concurrency import run_in_threadpool

from saturn.agents import evidence
from saturn.config import ROOT, settings
from saturn.db.models import (
    HazardReport,
    Question,
    Review,
    ReviewSentence,
    Run,
    Sentiment,
    Subject,
    TextCheck,
    Trust,
)
from saturn.db.session import get_session, open_session
from saturn.extract.files import read_file
from saturn.insights import overview
from saturn.jobs import queue
from saturn.jobs.reviews import save
from saturn.safety import store as safety
from saturn.scraping.fetcher import Fetcher, SourceError
from saturn.sources import registry
from saturn.sources.base import Found, RawReview, Source, clean
from saturn.sources.webpage import extract_capture
from saturn.trust import hostile
from saturn.trust.score import STRONG
from saturn.understand import store as understanding

ACTIVE = ("queued", "running")
MAX_UPLOAD = 8 * 1024 * 1024


@asynccontextmanager
async def lifespan(_: FastAPI):
    sync_app = queue.app.with_connector(queue.app.connector.get_sync_connector())
    with sync_app.open():
        yield {"queue": sync_app}


api = FastAPI(title="SATURN", lifespan=lifespan)
# Without this, a web page could point its own domain at this machine and read the answers.
api.add_middleware(TrustedHostMiddleware, allowed_hosts=settings().allowed_hosts)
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


class QuestionRequest(BaseModel):
    text: Annotated[CleanText, StringConstraints(min_length=3, max_length=300)]


def found(session: Session, table, key: int):
    row = session.get(table, key)
    if row is None:
        raise HTTPException(404, "Not found.")
    return row


OWNER_ONLY = (
    "On this public site only the owner can start analyses. Enter the owner key, or run SATURN yourself."
)
CROWDED = "Many requests are already waiting for the analysis machine. Try again later."
WAITING = 30  # unanswered questions or checks; more would only pile up while the worker is off
ONLINE = timedelta(minutes=2)  # a worker that has not checked in for longer is gone


def owner_only(x_saturn_owner: Annotated[str, Header()] = "") -> None:
    key = settings().owner_key
    if key and not hmac.compare_digest(key.encode(), x_saturn_owner.encode()):
        raise HTTPException(403, OWNER_ONLY)


def not_crowded(session: Session, model) -> None:
    waiting = select(func.count()).select_from(model).where(model.result.is_(None), model.error.is_(None))
    if session.scalar(waiting) >= WAITING:
        raise HTTPException(429, CROWDED)


@api.get("/api/health")
def health(session: Db):
    beat = session.scalar(text("select max(last_heartbeat) from procrastinate_workers"))
    return {
        "ok": True,
        "owner_required": bool(settings().owner_key),
        "worker_online": beat is not None and datetime.now(UTC) - beat < ONLINE,
    }


@api.get("/api/search", dependencies=[Depends(owner_only)])
def search(q: Annotated[str, Query(min_length=2, max_length=100)]):
    found, errors = [], []
    with Fetcher() as fetcher:
        for source in registry.SOURCES.values():
            try:
                items = source.search(fetcher, q)[:8]
            except SourceError as error:
                errors.append(str(error))
                continue
            found += [{"source": source.name, "source_label": source.label, **i.__dict__} for i in items]
    if errors and not found:
        raise HTTPException(502, " ".join(errors))
    return found


@api.post("/api/analyses", status_code=202, dependencies=[Depends(owner_only)])
def start(request: AnalysisRequest, session: Db):
    matched = registry.match(request.query)
    if not matched:
        raise HTTPException(422, "Paste the full link of a product page, or search and pick from the list.")
    source, external_id = matched
    with Fetcher() as fetcher:
        try:
            info = source.lookup(fetcher, external_id)
        except SourceError as error:
            raise HTTPException(502, str(error)) from error
    subject_id = save_subject(session, source, external_id, info)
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


def save_subject(session: Session, source: Source, external_id: str, info: Found) -> int:
    details = {"name": info.name, "url": info.url, "image_url": info.image_url}
    return session.scalar(
        insert(Subject)
        .values(
            source=source.name,
            external_id=external_id,
            kind=source.kind,
            product_kind=registry.product_kind(source.name, info.url),
            platform_totals={},
            trust_summary={},
            **details,
        )
        .on_conflict_do_update(index_elements=["source", "external_id"], set_=details)
        .returning(Subject.id)
    )


class Capture(BaseModel):
    url: Annotated[CleanText, StringConstraints(min_length=1, max_length=2000)]
    html: str


class Upload(BaseModel):
    name: Annotated[CleanText, StringConstraints(min_length=1, max_length=255)]
    content: Base64Bytes


def limited(model: type[BaseModel]):
    """Read a JSON body of a limited size. FastAPI itself would load any size into memory."""

    async def read(request: Request) -> BaseModel:
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "Send JSON.")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_UPLOAD:
                raise HTTPException(413, "That is over the 8 MB limit.")
        try:
            return await run_in_threadpool(model.model_validate_json, bytes(body))
        except ValidationError as error:
            raise HTTPException(422, "The request is not in the expected format.") from error

    return Depends(read)


def capture_allowed(x_saturn_token: Annotated[str, Header()] = "") -> None:
    token = settings().capture_token
    if not token or not hmac.compare_digest(token.encode(), x_saturn_token.encode()):
        raise HTTPException(401, "The token is missing or wrong.")


@api.post("/api/captures", status_code=202, dependencies=[Depends(capture_allowed)])
def capture(session: Db, page: Capture = limited(Capture)):  # noqa: B008
    """A page the user is reading, sent by the browser extension. Only its reviews are kept."""
    return receive(session, "capture", lambda: extract_capture(page.html, page.url))


@api.post("/api/files", status_code=202, dependencies=[Depends(owner_only)])
def upload(session: Db, file: Upload = limited(Upload)):  # noqa: B008
    return receive(session, "file", lambda: read_file(file.name, file.content))


def receive(session: Session, source: str, read: Callable[[], tuple[Found, list[RawReview]]]) -> dict:
    try:
        info, reviews = read()
    except SourceError as error:
        raise HTTPException(422, str(error)) from error
    subject_id = save_subject(session, registry.SOURCES[source], info.external_id, info)
    added = save(session, subject_id, reviews)
    run = Run(subject_id=subject_id, requested=0, fetched=len(reviews), added=added)
    session.add(run)
    session.flush()
    defer(session, queue.run_analysis, run_id=run.id)
    return {"name": info.name, "found": len(reviews), "added": added, "subject_id": subject_id}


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
    fields = ("id", "source", "kind", "name", "url", "image_url", "platform_totals")
    return {
        **{name: getattr(subject, name) for name in fields},
        "source_label": registry.label(subject.source, subject.url),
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


@api.get("/api/subjects/{subject_id}/safety")
def safety_report(subject_id: int, session: Db):
    return safety.report(session, found(session, Subject, subject_id))


@api.get("/api/subjects/{subject_id}/themes")
def themes(subject_id: int, session: Db):
    return understanding.report(session, found(session, Subject, subject_id))


@api.get("/api/subjects/{subject_id}/changes")
def opinion_changes(subject_id: int, session: Db):
    subject = found(session, Subject, subject_id)
    return {
        "checked_at": subject.understood_at,
        # Changes need every review of a period. A page of reviews is only a sample.
        "complete_periods": registry.SOURCES[subject.source].continuous,
        "changes": subject.changes,
    }


@api.post("/api/subjects/{subject_id}/questions", status_code=202)
def ask(subject_id: int, request: QuestionRequest, session: Db):
    found(session, Subject, subject_id)
    not_crowded(session, Question)
    question = Question(subject_id=subject_id, text=request.text)
    session.add(question)
    session.flush()
    defer(session, queue.answer_question, question_id=question.id)
    return {"id": question.id}


@api.get("/api/questions/{question_id}")
def answer(question_id: int, session: Db):
    question = found(session, Question, question_id)
    return {
        "id": question.id,
        "subject_id": question.subject_id,
        "text": question.text,
        "done": question.result is not None or question.error is not None,
        "result": question.result,
        "error": question.error,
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
    hazard: Annotated[str | None, Query(max_length=16)] = None,
    theme: int | None = None,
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
    if theme is not None:
        query = query.where(
            Review.id.in_(select(ReviewSentence.review_id).where(ReviewSentence.theme_id == theme))
        )
    if hazard:
        query = query.where(
            Review.id.in_(select(HazardReport.review_id).where(HazardReport.category == hazard))
        )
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
    not_crowded(session, TextCheck)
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


# --- For AI agents. Read-only, and strangers' words only where asked for and marked. ---


@api.get("/api/agent/search")
def agent_search(q: Annotated[str, Query(min_length=2, max_length=100)], session: Db):
    rows = session.scalars(
        select(Subject).where(Subject.name.icontains(q, autoescape=True)).order_by(Subject.id).limit(10)
    )
    return [evidence.product(s.id, s.name, registry.label(s.source, s.url)) for s in rows]


@api.get("/api/agent/subjects/{subject_id}")
def agent_subject(subject_id: int, session: Db, quotes: bool = False):
    """Evidence about one product. Quotes are left out unless asked for: rewording gets past
    every filter we measured, so no quote can be called safe for an agent to read."""
    subject = found(session, Subject, subject_id)
    flagged = func.coalesce(Trust.signals.contains([{"family": hostile.HOSTILE}]), False)
    rows = session.execute(
        select(Review.id, Review.rating, Review.author_hash, Review.written_at, Trust.tier, flagged)
        .outerjoin(Trust, Trust.review_id == Review.id)
        .where(Review.subject_id == subject_id)
    ).all()
    texts = []
    if quotes:
        texts = session.execute(
            select(Review.id, Review.body)
            .join(Trust, Trust.review_id == Review.id)
            .where(Review.subject_id == subject_id, Trust.tier != STRONG)
            .order_by(Review.written_at.desc().nulls_last(), Review.id)
            .limit(200)
        ).all()
    found_evidence = evidence.build(
        subject_id=subject.id,
        name=subject.name,
        source=registry.label(subject.source, subject.url),
        kind=subject.kind,
        safety=safety.report(session, subject),
        texts=[tuple(row) for row in texts],
        voices=[
            evidence.Voice(
                review_id, None if rating is None else rating > 0.5, author, at, tier, bool(hostile_)
            )
            for review_id, rating, author, at, tier, hostile_ in rows
        ],
    )
    if not quotes:
        found_evidence["guidance"].append(
            "Quotes were left out. Ask with quotes=true to get a few, marked as untrusted."
        )
    return found_evidence


@api.post("/api/agent/check")
def agent_check(request: CheckRequest):
    return evidence.check_text(request.text)
