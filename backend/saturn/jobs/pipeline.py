"""Collect a product's reviews, then analyse them."""

import gzip
from dataclasses import asdict

from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from saturn.analysis import sentiment
from saturn.db.models import RawPage, Review, Run, Sentiment, Trust, now
from saturn.scraping.fetcher import Fetcher, SourceError
from saturn.sources.base import RawReview
from saturn.sources.registry import SOURCES
from saturn.trust import ai_text, engine
from saturn.trust.signals import Item

CHUNK = 1000


def execute(session: Session, run: Run) -> None:
    run.status, run.error = "running", None
    _stage(session, run, "collecting", run.requested)
    collect(session, run)
    analyse(session, run)
    run.status, run.stage, run.finished_at = "done", "done", now()
    session.commit()


def collect(session: Session, run: Run) -> None:
    subject = run.subject
    source = SOURCES[subject.source]
    with Fetcher() as fetcher:
        for page in source.pages(fetcher, subject.external_id, run.requested):
            session.add(RawPage(run_id=run.id, url=page.url, body_gz=gzip.compress(page.raw.encode())))
            if page.totals:
                subject.platform_totals = page.totals
            run.fetched += len(page.reviews)
            run.added += save(session, subject.id, page.reviews)
            run.note = page.note or run.note
            dates = [r.written_at for r in page.reviews if r.written_at]
            if source.continuous and dates:
                run.covered_from = min([*dates, run.covered_from] if run.covered_from else dates)
            _progress(session, run, run.fetched)
    if not run.fetched:
        raise SourceError(f"{source.label} returned no reviews for this product.")


def save(session: Session, subject_id: int, reviews: list[RawReview]) -> int:
    """Add new reviews and update edited ones. Returns how many are new."""
    rows = {r.external_id: {"subject_id": subject_id, **asdict(r)} for r in reviews if r.body}
    if not rows:
        return 0
    stored = session.execute(
        select(Review.external_id, Review.id, Review.body).where(
            Review.subject_id == subject_id, Review.external_id.in_(rows)
        )
    ).all()
    rewritten = [key for external_id, key, body in stored if body != rows[external_id]["body"]]
    for table in (Sentiment, Trust):
        session.execute(delete(table).where(table.review_id.in_(rewritten)))

    statement = insert(Review).values(list(rows.values()))
    fields = {name: statement.excluded[name] for name in ("rating", "title", "body", "language", "meta")}
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["subject_id", "external_id"],
            set_=fields,
            where=or_(*(getattr(Review, name).is_distinct_from(new) for name, new in fields.items())),
        )
    )
    return len(rows) - len(stored)


def analyse(session: Session, run: Run) -> None:
    subject = run.subject
    missing = session.scalars(
        select(Review)
        .outerjoin(Sentiment)
        .where(
            Review.subject_id == subject.id,
            (Sentiment.review_id.is_(None)) | (Sentiment.model != sentiment.MODEL),
        )
    ).all()
    _stage(session, run, "sentiment", len(missing))
    for start in range(0, len(missing), CHUNK):
        part = missing[start : start + CHUNK]
        feelings = sentiment.analyse([r.body for r in part])
        _upsert(
            session,
            Sentiment,
            [
                {
                    "review_id": r.id,
                    "model": sentiment.MODEL,
                    "label": f.label,
                    "score": f.score,
                    "confidence": f.confidence,
                }
                for r, f in zip(part, feelings, strict=True)
            ],
        )
        _progress(session, run, start + len(part))
    assess_trust(session, run)


def assess_trust(session: Session, run: Run) -> None:
    subject = run.subject
    rows = session.execute(
        select(Review, Sentiment, Trust)
        .join(Sentiment)
        .outerjoin(Trust)
        .where(Review.subject_id == subject.id)
        .order_by(Review.id)
    ).all()
    items = [_item(review, feeling) for review, feeling, _ in rows]

    _stage(session, run, "ai text", len(items))
    known = {r.id: t.ai_score for r, _, t in rows if t and t.version == engine.score.VERSION}
    todo = [i for i in items if i.id not in known]
    for start in range(0, len(todo), CHUNK):
        part = todo[start : start + CHUNK]
        known.update(zip((i.id for i in part), ai_text.score(part), strict=True))
        _progress(session, run, len(items) - len(todo) + start + len(part))

    _stage(session, run, "trust", len(items))
    authors = select(Review.author_hash).where(Review.subject_id == subject.id)
    history = [
        Item(id=review_id, text="", author=author, written_at=written_at)
        for review_id, author, written_at in session.execute(
            select(Review.id, Review.author_hash, Review.written_at).where(Review.author_hash.in_(authors))
        )
    ]
    covered = session.execute(
        select(Run.covered_from, Run.created_at).where(
            Run.subject_id == subject.id, Run.covered_from.is_not(None)
        )
    ).all()
    report = engine.assess(items, history, known, [tuple(period) for period in covered])
    session.execute(
        delete(Trust).where(Trust.review_id.in_(select(Review.id).where(Review.subject_id == subject.id)))
    )
    session.add_all(
        Trust(
            review_id=review_id,
            version=engine.score.VERSION,
            risk=v.risk,
            tier=v.tier,
            signals=[s.as_dict() for s in v.signals],
            ai_score=v.ai_score,
            cluster=v.cluster,
        )
        for review_id, v in report.verdicts.items()
    )
    subject.trust_summary = report.summary
    _progress(session, run, len(items))


def _item(review: Review, feeling: Sentiment) -> Item:
    return Item(
        id=review.id,
        text=review.body,
        author=review.author_hash,
        rating=review.rating,
        written_at=review.written_at,
        sentiment=feeling.score,
        sentiment_confidence=feeling.confidence,
        language=review.language,
        meta=review.meta,
    )


def _upsert(session: Session, table, rows: list[dict]) -> None:
    statement = insert(table).values(rows)
    updates = {key: statement.excluded[key] for key in rows[0] if key != "review_id"}
    session.execute(statement.on_conflict_do_update(index_elements=["review_id"], set_=updates))


def _stage(session: Session, run: Run, stage: str, total: int) -> None:
    run.stage, run.done, run.total = stage, 0, total
    _progress(session, run, 0)


def _progress(session: Session, run: Run, done: int) -> None:
    run.done, run.updated_at = done, now()
    session.commit()
