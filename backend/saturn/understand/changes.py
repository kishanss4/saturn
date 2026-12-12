"""When opinion changed, and which themes moved at the same time.

This dates changes. It cannot say what caused them, and wording must not either.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from math import sqrt

import numpy as np

from saturn.understand.score import ENOUGH

ALPHA = 0.01
SMALLEST = 0.10  # share: smaller changes are not worth a reader's time
MOST = 4
SHUFFLES = 500
SIDE_DAYS = 3  # a shorter stretch is a surge, which the trust timing check reports
MOVED, MOVED_Z = 0.03, 3.0  # a theme is listed when its share moved this far, beyond chance


@dataclass(frozen=True)
class Day:
    day: date
    hits: int  # reviews that are positive, or that mention the theme
    total: int


@dataclass(frozen=True)
class Move:
    theme: int
    before: float
    after: float


@dataclass(frozen=True)
class Change:
    """`before` covers since..last_before and `after` covers day..until."""

    since: date
    last_before: date
    day: date
    until: date
    before: float
    after: float
    reviews_before: int
    reviews_after: int
    p: float
    theme: int | None = None  # None: the share of positive reviews
    moves: tuple[Move, ...] = ()


def daily(rows: Iterable[tuple[date, bool]], covered: set[date] | None = None) -> list[Day]:
    """Daily counts from one (day, hit) pair per review."""
    rows = [row for row in rows if covered is None or row[0] in covered]
    totals, hits = Counter(day for day, _ in rows), Counter(day for day, hit in rows if hit)
    return [Day(day, hits[day], totals[day]) for day in sorted(totals)]


def report(positive: list[Day], mentions: dict[int, list[Day]]) -> list[Change]:
    """Changes in opinion and in each theme, oldest first."""
    changes = find(positive)
    for theme, days in mentions.items():
        # Looking at many themes is many chances of a false alarm, so each must clear a higher bar.
        found = find(days, ALPHA / len(mentions), SHUFFLES * len(mentions))
        changes += [replace(change, theme=theme) for change in found]
    changes = [replace(c, moves=tuple(moved(mentions, c))) for c in changes]
    return sorted(changes, key=lambda c: (c.day, c.theme is not None, c.theme))


def find(days: list[Day], alpha: float = ALPHA, shuffles: int = SHUFFLES) -> list[Change]:
    """Days on which the share moved to a new level, for covered days only."""
    days = sorted((d for d in days if d.total), key=lambda d: d.day)
    counts = np.array([(d.hits, d.total) for d in days], float).reshape(-1, 2)
    rng = np.random.default_rng(0)
    found, spans = [], [(0, len(days))]
    while spans:
        start, end = spans.pop()
        if best := _split(counts[start:end], alpha, shuffles, rng):
            at = start + best[1]
            found.append((best[0], at, best[2]))
            spans += [(start, at), (at, end)]

    found = sorted(found, reverse=True)[:MOST]
    while True:
        changes = _describe(days, counts, {at: p for _, at, p in found})
        # Later splits shorten the stretches on each side, which can shrink an earlier change.
        small = [c.day for c in changes if abs(c.after - c.before) < SMALLEST]
        if not small:
            return changes
        found.remove(next(f for f in reversed(found) if days[f[1]].day in small))


def _split(counts: np.ndarray, alpha: float, shuffles: int, rng) -> tuple[float, int, float] | None:
    """Gain, position and p-value of the best split, if it passes."""
    if len(counts) < 2 * SIDE_DAYS:
        return None
    gains, gaps = _gains(counts)
    at = int(gains.argmax())
    if not gains[at] or abs(gaps[at]) < SMALLEST:
        return None
    # Each shuffle also gets to pick its own best split. Comparing with a fixed one would
    # ignore that we searched, and noise would pass far more often than 1 time in 100.
    beaten, limit, block = 0, alpha * (shuffles + 1), 500
    for start in range(0, shuffles, block):
        orders = rng.permuted(np.tile(np.arange(len(counts)), (min(block, shuffles - start), 1)), axis=1)
        beaten += int((_gains(counts[orders])[0].max(-1) >= gains[at] * (1 - 1e-9)).sum())
        if beaten + 1 >= limit:
            return None
    return float(gains[at]), at + SIDE_DAYS, (beaten + 1) / (shuffles + 1)


def _gains(counts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each split, how much variation it explains and the change in share.

    Both are weighted by the number of reviews, so a day with one review counts as one review.
    """
    running, whole = counts.cumsum(-2), counts.sum(-2, keepdims=True)
    left = running[..., SIDE_DAYS - 1 : -SIDE_DAYS, :]
    right = whole - left
    gaps = right[..., 0] / right[..., 1] - left[..., 0] / left[..., 1]
    gains = gaps**2 * left[..., 1] * right[..., 1] / whole[..., 1]
    return np.where(np.minimum(left[..., 1], right[..., 1]) >= ENOUGH, gains, 0), gaps


def _describe(days: list[Day], counts: np.ndarray, splits: dict[int, float]) -> list[Change]:
    edges = [0, *sorted(splits), len(days)]
    changes = []
    for start, at, end in zip(edges, edges[1:], edges[2:], strict=False):
        before, after = counts[start:at].sum(0), counts[at:end].sum(0)
        changes.append(
            Change(
                since=days[start].day,
                last_before=days[at - 1].day,
                day=days[at].day,
                until=days[end - 1].day,
                before=float(before[0] / before[1]),
                after=float(after[0] / after[1]),
                reviews_before=int(before[1]),
                reviews_after=int(after[1]),
                p=splits[at],
            )
        )
    return changes


def moved(mentions: dict[int, list[Day]], change: Change) -> list[Move]:
    """Themes whose share of reviews differs between the two sides of a change, largest first."""
    moves = []
    for theme, days in mentions.items():
        before = [d for d in days if change.since <= d.day <= change.last_before]
        after = [d for d in days if change.day <= d.day <= change.until]
        hits, totals = (
            [sum(getattr(d, name) for d in side) for side in (before, after)] for name in ("hits", "total")
        )
        if not all(totals) or theme == change.theme:
            continue
        shares, pooled = [h / t for h, t in zip(hits, totals, strict=True)], sum(hits) / sum(totals)
        error = sqrt(pooled * (1 - pooled) * (1 / totals[0] + 1 / totals[1]))
        gap = abs(shares[1] - shares[0])
        if gap >= MOVED and gap >= MOVED_Z * error:
            moves.append(Move(theme, *shares))
    return sorted(moves, key=lambda m: -abs(m.after - m.before))
