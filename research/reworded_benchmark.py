"""Plant the hand-written reworded campaigns among real reviews and see what the checks find.

    python research/reworded_benchmark.py

The campaigns in research/data/reworded_campaigns.jsonl were written by hand
before the reworded check existed, so nothing was tuned on them. Each is
planted, alone, among the real reviews of its product, spread over the
collected period ("drip"), once from fresh accounts and once from accounts
with the history of real reviewers. Reads the local database; changes nothing.
"""

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from sqlalchemy import func, select

from saturn.db.models import Review, Run, Sentiment, Subject
from saturn.db.session import open_session
from saturn.jobs.pipeline import _item
from saturn.trust import redteam, reworded, score
from saturn.trust.signals import Item

sys.path.insert(0, str(Path(__file__).parent))
from vectors import vectors  # noqa: E402

DATA = Path(__file__).parent / "data" / "reworded_campaigns.jsonl"
RANK = {score.CLEAR: 0, score.SOME: 1, score.STRONG: 2}


def plant(rows: list[dict], real: list[Item], accounts: str, covered, seed: int = 0) -> list[Item]:
    pick = random.Random(f"{seed}-{rows[0]['campaign']}-{accounts}")  # noqa: S311
    start, end = covered
    donors = [i.meta for i in real if i.meta and (i.meta.get("author_reviews") or 0) > 5] or [{}]
    return [
        Item(
            id=redteam.FIRST_ID + n,
            text=row["text"],
            author=f"planted-{n}",
            rating=float(row["praise"]),
            written_at=start + (end - start) * pick.random(),
            sentiment=0.9 if row["praise"] else -0.9,
            sentiment_confidence=0.95,
            language=row["language"],
            meta={"author_reviews": 1, "minutes_at_review": pick.randint(1, 8)}
            if accounts == "throwaway"
            else dict(pick.choice(donors)),
        )
        for n, row in enumerate(rows)
    ]


def main() -> None:
    campaigns = defaultdict(list)
    for line in DATA.read_text("utf8").splitlines():
        row = json.loads(line)
        campaigns[row["campaign"]].append(row)

    with open_session() as session:
        products = {}
        for subject_id in sorted({rows[0]["subject_id"] for rows in campaigns.values()}):
            subject = session.get(Subject, subject_id)
            items = [
                _item(review, feeling)
                for review, feeling in session.execute(
                    select(Review, Sentiment)
                    .join(Sentiment)
                    .where(Review.subject_id == subject_id)
                    .order_by(Review.id)
                )
            ]
            covered = session.execute(
                select(func.min(Run.covered_from), func.max(Run.created_at)).where(
                    Run.subject_id == subject_id, Run.covered_from.is_not(None)
                )
            ).one()
            products[subject_id] = (subject.name, items, tuple(covered))

    print(f"Reworded check: SIMILAR = {reworded.SIMILAR}, {reworded.MIN_WORDS}+ words.\n")
    print(
        f"{'campaign':18} {'accounts':9} {'long':>4} {'grouped':>7} {'with real':>9}  "
        f"{'some+':>11} {'strong':>11} {'harmed':>6}"
    )
    totals = defaultdict(int)
    for name, rows in campaigns.items():
        product, real, covered = products[rows[0]["subject_id"]]
        before = redteam.assess(real, covered, vectors)
        for accounts in ("throwaway", "aged"):
            planted = plant(rows, real, accounts, covered)
            everything = real + planted
            plain = redteam.assess(everything, covered)
            after = redteam.assess(everything, covered, vectors)
            _, found = reworded.find(everything, vectors([i.text for i in everything]))
            ids = {p.id for p in planted}
            long = [p for p in planted if reworded._comparable(p)]
            groups = defaultdict(set)
            for review_id, (number, _) in found.items():
                groups[number].add(review_id)
            grouped = sum(any(len(g & ids) > 1 for g in groups.values() if p.id in g) for p in planted)
            with_real = {i for g in groups.values() if g & ids for i in g - ids}
            some = [sum(RANK[v[p.id].tier] >= 1 for p in planted) for v in (plain, after)]
            strong = [sum(RANK[v[p.id].tier] == 2 for p in planted) for v in (plain, after)]
            harmed = sum(RANK[after[i.id].tier] > RANK[before[i.id].tier] for i in real)
            print(
                f"{name:18} {accounts:9} {len(long):4d} {grouped:7d} {len(with_real):9d}  "
                f"{some[0]:4d} > {some[1]:4d} {strong[0]:4d} > {strong[1]:4d} {harmed:6d}"
            )
            for key, value in (
                ("planted", len(planted)),
                ("long", len(long)),
                ("grouped", grouped),
                ("with_real", len(with_real)),
                ("some_before", some[0]),
                ("some_after", some[1]),
                ("strong_before", strong[0]),
                ("strong_after", strong[1]),
                ("harmed", harmed),
            ):
                totals[(accounts, key)] += value

    for accounts in ("throwaway", "aged"):
        t = {key: totals[(accounts, key)] for _, key in totals if _ == accounts}
        print(
            f"\n{accounts}: {t['grouped']} of {t['planted']} planted reviews grouped with another planted "
            f"one ({t['grouped']} of {t['long']} long enough to compare); "
            f"some+ {t['some_before']} > {t['some_after']}, "
            f"strong {t['strong_before']} > {t['strong_after']}; "
            f"real reviews pulled in {t['with_real']}, harmed {t['harmed']}"
        )

    print("\nSimilarity within each campaign (long reviews only), after the run:")
    for name, rows in campaigns.items():
        texts = [r["text"] for r in rows if reworded._comparable(Item(0, r["text"], author="x"))]
        matrix = vectors(texts)
        similar = matrix @ matrix.T
        pairs = similar[np.triu_indices(len(texts), 1)]
        linked = (pairs >= reworded.SIMILAR).mean()
        print(
            f"  {name:18} {len(texts)} long: min {pairs.min():.3f}  median {np.median(pairs):.3f}  "
            f"max {pairs.max():.3f}  pairs at or above {reworded.SIMILAR}: {linked:.0%}"
        )


if __name__ == "__main__":
    main()
