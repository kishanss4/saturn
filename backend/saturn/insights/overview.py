"""Numbers behind the product page."""

from datetime import date

from sqlalchemy import Date, Float, case, cast, func, select
from sqlalchemy.orm import Session

from saturn.db.models import Review, Sentiment, Subject, Trust
from saturn.trust.score import STRONG

POSITIVE = case((Review.rating >= 0.5, 1.0), else_=0.0)


def build(session: Session, subject: Subject) -> dict:
    mine = Review.subject_id == subject.id
    total, first, last, share, score = session.execute(
        select(
            func.count(Review.id),
            func.min(Review.written_at),
            func.max(Review.written_at),
            func.avg(POSITIVE).filter(Review.rating.is_not(None)),
            func.avg(Sentiment.score),
        )
        .outerjoin(Sentiment)
        .where(mine)
    ).one()
    kept, kept_share, kept_score = session.execute(
        select(
            func.count(Review.id),
            func.avg(POSITIVE).filter(Review.rating.is_not(None)),
            func.avg(Sentiment.score),
        )
        .join(Trust)
        .outerjoin(Sentiment, Sentiment.review_id == Review.id)
        .where(mine, Trust.tier != STRONG)
    ).one()

    def count_by(column, table):
        query = select(column, func.count()).select_from(Review).join(table).where(mine).group_by(column)
        return dict(session.execute(query).all())

    return {
        "total": total,
        "first": first,
        "last": last,
        "positive_share": share,
        "mean_sentiment": score,
        "trusted": {"total": kept, "positive_share": kept_share, "mean_sentiment": kept_score},
        "sentiment": count_by(Sentiment.label, Sentiment),
        "tiers": count_by(Trust.tier, Trust),
        "languages": [
            {"language": language or "unknown", "count": count}
            for language, count in session.execute(
                select(Review.language, func.count())
                .where(mine)
                .group_by(Review.language)
                .order_by(func.count().desc())
                .limit(8)
            )
        ],
        "trend": trend(session, subject.id, first and first.date(), last and last.date()),
    }


def trend(session: Session, subject_id: int, first: date | None, last: date | None) -> dict:
    if not first or not last:
        return {"unit": "day", "points": []}
    days = (last - first).days
    unit = "day" if days <= 92 else "week" if days <= 730 else "month"
    bucket = cast(func.date_trunc(unit, func.timezone("UTC", Review.written_at)), Date).label("bucket")
    rows = session.execute(
        select(
            bucket,
            func.count(Review.id),
            cast(func.avg(POSITIVE).filter(Review.rating.is_not(None)), Float),
            func.avg(Sentiment.score),
            func.count().filter(Trust.tier == STRONG),
        )
        .outerjoin(Sentiment, Sentiment.review_id == Review.id)
        .outerjoin(Trust, Trust.review_id == Review.id)
        .where(Review.subject_id == subject_id, Review.written_at.is_not(None))
        .group_by(bucket)
        .order_by(bucket)
    )
    return {
        "unit": unit,
        "points": [
            {"date": day, "count": count, "positive_share": share, "sentiment": score, "flagged": flagged}
            for day, count, share, score, flagged in rows
        ],
    }
