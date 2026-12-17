"""Combine signals into one risk figure and a tier."""

from collections import defaultdict

from saturn.trust.signals import COPIED, MACHINE, Signal

VERSION = "trust-4"
CLEAR, SOME, STRONG = "clear", "some", "strong"
SOME_FROM, STRONG_FROM = 25, 60
WEAK = 0.15  # families at or below this do not count as corroboration


def combine(signals: list[Signal]) -> tuple[int, str]:
    """Risk from 0 to 100, and a tier.

    Only the strongest signal of each family counts, because checks within a
    family tend to fire together. "Strong" needs two independent families, or
    text copied across three or more accounts. One odd trait is never enough.
    """
    strongest: dict[str, float] = defaultdict(float)
    for signal in signals:
        strongest[signal.family] = max(strongest[signal.family], signal.weight)

    risk = _risk(strongest)
    # Detectors of generated text make mistakes on real people, so a case has
    # to be strong without them.
    strongest.pop(MACHINE, None)
    solid = [family for family, weight in strongest.items() if weight > WEAK]
    corroborated = len(solid) >= 2 or strongest[COPIED] >= 0.6
    if corroborated and _risk(strongest) >= STRONG_FROM:
        return risk, STRONG
    risk = min(risk, STRONG_FROM - 1)
    return risk, SOME if risk >= SOME_FROM else CLEAR


def _risk(strongest: dict[str, float]) -> int:
    clean = 1.0
    for weight in strongest.values():
        clean *= 1 - weight
    return round(100 * (1 - clean))
