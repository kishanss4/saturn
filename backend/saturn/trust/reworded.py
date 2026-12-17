"""Reviews by different accounts that make the same points in other words.

A script reworded for each account gets past the verbatim check in copies.py.
Whole-review vectors still bring the versions together, translations included.
This is weaker evidence than verbatim copying: real players retell the same
joke in other languages, and long praise of one game converges on the same
points. So a group alone gives "some", never "strong"; a second, independent
kind of evidence is needed.
"""

from dataclasses import dataclass

import numpy as np

from saturn.trust.copies import BOXES, _at_least
from saturn.trust.signals import COPIED, Item, Signal
from saturn.understand.sentences import plain

# Among 10,968 real Steam reviews of five games (3,341 long enough, 1.6 million
# pairs by different accounts), honest pairs reached 0.928: long generic praise
# of one game in two languages. At 0.92 four reviews joined groups and none had
# more than two accounts; at 0.91 five honest accounts formed one group, and at
# 0.90 ten did (2026-12-17). Chosen before any attack was measured.
SIMILAR = 0.92
MIN_WORDS, MIN_CHARS = 15, 75  # short praise is said the same way by thousands
WEIGHT = 0.45  # as verbatim text from two accounts: needs a second kind of evidence
BLOCK = 1000


@dataclass
class Group:
    number: int
    reviews: list[int]
    authors: int
    hours: float | None
    sample: str

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def find(items: list[Item], vectors: np.ndarray) -> tuple[list[Group], dict[int, tuple[int, Signal]]]:
    """Groups, and for each member review its group number and signal.

    `vectors` holds one whole-review vector of length 1 per item, in the same
    order, as `saturn.understand.embed.embed_reviews` gives them.
    """
    if len(vectors) != len(items):
        raise ValueError(f"Need one vector per review: {len(items)} reviews, {len(vectors)} vectors.")
    chosen = [n for n, item in enumerate(items) if _comparable(item)]
    if len(chosen) < 2:
        return [], {}
    pool = [items[n] for n in chosen]
    matrix = np.asarray(vectors, np.float32)[chosen]
    authors = np.array([item.author for item in pool], dtype=object)
    parent = list(range(len(pool)))

    def root(n: int) -> int:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for start in range(0, len(pool), BLOCK):
        rows, columns = np.nonzero(matrix[start : start + BLOCK] @ matrix.T >= SIMILAR)
        rows += start
        # Only different accounts: one person rewording themselves is not a group.
        keep = (rows < columns) & (authors[rows] != authors[columns])
        for row, column in zip(rows[keep].tolist(), columns[keep].tolist(), strict=True):
            parent[root(row)] = root(column)

    groups: dict[int, list[Item]] = {}
    for index, item in enumerate(pool):
        groups.setdefault(root(index), []).append(item)

    found, signals = [], {}
    for members in sorted(groups.values(), key=len, reverse=True):
        if len(members) < 2:
            continue
        accounts = len({m.author for m in members})
        times = sorted(m.written_at for m in members if m.written_at)
        hours = (times[-1] - times[0]).total_seconds() / 3600 if len(times) > 1 else None
        group = Group(len(found) + 1, [m.id for m in members], accounts, hours, members[0].text[:300])
        found.append(group)
        signal = Signal(
            "reworded",
            COPIED,
            WEIGHT,
            f"Reviews by {accounts} different accounts make the same points in other words. "
            "A shared joke or a common opinion can do this too.",
        )
        signals.update({m.id: (group.number, signal) for m in members})
    return found, signals


def _comparable(item: Item) -> bool:
    """Named, different accounts only: without names, nothing says two people wrote them."""
    text = plain(item.text)
    return (
        bool(item.author)
        and not item.typed_by_staff
        and _at_least(text, MIN_WORDS, MIN_CHARS)
        and sum(c in BOXES for c in text) < 3  # ticked-box forms: the same form, different answers
    )
