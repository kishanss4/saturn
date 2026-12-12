"""Combine signals into one risk figure and a tier."""

from collections import defaultdict

from saturn.trust.signals import COPIED, MACHINE, Signal

VERSION = "trust-1"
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

    clean = 1.0
    for weight in strongest.values():
        clean *= 1 - weight
    risk = round(100 * (1 - clean))

    solid = {family for family, weight in strongest.items() if weight > WEAK}
    # Detectors of generated text make mistakes on real people, so they never
    # count as one of the two families that make a case strong.
    corroborated = len(solid - {MACHINE}) >= 2 or strongest[COPIED] >= 0.6
    if risk >= STRONG_FROM and corroborated:
        return risk, STRONG
    risk = min(risk, STRONG_FROM - 1)
    return risk, SOME if risk >= SOME_FROM else CLEAR
