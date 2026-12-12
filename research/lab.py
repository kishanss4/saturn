"""Run the red-team grid on every collected product and save the results.

    python research/lab.py            every product with at least 500 reviews
    python research/lab.py 1 4        only these subject ids

Reads the local database and writes docs/lab/results.json. Changes nothing else.
"""

import json
import sys
from pathlib import Path

from saturn.db.models import Review, Run, Sentiment, Subject
from saturn.db.session import open_session
from saturn.jobs.pipeline import _item
from saturn.trust import engine, redteam, score
from sqlalchemy import func, select

OUT = Path(__file__).resolve().parents[1] / "docs" / "lab" / "results.json"


def main(wanted: list[int]) -> None:
    products = []
    with open_session() as session:
        for subject in session.scalars(select(Subject).order_by(Subject.id)):
            if wanted and subject.id not in wanted:
                continue
            rows = session.execute(
                select(Review, Sentiment)
                .join(Sentiment)
                .where(Review.subject_id == subject.id)
                .order_by(Review.id)
            ).all()
            start, end = session.execute(
                select(func.min(Run.covered_from), func.max(Run.created_at)).where(
                    Run.subject_id == subject.id, Run.covered_from.is_not(None)
                )
            ).one()
            if len(rows) < 500 or start is None:
                continue
            items = [_item(review, feeling) for review, feeling in rows]
            background = engine.assess(items, covered=[(start, end)]).verdicts.values()
            results = redteam.grid(items, (start, end))
            products.append(
                {
                    "name": subject.name,
                    "source": subject.source,
                    "reviews": len(items),
                    "days": (end - start).days,
                    "background": {
                        tier: sum(v.tier == tier for v in background) / len(items)
                        for tier in (score.SOME, score.STRONG)
                    },
                    "results": [r.as_dict() for r in results],
                }
            )
            print(f"\n{subject.name}: {len(items)} reviews over {(end - start).days} days")
            print(
                f"{'text':9} {'timing':6} {'accounts':10} {'size':>5} {'some+':>6} {'strong':>6} "
                f"{'harmed':>7}  score before > attacked > defended"
            )
            for r in results:
                print(
                    f"{r.text:9} {r.timing:6} {r.accounts:10} {r.size:5.0%} {r.caught_some:6.0%} "
                    f"{r.caught_strong:6.0%} {r.collateral:7.2%}  {r.score_before:.1%} > "
                    f"{r.score_attacked:.1%} > {r.score_defended:.1%}",
                    flush=True,
                )
            OUT.parent.mkdir(exist_ok=True)
            OUT.write_text(json.dumps({"version": score.VERSION, "products": products}, indent=1), "utf8")


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]])
