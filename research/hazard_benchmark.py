"""Does the hazard check tell real danger from "this game is fire"?

Every sentence contained a hazard word when collected ("shock" was narrowed to
electric shock afterwards), so this measures the model step only.
Harmful ones come from NHTSA complaints. Harmless ones come from the same
complaints ("there were no injuries") and from Steam reviews. Claude labelled
them by reading each one; no second person checked the labels.

    python research/hazard_benchmark.py            choose on the development half
    python research/hazard_benchmark.py --test     report on the test half, once
"""

import argparse
import json
import sys

import numpy as np

from saturn.config import ROOT
from saturn.safety.hazards import CLAIMS, THRESHOLD, entailment

DATA = ROOT / "research" / "data" / "hazard_sentences.jsonl"
SPEC = "The product physically hurt someone or could hurt someone."  # the wording first proposed


def precision_recall(chosen: np.ndarray, harm: np.ndarray) -> str:
    hits = (chosen & harm).sum()
    return f"precision {hits / max(chosen.sum(), 1):.2f} ({hits}/{chosen.sum()}), " \
           f"recall {hits / harm.sum():.2f} ({hits}/{harm.sum()})"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    split = "test" if args.test else "dev"
    rows = [json.loads(line) for line in DATA.read_text(encoding="utf8").splitlines()]
    rows = [row for row in rows if row["split"] == split]
    texts = [row["sentence"] for row in rows]
    harm = np.array([row["harm"] for row in rows])
    nhtsa = np.array([row["source"] == "nhtsa" for row in rows])
    print(f"{split}: {harm.sum()} harmful, {(~harm & nhtsa).sum()} harmless from NHTSA, "
          f"{(~harm & ~nhtsa).sum()} harmless from Steam")

    if args.test:
        chosen = np.array(entailment(texts)) >= THRESHOLD
        print(f"all    {precision_recall(chosen, harm)}")
        print(f"NHTSA  {precision_recall(chosen[nhtsa], harm[nhtsa])}")
        harmless = ~harm & ~nhtsa
        print(f"harmless Steam sentences accepted: {(chosen & harmless).sum()}/{harmless.sum()}")
        return
    for claims in [(SPEC,), *((claim,) for claim in CLAIMS), CLAIMS]:
        scores = np.array(entailment(texts, claims))
        print("\n" + " / ".join(claims))
        for threshold in (0.4, 0.5, 0.6, 0.65, 0.7, 0.75, 0.8):
            print(f"  {threshold:.2f}  {precision_recall(scores >= threshold, harm)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    main()
