"""Run every check over a product's reviews."""

from collections import Counter
from dataclasses import dataclass, field

from saturn.trust import ai_text, copies, hostile, reviewer, score, text, timing
from saturn.trust.signals import Item, Signal


@dataclass
class Verdict:
    risk: int
    tier: str
    signals: list[Signal]
    ai_score: float | None = None
    cluster: int | None = None


@dataclass
class Report:
    verdicts: dict[int, Verdict]
    summary: dict = field(default_factory=dict)


def assess(
    items: list[Item],
    history: list[Item] | None = None,
    ai_scores: dict[int, float | None] | None = None,
    covered: list[timing.Period] | None = None,
) -> Report:
    """Judge every review of one product.

    `history` holds the same reviewers' reviews, on this product and others.
    `covered` holds the periods collected in full, for spotting unusual days.
    """
    ai_scores = ai_scores or {}
    clusters, copied = copies.find(items)
    surges, surged = timing.find(items, covered or [])
    rapid = reviewer.rapid_posting(history or items)

    verdicts = {}
    for item in items:
        signals = text.check(item) + reviewer.check(item) + hostile.check(item)
        cluster = None
        if item.id in copied:
            cluster, signal = copied[item.id]
            signals.append(signal)
        for found in (surged, rapid):
            if item.id in found:
                signals.append(found[item.id])
        if signal := ai_text.signal(item, ai_scores.get(item.id)):
            signals.append(signal)
        risk, tier = score.combine(signals)
        verdicts[item.id] = Verdict(risk, tier, signals, ai_scores.get(item.id), cluster)

    return Report(
        verdicts,
        {
            "version": score.VERSION,
            "clusters": [c.as_dict() for c in clusters[:50]],
            "surges": [s.as_dict() for s in surges],
            "signals": dict(Counter(s.code for v in verdicts.values() for s in v.signals)),
            "ai_checked": sum(v.ai_score is not None for v in verdicts.values()),
        },
    )
