"""Move sentences, themes and opinion changes in and out of the database."""

import hashlib
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, date, timedelta

from sqlalchemy import delete, func, select, tuple_, update
from sqlalchemy.orm import Session

from saturn.db.models import Review, ReviewSentence, Run, Subject, Theme, Trust, now
from saturn.understand import ask, changes, embed, themes
from saturn.understand import sentences as splitting

CHUNK = 500  # reviews per step, so progress moves and memory stays small
TONE = 0.33  # a sentence scoring beyond this either way reads positive or negative
Progress = Callable[[int, int], None]


def version() -> str:
    """Changes when the splitting rules or either model change, so old sentences are redone."""
    from saturn.analysis import sentiment

    key = f"{splitting.VERSION}|{sentiment.MODEL}|{embed.MODEL}@{embed.REVISION}"
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def read(session: Session, subject: Subject, progress: Progress) -> None:
    """Sentences, how each reads and what it means, for reviews not yet read this way."""
    from saturn.analysis import sentiment

    current = version()
    todo = session.execute(
        select(Review.id, Review.body)
        .where(Review.subject_id == subject.id, Review.split_version.is_distinct_from(current))
        .order_by(Review.id)
    ).all()
    progress(0, len(todo))
    for start in range(0, len(todo), CHUNK):
        part = todo[start : start + CHUNK]
        ids = [review_id for review_id, _ in part]
        session.execute(delete(ReviewSentence).where(ReviewSentence.review_id.in_(ids)))
        pieces = [
            (review_id, n, text) for review_id, body in part for n, text in enumerate(splitting.split(body))
        ]
        if pieces:
            texts = [text for *_, text in pieces]
            feelings = sentiment.analyse(texts)
            vectors = embed.embed(texts)
            session.execute(
                ReviewSentence.__table__.insert(),
                [
                    {
                        "review_id": review_id,
                        "position": position,
                        "text": text,
                        "sentiment": feeling.score,
                        "vector": embed.pack(vector),
                        "version": current,
                    }
                    for (review_id, position, text), feeling, vector in zip(
                        pieces, feelings, vectors, strict=True
                    )
                ],
            )
        session.execute(update(Review).where(Review.id.in_(ids)).values(split_version=current))
        progress(start + len(part), len(todo))


def _usable(session: Session, subject_id: int) -> tuple[list[themes.Sentence], list[bytes]]:
    """Sentences of reviews that are neither strongly flagged nor copied, in a fixed order."""
    rows = session.execute(
        select(
            ReviewSentence.review_id,
            ReviewSentence.position,
            ReviewSentence.text,
            ReviewSentence.sentiment,
            ReviewSentence.vector,
            Review.author_hash,
            Review.language,
            Trust.tier,
            Trust.cluster,
        )
        .join(Review, Review.id == ReviewSentence.review_id)
        .outerjoin(Trust, Trust.review_id == Review.id)
        .where(Review.subject_id == subject_id)
        .order_by(ReviewSentence.review_id, ReviewSentence.position)
    ).all()
    kept = [row for row in rows if themes.usable(row.tier, row.cluster)]
    sentences = [
        themes.Sentence(r.review_id, r.position, r.text, r.author_hash, r.language, r.sentiment) for r in kept
    ]
    return sentences, [r.vector for r in kept]


def find_themes(session: Session, subject: Subject) -> None:
    sentences, vectors = _usable(session, subject.id)
    found = themes.find(sentences, embed.unpack(vectors), subject.name)
    session.execute(delete(Theme).where(Theme.subject_id == subject.id))  # sentences keep no theme
    stored = [
        Theme(
            subject_id=subject.id,
            name=theme.name,
            words=theme.words,
            accounts=theme.accounts,
            sentiment=theme.sentiment,
            examples=[list(example) for example in theme.examples],
        )
        for theme in found.themes
    ]
    session.add_all(stored)
    session.flush()
    labelled = [
        {"review_id": s.review_id, "position": s.position, "theme_id": stored[label].id}
        for s, label in zip(sentences, found.labels.tolist(), strict=True)
        if label >= 0
    ]
    if labelled:
        session.execute(update(ReviewSentence), labelled)


