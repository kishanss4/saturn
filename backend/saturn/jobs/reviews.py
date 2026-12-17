"""Store reviews, whatever way they came in."""

from dataclasses import asdict

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from saturn.db.models import Review, ReviewSentence, Sentiment, Trust
from saturn.sources.base import RawReview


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
    for table in (Sentiment, Trust, ReviewSentence):
        session.execute(delete(table).where(table.review_id.in_(rewritten)))
    session.execute(update(Review).where(Review.id.in_(rewritten)).values(split_version=None))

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
