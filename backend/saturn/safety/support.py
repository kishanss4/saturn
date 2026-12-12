"""How well supported is each kind of reported hazard?

Nothing is hidden: a lone report stays visible as `single`. Reviews that share
text or are strongly flagged are shown but do not count, so planting copies can
neither raise a level nor silence genuine reports.
"""

import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

from saturn.safety.hazards import Hazard
from saturn.safety.records import EXACT, Record
from saturn.trust.score import STRONG

SINGLE, REPEATED, OFFICIAL = "single", "repeated", "official"
ORDER = (OFFICIAL, REPEATED, SINGLE)
MIN_VOICES = 3
MIN_SPAN = timedelta(days=7)


@dataclass(frozen=True)
class Fact:
    """What the trust stage knows about one review."""

    review_id: int
    author: str | None = None
    cluster: int | None = None
    tier: str | None = None
    written_at: datetime | None = None


@dataclass
class HazardGroup:
    category: str
    level: str
    review_ids: list[int]
    independent: int  # voices left after leaving out copies, strong flags and undated reviews
    counted: str  # "accounts", or "reports" when the source gives no account ids
    span_days: int
    record_ids: list[str]
    possible_record_ids: list[str]  # same name only, so they never raise the level

    def as_dict(self) -> dict:
        return asdict(self)


def levels(hazards: list[Hazard], facts: list[Fact], records: list[Record]) -> list[HazardGroup]:
    known = {fact.review_id: fact for fact in facts}
    by_category = defaultdict(list)
    for hazard in hazards:
        by_category[hazard.category].append(hazard)
    groups = [_group(category, found, known, records) for category, found in by_category.items()]
    return sorted(groups, key=lambda g: (ORDER.index(g.level), -len(g.review_ids)))


def _group(
    category: str, hazards: list[Hazard], facts: dict[int, Fact], records: list[Record]
) -> HazardGroup:
    voices = _voices(hazards, facts)
    span = max(voices.values()) - min(voices.values()) if voices else timedelta()
    matching = [r for r in records if category in r.categories]
    exact = [r.record_id for r in matching if r.match == EXACT]
    if exact:
        level = OFFICIAL
    elif len(voices) >= MIN_VOICES and span >= MIN_SPAN:
        level = REPEATED
    else:
        level = SINGLE
    review_ids = sorted({h.review_id for h in hazards})
    return HazardGroup(
        category=category,
        level=level,
        review_ids=review_ids,
        independent=len(voices),
        counted="accounts" if all(facts[i].author for i in review_ids) else "reports",
        span_days=span.days,
        record_ids=exact,
        possible_record_ids=[r.record_id for r in matching if r.match != EXACT],
    )


def _voices(hazards: list[Hazard], facts: dict[int, Fact]) -> dict[str, datetime]:
    """Independent voices and when each first spoke."""
    usable = [(h, facts[h.review_id]) for h in hazards]
    usable = [(h, f) for h, f in usable if f.written_at and f.cluster is None and f.tier != STRONG]
    voices, said = {}, set()
    for hazard, fact in sorted(usable, key=lambda pair: pair[1].written_at):
        voice = fact.author or f"report-{fact.review_id}"
        # The copy check skips short texts, so "It caught fire!" from ten accounts is caught here.
        words = " ".join(re.findall(r"\w+", hazard.sentence.lower()))
        if voice not in voices and words not in said:
            voices[voice] = fact.written_at
            said.add(words)
    return voices
