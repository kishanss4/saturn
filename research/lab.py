"""Run the red-team grid on every collected product and save the results.

    python research/lab.py                  every product with at least 500 reviews
    python research/lab.py 1 4              only these subject ids
    python research/lab.py --reworded 1 6   also check reworded copies with whole-review vectors,
                                            and show each attack without and with that check

Reads the local database and writes docs/lab/results.json, or docs/lab/reworded.json
with --reworded. Changes nothing else. --reworded needs the text model; vectors are
cached in var/research/, so each text is embedded once.
"""

import json
import sys
from pathlib import Path

from sqlalchemy import func, select

from saturn.db.models import Review, Run, Sentiment, Subject
from saturn.db.session import open_session
from saturn.jobs.pipeline import _item
from saturn.trust import redteam, score

LAB = Path(__file__).resolve().parents[1] / "docs" / "lab"


def main(wanted: list[int], with_vectors: bool) -> None:
    embed = None
    if with_vectors:
        sys.path.insert(0, str(Path(__file__).parent))
        from vectors import vectors as embed
    out = LAB / ("reworded.json" if with_vectors else "results.json")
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
            background = redteam.assess(items, (start, end), embed).values()
            results = redteam.grid(items, (start, end), embed=embed)
            plain = redteam.grid(items, (start, end)) if with_vectors else results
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
                    **({"without_reworded": [r.as_dict() for r in plain]} if with_vectors else {}),
                }
            )
            print(f"\n{subject.name}: {len(items)} reviews over {(end - start).days} days")
            print(f"background: {products[-1]['background']}")
            before = "without reworded check     with it  " if with_vectors else ""
            print(
                f"{'':33}{before}\n{'text':9} {'timing':6} {'accounts':10} {'size':>5} "
                + (f"{'some+':>6} {'strong':>6} {'harmed':>7} | " if with_vectors else "")
                + f"{'some+':>6} {'strong':>6} {'harmed':>7}  score before > attacked > defended"
            )
            for r, p in zip(results, plain, strict=True):
                print(
                    f"{r.text:9} {r.timing:6} {r.accounts:10} {r.size:5.0%} "
                    + (
                        f"{p.caught_some:6.0%} {p.caught_strong:6.0%} {p.collateral:7.2%} | "
                        if with_vectors
                        else ""
                    )
                    + f"{r.caught_some:6.0%} {r.caught_strong:6.0%} {r.collateral:7.2%}  "
                    f"{r.score_before:.1%} > {r.score_attacked:.1%} > {r.score_defended:.1%}",
                    flush=True,
                )
            out.parent.mkdir(exist_ok=True)
            out.write_text(json.dumps({"version": score.VERSION, "products": products}, indent=1), "utf8")


if __name__ == "__main__":
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    main([int(a) for a in sys.argv[1:] if a not in flags], "--reworded" in flags)
