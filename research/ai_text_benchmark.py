"""How far can an AI-text detector be trusted on reviews?

Generated reviews: two public sets, written by DeepSeek and GLM.
Human reviews: the human half of those sets, and Steam reviews posted before
ChatGPT was released (30 Nov 2022), which matter most: they are the kind of text
we score in production, and flagging one is a false accusation.

    python research/ai_text_benchmark.py MODEL
"""

import argparse
import json
import sys

import numpy as np
import pyarrow.parquet as pq
from huggingface_hub import HfApi, hf_hub_download
from saturn.analysis.classifier import Classifier
from saturn.config import ROOT
from saturn.scraping.fetcher import Fetcher
from saturn.sources.steam import REVIEWS, parse
from sklearn.metrics import roc_auc_score

CACHE = ROOT / "var" / "research"
SETS = {"deepseek": "Flowerly/modern-fake-reviews", "glm": "Flowerly/modern-fake-reviews-glm"}
# Split by game, so thresholds are chosen on one half and checked on the other.
CALIBRATE = [620, 440, 105600, 413150, 292030, 271590, 252490, 381210]
CHECK = [570, 730, 1091500, 1174180, 367520, 1145360, 227300, 322330]
BUCKETS = [(1, 20), (20, 50), (50, 100), (100, 10_000)]
CHATGPT = 1669766400


def steam_before_chatgpt(apps: list[int], pages: int = 5) -> list[str]:
    texts = []
    with Fetcher() as fetcher:
        for app in apps:
            path = CACHE / f"steam-{app}.json"
            if not path.exists():
                found, cursor = [], "*"
                for _ in range(pages):
                    request = {
                        "appid": app, "filter": 1, "languages": ["english"], "num_per_page": 100,
                        "date_range_start": 1388534400, "date_range_end": CHATGPT - 1, "cursor": cursor,
                    }
                    body = fetcher.get(REVIEWS, {"input_json": json.dumps(request)}).json()
                    # An edit made later could contain generated text.
                    keep = {str(r["recommendationid"]) for r in body["response"].get("reviews", [])
                            if r["timestamp_updated"] < CHATGPT}
                    found += [r.body for r in parse(body, "").reviews if r.external_id in keep]
                    cursor = body["response"].get("cursor")
                    if not cursor:
                        break
                CACHE.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(found), encoding="utf8")
            texts += json.loads(path.read_text(encoding="utf8"))
    return [t for t in texts if t.strip()]


def public_set(repo: str, limit: int = 3000) -> tuple[list[str], np.ndarray]:
    files = [f for f in HfApi().list_repo_files(repo, repo_type="dataset")
             if f.endswith(".parquet") and "test" in f]
    paths = [hf_hub_download(repo, f, repo_type="dataset", cache_dir=CACHE) for f in files]
    rows = [r for path in paths for r in pq.read_table(path).to_pylist()]
    rows = [rows[i] for i in np.random.default_rng(0).permutation(len(rows))[:limit]]
    return [r["text_"] for r in rows], np.array([r["label"] == "CG" for r in rows])


def lengths(texts: list[str]) -> np.ndarray:
    return np.array([len(t.split()) for t in texts])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("--ai-label", default="ai")
    args = parser.parse_args()

    model = Classifier(args.model)
    column = model.labels.index(args.ai_label)

    def score(texts):
        return model.predict(texts)[:, column]

    calibrate, check = steam_before_chatgpt(CALIBRATE), steam_before_chatgpt(CHECK)
    s_cal, s_chk, l_cal, l_chk = score(calibrate), score(check), lengths(calibrate), lengths(check)
    print(f"Human Steam reviews: {len(calibrate)} to calibrate, {len(check)} to check")

    scored = {name: (*public_set(repo),) for name, repo in SETS.items()}
    scored = {name: (score(t), y, lengths(t)) for name, (t, y) in scored.items()}

    print(f"\n{'words':>9} {'threshold':>9} {'false+ Steam':>13} {'(n)':>6}", end="")
    for name in SETS:
        print(f" | {name}: {'caught':>6} {'false+':>6} {'AUROC':>6} {'(n AI)':>6}", end="")
    print()
    for low, high in BUCKETS:
        cal = s_cal[(l_cal >= low) & (l_cal < high)]
        chk = s_chk[(l_chk >= low) & (l_chk < high)]
        threshold = float(np.quantile(cal, 0.99))
        print(f"{low:>4}-{high if high < 9999 else '+':<4} {threshold:>9.4f} "
              f"{(chk > threshold).mean():>13.1%} {len(chk):>6}", end="")
        for s, y, length in scored.values():
            m = (length >= low) & (length < high)
            ai, human = s[m & y], s[m & ~y]
            auc = roc_auc_score(y[m], s[m]) if len(ai) and len(human) else float("nan")
            print(f" | {'':{0}}{(ai > threshold).mean():>15.1%} {(human > threshold).mean():>6.1%} "
                  f"{auc:>6.3f} {len(ai):>6}", end="")
        print()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    main()
