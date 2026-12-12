"""Days with far more reviews than usual."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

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


def find(items: list[Item], partial_first_day: bool = True) -> tuple[list[Surge], dict[int, Signal]]:
    """Surges and a light signal for reviews inside lopsided ones.

    A sale, a patch or a news story also causes surges, so this is context and
    not proof. `partial_first_day` drops the oldest day, which is usually cut
    off by the collection limit.
    """
    by_day: dict[date, list[Item]] = defaultdict(list)
    for item in items:
        if item.written_at:
            by_day[item.written_at.date()].append(item)
    if not by_day:
        return [], {}
    first, last = min(by_day), max(by_day)
    if partial_first_day:
        first += timedelta(days=1)
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    if len(days) < MIN_DAYS:
        return [], {}
    counts = np.array([len(by_day.get(day, [])) for day in days])

    surges, signals = [], {}
    for index, day in enumerate(days):
        nearby = np.delete(counts, index)
        usual = float(np.median(nearby))
        # Review counts vary more than pure chance, so compare with twice the usual day.
        if counts[index] < MIN_COUNT or poisson.sf(counts[index] - 1, max(usual, 1) * 2) > 1e-4:
            continue
        direction, share = _direction(
            by_day[day], [i for d, group in by_day.items() if d != day for i in group]
        )
        surges.append(Surge(day, int(counts[index]), usual, direction, share))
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
