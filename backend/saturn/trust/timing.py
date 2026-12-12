"""Days with far more reviews than usual."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import numpy as np
from scipy.stats import binomtest, poisson

from saturn.trust.signals import TIMING, Item, Signal

MIN_DAYS = 7
MIN_COUNT = 15


@dataclass
class Surge:
    day: date
    count: int
    usual: float
    direction: str  # positive, negative or mixed
    positive_share: float | None

    def as_dict(self) -> dict:
        return {**self.__dict__, "day": self.day.isoformat()}


Period = tuple[datetime, datetime]


def find(items: list[Item], covered: list[Period]) -> tuple[list[Surge], dict[int, Signal]]:
    """Surges, and a light signal for reviews inside lopsided ones.

    A sale, a patch or a news story also causes surges, so this is context and
    not proof. `covered` holds the periods collected in full. A day outside
    them is unknown, not quiet, so it takes no part.
    """
    by_day: dict[date, list[Item]] = defaultdict(list)
    for item in items:
        if item.written_at:
            by_day[item.written_at.date()].append(item)
    if not by_day:
        return [], {}
    days = full_days(covered)
    if len(days) < MIN_DAYS:
        return [], {}
    counts = np.array([len(by_day.get(day, [])) for day in days])

    busy = {}
    for index, day in enumerate(days):
        usual = float(np.median(np.delete(counts, index)))
        # Review counts vary more than pure chance, so compare with twice the usual day.
        if counts[index] < MIN_COUNT or poisson.sf(counts[index] - 1, max(usual, 1) * 2) > 1e-4:
            continue
        busy[day] = usual

    # The usual mix of opinions comes from quiet days only, or a long campaign
    # would become its own normal.
    quiet = [item for day in days if day not in busy for item in by_day.get(day, [])]
    surges, signals = [], {}
    for day, usual in busy.items():
        direction, share = _direction(by_day[day], quiet)
        surges.append(Surge(day, len(by_day[day]), usual, direction, share))
        if direction == "mixed":
            continue
        for item in by_day[day]:
            if item.rating is not None and (item.rating >= 0.5) == (direction == "positive"):
                signals[item.id] = Signal(
                    "surge",
                    TIMING,
                    0.15,
                    f"Posted on {day.isoformat()}, when {direction} reviews arrived far faster than usual.",
                )
    return surges, signals


def full_days(covered: list[Period]) -> list[date]:
    """Days inside the collected periods, without the cut-off day at each start."""
    days = set()
    for start, end in covered:
        day = start.date() if start.time() == datetime.min.time() else start.date() + timedelta(days=1)
        while day < end.date():
            days.add(day)
            day += timedelta(days=1)
    return sorted(days)


def _direction(inside: list[Item], outside: list[Item]) -> tuple[str, float | None]:
    tally = Counter(i.rating >= 0.5 for i in inside if i.rating is not None)
    base = [i.rating >= 0.5 for i in outside if i.rating is not None]
    total = tally.total()
    if not total:
        return "mixed", None
    share = tally[True] / total
    if len(base) < 20:
        return "mixed", share
    expected = min(max(sum(base) / len(base), 0.02), 0.98)
    if binomtest(tally[True], total, expected).pvalue > 1e-3:
        return "mixed", share
    return ("positive" if share > expected else "negative"), share
