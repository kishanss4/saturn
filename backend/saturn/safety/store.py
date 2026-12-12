"""Move the safety radar's findings in and out of the database."""

from dataclasses import asdict

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from saturn.db.models import HazardReport, OfficialRecord, Review, Subject, Trust, now
from saturn.safety import hazards, records, support, timeline
from saturn.scraping.fetcher import Fetcher
from saturn.trust.signals import Item

RECORD_FIELDS = tuple(records.Record.__dataclass_fields__)


def assess(session: Session, subject: Subject, items: list[Item]) -> None:
    found = hazards.find(items, subject.product_kind)
    mine = select(Review.id).where(Review.subject_id == subject.id)
    session.execute(delete(HazardReport).where(HazardReport.review_id.in_(mine)))
    session.add_all(HazardReport(**asdict(hazard), version=hazards.VERSION) for hazard in found)
    subject.safety_unread = hazards.unread(items)

    lookup = _recalls(subject)
    known = select(OfficialRecord).where(OfficialRecord.subject_id == subject.id)
    stored = {(r.authority, r.record_id): r for r in session.scalars(known)}
    for record in lookup.records:
        row = stored.pop((record.authority, record.record_id), None)
        if row is None:
            session.add(
                OfficialRecord(subject_id=subject.id, **{n: getattr(record, n) for n in RECORD_FIELDS})
            )
    if not lookup.error:  # after a failed lookup, an older record is better than none
        for gone in stored.values():
            session.delete(gone)
    subject.safety_error, subject.safety_checked_at = lookup.error, now()


def _recalls(subject: Subject) -> records.Lookup:
    if subject.product_kind != "physical":
        return records.Lookup()
    with Fetcher() as fetcher:
        if subject.source == "vehicles":
            return records.for_vehicle(fetcher, *subject.external_id.split("/", 2))
        return records.for_product(fetcher, subject.name)


def report(session: Session, subject: Subject) -> dict:
    rows = session.execute(
        select(HazardReport, Review.author_hash, Review.written_at, Trust.cluster, Trust.tier)
        .join(Review, Review.id == HazardReport.review_id)
        .outerjoin(Trust, Trust.review_id == Review.id)
        .where(Review.subject_id == subject.id)
        .order_by(HazardReport.score.desc(), HazardReport.id)
    ).all()
    found = [hazards.Hazard(h.review_id, h.category, h.sentence, h.score) for h, *_ in rows]
    facts = [support.Fact(h.review_id, author, cluster, tier, at) for h, author, at, cluster, tier in rows]
    official = [
        records.Record(**{name: getattr(row, name) for name in RECORD_FIELDS})
        for row in session.scalars(
            select(OfficialRecord)
            .where(OfficialRecord.subject_id == subject.id)
            .order_by(OfficialRecord.published.desc())
        )
    ]
    series = []
    if subject.source == "vehicles":
        complaints = session.execute(
            select(Review.written_at, Review.meta["components"]).where(Review.subject_id == subject.id)
        ).all()
        series = timeline.component_series([(at, parts or []) for at, parts in complaints], official)
    return {
        "kind": subject.product_kind,
        "checked_at": subject.safety_checked_at,
        "version": hazards.VERSION,
        "unread": subject.safety_unread,
        "hazards": [
            {
                **group.as_dict(),
                "sentences": [
                    {"review_id": h.review_id, "sentence": h.sentence, "score": h.score}
                    for h in found
                    if h.category == group.category
                ][:5],
            }
            for group in support.levels(found, facts, official)
        ],
        "records": [record.as_dict() for record in official],
        "records_error": subject.safety_error,
        "series": series,
    }
