"""Near-identical text posted by different reviewers, grouped into clusters."""

from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from sklearn.feature_extraction.text import TfidfVectorizer

from saturn.trust.signals import COPIED, Item, Signal

MIN_WORDS = 8  # "great game, would recommend" is said independently by thousands
MIN_CHARS = 40
LONG_WORDS, LONG_CHARS = 20, 100  # shorter shared text needs a second kind of evidence
SIMILARITY = 0.85
BLOCK = 1000
BOXES = "☐☑☒✅❎⬜🔲🔳"  # ticked-box templates: the same form, different answers


@dataclass
class Cluster:
    number: int
    reviews: list[int]
    authors: int
    hours: float | None
    sample: str

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def find(items: list[Item]) -> tuple[list[Cluster], dict[int, tuple[int, Signal]]]:
    """Clusters, and for each member review its cluster number and signal."""
    pool = [i for i in items if _comparable(i.text)]
    if len(pool) < 2:
        return [], {}
    matrix = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(4, 5), sublinear_tf=True, dtype=np.float32
    ).fit_transform(" ".join(i.text.lower().split()) for i in pool)

    rows, columns = [], []
    for start in range(0, matrix.shape[0], BLOCK):
        block = (matrix[start : start + BLOCK] @ matrix.T).tocoo()
        close = (block.data >= SIMILARITY) & (block.row + start < block.col)
        rows.extend(block.row[close] + start)
        columns.extend(block.col[close])
    if not rows:
        return [], {}
    size = len(pool)
    graph = csr_matrix((np.ones(len(rows)), (rows, columns)), shape=(size, size))
    _, membership = connected_components(graph, directed=False)

    groups: dict[int, list[Item]] = {}
    for item, group in zip(pool, membership, strict=True):
        groups.setdefault(int(group), []).append(item)

    clusters, signals = [], {}
    for members in sorted(groups.values(), key=len, reverse=True):
        # One person repeating themselves is not a group.
        authors = len({m.author or f"unknown-{m.id}" for m in members})
        if authors < 2:
            continue
        times = sorted(m.written_at for m in members if m.written_at)
        hours = (times[-1] - times[0]).total_seconds() / 3600 if len(times) > 1 else None
        cluster = Cluster(len(clusters) + 1, [m.id for m in members], authors, hours, members[0].text[:300])
        clusters.append(cluster)
        distinctive = all(_at_least(m.text, LONG_WORDS, LONG_CHARS) for m in members)
        weight = 0.45 if authors == 2 or not distinctive else 0.6 if authors < 5 else 0.75
        signal = Signal(
            "copied_text",
            COPIED,
            weight,
            f"Nearly the same text was posted by {authors} different accounts.",
        )
        signals.update({m.id: (cluster.number, signal) for m in members})
    return clusters, signals


def _comparable(text: str) -> bool:
    return _at_least(text, MIN_WORDS, MIN_CHARS) and sum(c in BOXES for c in text) < 3


def _at_least(text: str, words: int, chars: int) -> bool:
    # Chinese, Japanese and Thai do not put spaces between words.
    spaceless = sum(0x2E7F < ord(c) < 0x1F000 or 0x0E00 <= ord(c) <= 0x0E7F for c in text)
    return len(text) >= chars and (len(text.split()) >= words or spaceless >= chars)
