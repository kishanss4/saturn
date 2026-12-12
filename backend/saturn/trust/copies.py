"""Near-identical text posted by different reviewers, grouped into clusters."""

from dataclasses import dataclass

import numpy as np
from rapidfuzz.distance import LCSseq
from sklearn.feature_extraction.text import TfidfVectorizer

from saturn.trust.signals import COPIED, Item, Signal

MIN_WORDS = 8  # "great game, would recommend" is said independently by thousands
MIN_CHARS = 40
LONG_WORDS, LONG_CHARS = 20, 100  # shorter shared text needs a second kind of evidence
SIMILARITY = 0.85
# Longer texts are also compared word by word, in order. A script with swapped
# words keeps its order. Among 10,000 real Steam reviews the closest pair of
# independent writers shared 0.47 of their sequence (2026-12-12).
CANDIDATE, SAME_ORDER = 0.15, 0.6
BLOCK = 1000
BOXES = "☐☑☒✅❎⬜🔲🔳"  # ticked-box templates: the same form, different answers


@dataclass
class Cluster:
    number: int
    reviews: list[int]
    authors: int | None  # None when the source does not say who wrote some of them
    hours: float | None
    sample: str

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def find(items: list[Item]) -> tuple[list[Cluster], dict[int, tuple[int, Signal]]]:
    """Clusters, and for each member review its cluster number and signal."""
    pool = [i for i in items if not i.typed_by_staff and _comparable(i.text)]
    if len(pool) < 2:
        return [], {}
    matrix = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(4, 5), sublinear_tf=True, dtype=np.float32
    ).fit_transform(" ".join(i.text.lower().split()) for i in pool)

    words = [_sequence(i.text) if _at_least(i.text, LONG_WORDS, LONG_CHARS) else None for i in pool]
    long = np.array([w is not None for w in words])
    parent = list(range(len(pool)))

    def root(n: int) -> int:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for start in range(0, matrix.shape[0], BLOCK):
        block = (matrix[start : start + BLOCK] @ matrix.T).tocoo()
        rows, columns, values = block.row + start, block.col, block.data
        same = (values >= SIMILARITY) & (rows < columns)
        for row, column in zip(rows[same].tolist(), columns[same].tolist(), strict=True):
            parent[root(row)] = root(column)
        maybe = (values >= CANDIDATE) & (values < SIMILARITY) & (rows < columns) & long[rows] & long[columns]
        for row, column in zip(rows[maybe].tolist(), columns[maybe].tolist(), strict=True):
            if root(row) != root(column) and _same_order(words[row], words[column]):
                parent[root(row)] = root(column)

    groups: dict[int, list[Item]] = {}
    for index, item in enumerate(pool):
        groups.setdefault(root(index), []).append(item)

    clusters, signals = [], {}
    for members in sorted(groups.values(), key=len, reverse=True):
        # One person repeating themselves is not a group.
        authors = len({m.author for m in members}) if all(m.author for m in members) else None
        if len(members) < 2 or authors == 1:
            continue
        times = sorted(m.written_at for m in members if m.written_at)
        hours = (times[-1] - times[0]).total_seconds() / 3600 if len(times) > 1 else None
        cluster = Cluster(len(clusters) + 1, [m.id for m in members], authors, hours, members[0].text[:300])
        clusters.append(cluster)
        distinctive = all(_at_least(m.text, LONG_WORDS, LONG_CHARS) for m in members)
        if authors is None:
            weight = 0.45  # it could be one person sending the same thing again
            detail = (
                f"Nearly the same text appears {len(members)} times. "
                "The source does not say whether different people sent it."
            )
        else:
            weight = 0.45 if authors == 2 or not distinctive else 0.6 if authors < 5 else 0.75
            detail = f"Nearly the same text was posted by {authors} different accounts."
        signal = Signal("copied_text", COPIED, weight, detail)
        signals.update({m.id: (cluster.number, signal) for m in members})
    return clusters, signals


def _same_order(a: list[str], b: list[str]) -> bool:
    return LCSseq.normalized_similarity(a, b, score_cutoff=SAME_ORDER) >= SAME_ORDER


def _sequence(text: str) -> list[str]:
    words = text.lower().split()
    return words if len(words) >= LONG_WORDS else list(text.lower())


def _comparable(text: str) -> bool:
    return _at_least(text, MIN_WORDS, MIN_CHARS) and sum(c in BOXES for c in text) < 3


def _at_least(text: str, words: int, chars: int) -> bool:
    # Chinese, Japanese and Thai do not put spaces between words.
    spaceless = sum(0x2E7F < ord(c) < 0x1F000 or 0x0E00 <= ord(c) <= 0x0E7F for c in text)
    return len(text) >= chars and (len(text.split()) >= words or spaceless >= chars)