def find_changes(session: Session, subject: Subject) -> list[dict]:
    """Days on which opinion, or the share of reviews on a theme, moved to a new level."""
    covered = _covered(session, subject.id)
    if not covered:
        return []
    reviews = session.execute(
        select(Review.id, Review.rating, Review.written_at, Trust.tier, Trust.cluster)
        .outerjoin(Trust, Trust.review_id == Review.id)
        .where(Review.subject_id == subject.id, Review.written_at.is_not(None))
    ).all()
    # A campaign must not be able to fake a change, so flagged and copied reviews stay out.
    kept = [r for r in reviews if themes.usable(r.tier, r.cluster)]
    day = {r.id: r.written_at.astimezone(UTC).date() for r in kept}
    positive = changes.daily([(day[r.id], r.rating > 0.5) for r in kept if r.rating is not None], covered)

    stored = session.scalars(select(Theme).where(Theme.subject_id == subject.id)).all()
    mentioned = defaultdict(set)
    for review_id, theme_id in session.execute(
        select(ReviewSentence.review_id, ReviewSentence.theme_id).where(
            ReviewSentence.theme_id.in_([theme.id for theme in stored])
        )
    ):
        mentioned[theme_id].add(review_id)
    mentions = {
        theme.id: changes.daily([(day[r.id], r.id in mentioned[theme.id]) for r in kept], covered)
        for theme in stored
    }
    names = {theme.id: theme.name for theme in stored}
    return [_change(found, names) for found in changes.report(positive, mentions)]


def _covered(session: Session, subject_id: int) -> set[date]:
    """Days on which every review was collected. The oldest day of each period was only partly read."""
    days = set()
    for start, end in session.execute(
        select(Run.covered_from, Run.created_at).where(
            Run.subject_id == subject_id, Run.covered_from.is_not(None)
        )
    ):
        day, last = start.astimezone(UTC).date() + timedelta(days=1), end.astimezone(UTC).date()
        while day <= last:
            days.add(day)
            day += timedelta(days=1)
    return days


def _change(found: changes.Change, names: dict[int, str]) -> dict:
    def theme(key: int | None) -> dict | None:
        return None if key is None else {"id": key, "name": names[key]}

    return {
        "theme": theme(found.theme),
        **{name: getattr(found, name).isoformat() for name in ("since", "last_before", "day", "until")},
        "before": round(found.before, 4),
        "after": round(found.after, 4),
        "reviews_before": found.reviews_before,
        "reviews_after": found.reviews_after,
        "p": round(found.p, 4),
        "moves": [
            {"theme": theme(move.theme), "before": round(move.before, 4), "after": round(move.after, 4)}
            for move in found.moves
        ],
    }


def understand(session: Session, subject: Subject, progress: Progress) -> None:
    """The whole stage: read new sentences, then find themes and changes again."""
    read(session, subject, progress)
    find_themes(session, subject)
    subject.changes = find_changes(session, subject)
    subject.understood_at = now()


def report(session: Session, subject: Subject) -> dict:
    """Themes as the product page shows them."""
    stored = session.scalars(
        select(Theme).where(Theme.subject_id == subject.id).order_by(Theme.accounts.desc(), Theme.id)
    ).all()
    keys = [tuple(example) for theme in stored for example in theme.examples]
    texts = {}
    if keys:
        texts = {
            (review_id, position): text
            for review_id, position, text in session.execute(
                select(ReviewSentence.review_id, ReviewSentence.position, ReviewSentence.text).where(
                    tuple_(ReviewSentence.review_id, ReviewSentence.position).in_(keys)
                )
            )
        }
    tally = {
        theme_id: (reviews, positive, negative, total)
        for theme_id, reviews, positive, negative, total in session.execute(
            select(
                ReviewSentence.theme_id,
                func.count(func.distinct(ReviewSentence.review_id)),
                func.count().filter(ReviewSentence.sentiment > TONE),
                func.count().filter(ReviewSentence.sentiment < -TONE),
                func.count(),
            )
            .where(ReviewSentence.theme_id.in_([theme.id for theme in stored]))
            .group_by(ReviewSentence.theme_id)
        )
    }
    mine = select(Review.id).where(Review.subject_id == subject.id)
    sentences, in_theme = session.execute(
        select(func.count(), func.count(ReviewSentence.theme_id)).where(ReviewSentence.review_id.in_(mine))
    ).one()
    return {
        "checked_at": subject.understood_at,
        "sentences": sentences,
        "in_theme": in_theme,
        "themes": [
            {
                "id": theme.id,
                "name": theme.name,
                "words": theme.words,
                "accounts": theme.accounts,
                "reviews": tally.get(theme.id, (0,))[0],
                "sentiment": theme.sentiment,
                "sentences": dict(
                    zip(("positive", "negative", "total"), tally.get(theme.id, (0, 0, 0, 0))[1:], strict=True)
                ),
                "examples": [
                    {
                        "review_id": review_id,
                        "position": position,
                        "text": texts.get((review_id, position), ""),
                    }
                    for review_id, position in theme.examples
                ],
            }
            for theme in stored
        ],
    }


def answer(session: Session, subject_id: int, question: str) -> dict:
    """The sentences closest in meaning to the question. Nothing is generated."""
    sentences, vectors = _usable(session, subject_id)
    if not sentences:
        return {
            "covered": False,
            "accounts": 0,
            "sentiment": {"positive": 0, "mixed": 0, "negative": 0},
            "matches": [],
            "message": "This product's reviews have not been read for questions yet. Get new reviews first.",
        }
    return ask.answer(embed.embed([question])[0], sentences, embed.unpack(vectors))
