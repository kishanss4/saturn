"""How close do honest reviews by different accounts come? Picks the reworded-copy threshold.

    python research/reworded_threshold.py

Reads the Steam reviews in the local database (read-only), embeds each whole
review once (cached in var/research/), and prints, per product and overall:
the similarity of pairs written by different accounts, and how many reviews
would join a group at each threshold. The closest pairs are written to
var/research/reworded_pairs.txt for reading by hand.
"""

import sys
from collections import Counter
from pathlib import Path

import numpy as np
from sqlalchemy import func, select

from saturn.db.models import Review, Run, Sentiment, Subject
from saturn.db.session import open_session
from saturn.jobs.pipeline import _item
from saturn.trust import copies, engine, reworded, score
from saturn.trust.signals import Item
from saturn.understand.sentences import plain

sys.path.insert(0, str(Path(__file__).parent))
from vectors import vectors  # noqa: E402

PAIRS = Path(__file__).resolve().parents[1] / "var" / "research" / "reworded_pairs.txt"
THRESHOLDS = (0.80, 0.85, 0.88, 0.90, 0.91, 0.92, 0.93, 0.94, 0.95, 0.96, 0.97, 0.98)
TOP = 200


def groups(n: int, pairs: list[tuple[int, int]]) -> list[list[int]]:
    parent = list(range(n))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in pairs:
        parent[root(a)] = root(b)
    found: dict[int, list[int]] = {}
    for i in range(n):
        found.setdefault(root(i), []).append(i)
    return [g for g in found.values() if len(g) > 1]


def main() -> None:
    with open_session() as session:
        steam = select(Subject).where(Subject.source == "steam").order_by(Subject.id)
        subjects = session.scalars(steam).all()
        products = {
            s.name: [
                _item(review, feeling)
                for review, feeling in session.execute(
                    select(Review, Sentiment)
                    .join(Sentiment)
                    .where(Review.subject_id == s.id)
                    .order_by(Review.id)
                )
            ]
            for s in subjects
        }
        covered = {
            s.name: session.execute(
                select(func.min(Run.covered_from), func.max(Run.created_at)).where(
                    Run.subject_id == s.id, Run.covered_from.is_not(None)
                )
            ).one()
            for s in subjects
        }
    every = [i for items in products.values() for i in items]
    table = vectors([i.text for i in every])
    vector_of = {i.id: v for i, v in zip(every, table, strict=True)}

    histogram = np.zeros(2001, np.int64)  # similarity in steps of 0.001
    top: list[tuple[float, str, Item, Item, bool]] = []
    total = Counter()
    for name, items in products.items():
        clusters, copied = copies.find(items)
        pool = [i for i in items if reworded._comparable(i)]
        matrix = np.stack([vector_of[i.id] for i in pool])
        similar = matrix @ matrix.T
        rows, columns = np.triu_indices(len(pool), 1)
        values = similar[rows, columns]
        different = np.array([pool[a].author != pool[b].author for a, b in zip(rows, columns, strict=True)])
        rows, columns, values = rows[different], columns[different], values[different]
        np.add.at(histogram, np.clip(np.round((values + 1) * 1000).astype(int), 0, 2000), 1)
        best = np.argsort(-values)[:TOP]
        top += [
            (float(values[k]), name, pool[rows[k]], pool[columns[k]], pool[rows[k]].id in copied)
            for k in best
        ]

        print(f"\n{name}: {len(items)} reviews, {len(pool)} with 15+ words, {len(values):,} pairs")
        print(f"  verbatim copy clusters already found: {len(clusters)} covering {len(copied)} reviews")
        quantiles = np.quantile(values, [0.5, 0.9, 0.99, 0.999, 0.9999])
        print(
            "  pair similarity  median {:.3f}  90% {:.3f}  99% {:.3f}  99.9% {:.3f}  99.99% {:.3f}  "
            "max {:.3f}".format(*quantiles, values.max())
        )
        print(
            f"  {'threshold':>9} {'pairs':>7} {'in groups':>9} {'new':>5} {'share':>6} {'groups':>6} "
            f"{'3+':>3} {'largest':>7}"
        )
        for threshold in THRESHOLDS:
            keep = values >= threshold
            found = groups(len(pool), list(zip(rows[keep].tolist(), columns[keep].tolist(), strict=True)))
            members = [pool[i] for g in found for i in g]
            new = sum(m.id not in copied for m in members)
            total[threshold] += new
            sizes = sorted((len({pool[i].author for i in g}) for g in found), reverse=True)
            print(
                f"  {threshold:9.2f} {int(keep.sum()):7d} {len(members):9d} {new:5d} {new / len(pool):6.2%} "
                f"{len(found):6d} {sum(s >= 3 for s in sizes):3d} {sizes[0] if sizes else 0:7d}"
            )
        total["pool"] += len(pool)
        total["reviews"] += len(items)

    cumulative = np.cumsum(histogram[::-1])[::-1]
    print(f"\nAll products: {total['reviews']} reviews, {total['pool']} with 15+ words")
    print("  reviews pulled into a group that the verbatim check had not already flagged:")
    for threshold in THRESHOLDS:
        pairs = cumulative[int(round((threshold + 1) * 1000))]
        share = total[threshold] / total["pool"]
        print(
            f"  {threshold:.2f}: {total[threshold]:4d} reviews ({share:.2%} of those with 15+ words), "
            f"{pairs:,} pairs"
        )

    print(f"\nWith the module as built (SIMILAR = {reworded.SIMILAR}), honest reviews only:")
    for name, items in products.items():
        found, signals = reworded.find(items, np.stack([vector_of[i.id] for i in items]))
        verdicts = engine.assess(items, covered=[tuple(covered[name])]).verdicts
        moved = Counter()
        for review_id, (_, signal) in signals.items():
            verdict = verdicts[review_id]
            if verdict.cluster is None:
                moved[(verdict.tier, score.combine([*verdict.signals, signal])[1])] += 1
        print(
            f"  {name}: {len(found)} groups, accounts per group {[g.authors for g in found]}, "
            f"{len(signals)} reviews; tier before > after: {dict(moved)}"
        )

    top.sort(key=lambda t: -t[0])
    PAIRS.parent.mkdir(parents=True, exist_ok=True)
    with PAIRS.open("w", encoding="utf8") as out:
        for value, name, a, b, verbatim in top[:TOP]:
            out.write(f"{value:.3f} {name} {a.id} {b.id}{' VERBATIM' if verbatim else ''}\n")
            for item in (a, b):
                text = " ".join(plain(item.text).split())
                when = f"{item.written_at:%m-%d %H:%M}"
                out.write(f"   [{item.rating} {when} {len(text.split())}w] {text[:400]}\n")
    print(f"\nClosest {TOP} pairs written to {PAIRS}")


if __name__ == "__main__":
    main()
