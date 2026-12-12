"""Public, on-platform account activity.

This reads only what the platform attaches to a review, plus the same hashed
account's other reviews inside SATURN. It never looks up who a person is or
searches for them elsewhere.
"""

from collections import defaultdict

from saturn.trust.signals import REVIEWER, Item, Signal


def check(item: Item) -> list[Signal]:
    meta, signals = item.meta or {}, []
    minutes = meta.get("minutes_at_review")
    if minutes is not None and minutes < 10:
        # An early refund explains a quick negative review, so praise counts for more.
        praise = (item.rating or 0) >= 0.75
        signals.append(
            Signal("barely_used", REVIEWER, 0.3 if praise else 0.1, f"Written after {minutes} min of use.")
        )
    if meta.get("received_free"):
        signals.append(
            Signal("received_free", REVIEWER, 0.2, "The platform marks this copy as received for free.")
        )
    if meta.get("author_reviews") == 1:
        signals.append(
            Signal("first_review", REVIEWER, 0.08, "The account's only review. Common for real people too.")
        )
    return signals


def rapid_posting(history: list[Item], window_minutes: int = 10, minimum: int = 4) -> dict[int, Signal]:
    """Accounts that posted several reviews within minutes. `history` may span products."""
    by_author = defaultdict(list)
    for item in history:
        if item.author and item.written_at:
            by_author[item.author].append(item)
    flagged = {}
    for items in by_author.values():
        items.sort(key=lambda i: i.written_at)
        start = 0
        for end, item in enumerate(items):
            while (item.written_at - items[start].written_at).total_seconds() > window_minutes * 60:
                start += 1
            size = end - start + 1
            if size >= minimum:
                signal = Signal(
                    "rapid_posting",
                    REVIEWER,
                    0.45,
                    f"The account posted {size} reviews within {window_minutes} minutes.",
                )
                flagged.update({member.id: signal for member in items[start : end + 1]})
    return flagged
