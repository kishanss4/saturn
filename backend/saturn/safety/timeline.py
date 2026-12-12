"""Complaints per month about a recalled part, beside the recall dates.

This describes history. It does not predict a recall.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime

from saturn.safety.records import Record, component


def component_series(
    complaints: Iterable[tuple[datetime | None, list[str]]], records: list[Record]
) -> list[dict]:
    """One series per recalled component, from (date filed, components) pairs."""
    recalls = defaultdict(list)
    for record in records:
        if record.component:
            recalls[record.component].append(record)
    dates = defaultdict(list)
    for filed, parts in complaints:
        for name in {component(part) for part in parts}:
            dates[name].append(filed and filed.date())
    return [
        _series(name, dates[name], sorted(found, key=lambda r: r.published))
        for name, found in sorted(recalls.items())
    ]


def _series(name: str, dates: list, recalls: list[Record]) -> dict:
    dated = [d for d in dates if d]
    counts = Counter((d.year, d.month) for d in dated)
    ends = [(d.year, d.month) for d in [*dated, *(r.published for r in recalls)]]
    (year, month), last = min(ends), max(ends)
    months = []
    while (year, month) <= last:
        months.append({"month": f"{year}-{month:02}", "count": counts[year, month]})
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return {
        "component": name,
        "months": months,
        "recalls": [
            {
                "record_id": r.record_id,
                "published": r.published.isoformat(),
                "complaints_before": sum(d < r.published for d in dated),
            }
            for r in recalls
        ],
        "undated": len(dates) - len(dated),
    }
