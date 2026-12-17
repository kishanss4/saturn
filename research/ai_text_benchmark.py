"""How far can an AI-text detector be trusted on reviews?

Human reviews: English Steam reviews written, and last edited, before ChatGPT was released (30 Nov 2022).
They matter most: they are the kind of text we score in production, and flagging one is a false accusation.
They come from 16 games in two halves, so a threshold is chosen on the calibration games and checked once
on the others. Each game gives up to 500 reviews from each of four periods between 2018 and 2022.
Generated reviews: two public sets (CC-BY-4.0) whose machine half was written by DeepSeek-v4-pro and GLM-5.2,
each grounded on a real Amazon review from their human half (Salminen et al.); and a small set of Steam-style
reviews written for this test by Claude (research/data/ai_steam_reviews.jsonl).

    python research/ai_text_benchmark.py fetch        download the human Steam reviews (cached)
    python research/ai_text_benchmark.py score KEY    score every set with one detector (cached, one per process)
    python research/ai_text_benchmark.py report       false alarms and catches of every scored detector

Texts are scored as production does (`trust/ai_text.py` through the `Classifier` windowing: half precision,
256-token windows averaged by length), and production's rules decide which texts would be scored at all:
at least 50 words, and English by its character and common-word test.
"""

import json
import os
import re
import sys
import time
from html import unescape

import numpy as np

from saturn.config import ROOT

CACHE = ROOT / "var" / "research"
HERE = CACHE / "ai_text"
SCORES = HERE / "scores"
MINE = ROOT / "research" / "data" / "ai_steam_reviews.jsonl"
SETS = {"deepseek": "Flowerly/modern-fake-reviews", "glm": "Flowerly/modern-fake-reviews-glm"}
SET_REVISIONS = {"deepseek": "bf57dfbbfa532f44ab26509e644329af00ff904a",
                 "glm": "864f241038d4ad548d78ab63365b5cdced906a48"}
# Split by game, so thresholds are chosen on one half and checked on the other.
CALIBRATE = [620, 440, 105600, 413150, 292030, 271590, 252490, 381210]
CHECK = [570, 730, 1091500, 1174180, 367520, 1145360, 227300, 322330]
CHATGPT = 1669766400  # 2022-11-30 00:00 UTC
PERIODS = [(1514764800, 1546300800), (1577836800, 1609459200), (1622505600, 1640995200), (1651363200, 1667260800)]
PAGES = 5
BUCKETS = [(20, 50), (50, 100), (100, 200), (200, 400), (400, 10**9)]
MIN_WORDS = 50
PRODUCTION_THRESHOLD = 0.99
TARGETS = [0.01, 0.005]  # false-alarm rates on the calibration games

# key: (hub id, pinned revision, licence on the card, head)
DETECTORS = {
    "fakespot": ("fakespot-ai/roberta-base-ai-text-detection-v1", "f9cdb14d1f8b105f597d80fa7b56f20c6ea0e9db",
                 "Apache-2.0", "softmax:ai"),
    "tropa-mini": ("wasitaigeneratedcom/tropa-mini-ai-text-detector", "10fecd0856ed65ddfe92b88416b0a1e1350d8fb8",
                   "Apache-2.0 (from MIT desklib)", "meanpool:4"),
    "desklib": ("desklib/ai-text-detector-v1.01", "5fdea974cd4287c61674951ec78803aa274e2fb7", "MIT", "meanpool:1"),
    "tmr": ("Oxidane/tmr-ai-text-detector", "0ceddea903015ef99cbaa040a4d8a216aed9c683", "MIT", "softmax:ai"),
    "vanguard": ("ShantanuT01/vanguard-ai-text-detector", "823061be63b90f2b42f64ac1e1f82772e872533b", "MIT",
                 "sigmoid"),
    "tabularis-ai": ("tabularisai/ai-text-detection", "4bf4a146a66df346e5b54e4b5ebda3fee1a19a86", "MIT",
                     "softmax:1"),
}
WINDOW, MAX_WINDOWS = 256, 8  # as saturn.analysis.classifier


# ---------------------------------------------------------------- data


def steam_before_chatgpt(apps: list[int]) -> list[dict]:
    from saturn.scraping.fetcher import Fetcher
    from saturn.sources.steam import REVIEWS, parse

    rows = []
    with Fetcher(min_interval=1.2) as fetcher:
        for app in apps:
            path = HERE / "steam" / f"{app}.json"
            if not path.exists():
                found = {}
                for start, end in PERIODS:
                    cursor = "*"
                    for _ in range(PAGES):
                        request = {
                            "appid": app, "filter": 1, "languages": ["english"], "num_per_page": 100,
                            "purchase_type": 1, "filter_offtopic_activity": False,
                            "date_range_start": start, "date_range_end": end - 1, "cursor": cursor,
                        }
                        body = fetcher.get(REVIEWS, {"input_json": json.dumps(request)}).json()
                        raw = {str(r["recommendationid"]): r for r in body["response"].get("reviews", [])}
                        for review in parse(body, "").reviews:
                            item = raw[review.external_id]
                            # An edit made later could contain generated text.
                            if item["timestamp_updated"] < CHATGPT and start <= item["timestamp_created"] < end:
                                found[review.external_id] = {"id": review.external_id, "app": app,
                                                             "created": item["timestamp_created"],
                                                             "text": review.body}
                        cursor = body["response"].get("cursor")
                        if not cursor or not raw:
                            break
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(list(found.values()), ensure_ascii=False), encoding="utf8")
                print(f"app {app}: {len(found)} reviews", flush=True)
            rows += json.loads(path.read_text(encoding="utf8"))
    return [r for r in rows if r["text"].strip()]


def public_set(name: str, limit: int = 3000) -> list[dict]:
    """The test split only, as the dataset's authors froze it."""
    import pyarrow.parquet as pq
    from huggingface_hub import hf_hub_download

    path = hf_hub_download(SETS[name], "data/test-00000-of-00001.parquet", repo_type="dataset",
                           revision=SET_REVISIONS[name], cache_dir=CACHE)
    rows = pq.read_table(path).to_pylist()
    rows = [rows[i] for i in np.random.default_rng(0).permutation(len(rows))[:limit]]
    return [{"id": f"{name}-{i}", "text": r["text_"], "ai": r["label"] == "CG"} for i, r in enumerate(rows)]


def mine() -> list[dict]:
    return [json.loads(line) | {"ai": True} for line in MINE.read_text(encoding="utf8").splitlines() if line.strip()]


def all_sets() -> dict[str, list[dict]]:
    """Human Steam reviews with at least 20 words (production never scores fewer than 50), and the generated sets."""
    sets = {
        "calibrate": [r for r in steam_before_chatgpt(CALIBRATE) if len(r["text"].split()) >= 20],
        "check": [r for r in steam_before_chatgpt(CHECK) if len(r["text"].split()) >= 20],
    }
    sets |= {name: public_set(name) for name in SETS}
    if MINE.exists():
        sets["claude"] = mine()
    return sets


def scored_in_production(text: str) -> bool:
    from saturn.trust import ai_text
    from saturn.trust.signals import Item

    return ai_text.why_skipped(Item(id=0, text=text, language="english")) is None


# fakespot's own clean_text (utils.py in its repository), which its card recommends and production skips.
def fakespot_clean(t: str) -> str:
    t = re.sub(r"```.*?```", "", t, flags=re.DOTALL)
    t = re.sub(r"`[^`]*`", "", t)
    t = re.sub(r"!\[.*?\]\(.*?\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\(.*?\)", r"\1", t)
    t = re.sub(r"(\*\*|__)(.*?)\1", r"\2", t)
    t = re.sub(r"(\*|_)(.*?)\1", r"\2", t)
    t = re.sub(r"#+ ", "", t)
    t = re.sub(r"^>.*$", "", t, flags=re.MULTILINE)
    t = re.sub(r"^(\s*[-*+]|\d+\.)\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"^\s*[-*_]{3,}\s*$", "", t, flags=re.MULTILINE)
    t = re.sub(r"\|.*?\|", "", t)
    t = re.sub(r"<.*?>", "", t)
    t = unescape(t)
    for old in ("\n", "\t", "^M", "\r"):
        t = t.replace(old, " ")
    t = t.replace(" ,", ",")
    return re.sub(" +", " ", t)


# ---------------------------------------------------------------- detectors


def load_detector(key: str):
    """A function from a batch to P(generated), and the tokenizer."""
    import torch
    from torch import nn
    from transformers import AutoConfig, AutoModel, AutoModelForSequenceClassification, AutoTokenizer

    hub_id, revision, _, head = DETECTORS[key]
    cache = ROOT / "var" / ("models" if key == "fakespot" else "research/models")
    options = {"cache_dir": cache, "revision": revision}
    tokenizer = AutoTokenizer.from_pretrained(hub_id, **options)
    if head.startswith("meanpool"):
        # The desklib design: a DeBERTa encoder, mean pooling, one linear layer.
        config = AutoConfig.from_pretrained(hub_id, **options)
        outputs = int(head.split(":")[1])

        class MeanPool(nn.Module):
            def __init__(self):
                super().__init__()
                self.model = AutoModel.from_config(config)
                self.classifier = nn.Linear(config.hidden_size, outputs)

        from huggingface_hub import hf_hub_download
        from safetensors.torch import load_file

        model = MeanPool()
        state = load_file(hf_hub_download(hub_id, "model.safetensors", **options))
        missing, unexpected = model.load_state_dict(state, strict=False)
        missing = [m for m in missing if "position_ids" not in m]
        if missing or unexpected:
            raise RuntimeError(f"{key}: weights do not fit: missing {missing[:5]}, unexpected {unexpected[:5]}")
        model = model.to("cuda", torch.float16).eval()

        def forward(batch):
            hidden = model.model(**batch).last_hidden_state.float()
            mask = batch["attention_mask"].unsqueeze(-1).float()
            logits = model.classifier.float()((hidden * mask).sum(1) / mask.sum(1).clamp(min=1e-9))
            if outputs == 1:
                return torch.sigmoid(logits[:, 0])
            return 1 - logits.softmax(-1)[:, 0]  # tropa: 1 - P(human)
    else:
        model = AutoModelForSequenceClassification.from_pretrained(hub_id, dtype=torch.float16, **options)
        model = model.to("cuda").eval()
        labels = [model.config.id2label[i].lower() for i in range(model.config.num_labels)]

        def forward(batch):
            logits = model(**batch).logits.float()
            if head == "sigmoid":
                return torch.sigmoid(logits[:, 0])
            column = labels.index("ai") if head == "softmax:ai" else int(head.split(":")[1])
            return logits.softmax(-1)[:, column]

    return tokenizer, forward, model


def windowed(tokenizer, forward, texts: list[str], batch_size: int = 16) -> np.ndarray:
    """The production windowing: P(generated) of each 256-token window, averaged by window length."""
    import torch

    if not texts:
        return np.zeros(0)
    encoded = tokenizer(texts, truncation=True, max_length=WINDOW, return_overflowing_tokens=True)
    owners, windows, counts = [], [], [0] * len(texts)
    for index, owner in enumerate(encoded["overflow_to_sample_mapping"]):
        if counts[owner] < MAX_WINDOWS:
            counts[owner] += 1
            owners.append(owner)
            windows.append(encoded["input_ids"][index])
    totals, weights = np.zeros(len(texts)), np.zeros(len(texts))
    order = sorted(range(len(windows)), key=lambda i: len(windows[i]))
    for start in range(0, len(order), batch_size):
        chosen = order[start : start + batch_size]
        batch = tokenizer.pad({"input_ids": [windows[i] for i in chosen]}, return_tensors="pt").to("cuda")
        with torch.inference_mode():
            p = forward({"input_ids": batch["input_ids"], "attention_mask": batch["attention_mask"]})
        for i, value in zip(chosen, p.cpu().numpy(), strict=True):
            totals[owners[i]] += value * len(windows[i])
            weights[owners[i]] += len(windows[i])
    return totals / weights


def gpu_load() -> str:
    """What else is using the shared GPU, so speed figures can be read in context."""
    import subprocess

    query = ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader"]
    try:
        return subprocess.run(query, capture_output=True, text=True, timeout=20).stdout.strip()
    except OSError:
        return "unknown"


def score(key: str) -> None:
    import torch

    os.environ["HF_HUB_OFFLINE"] = "1"
    sets = all_sets()
    before = gpu_load()
    torch.cuda.reset_peak_memory_stats()
    tokenizer, forward, model = load_detector(key)
    weights = torch.cuda.memory_allocated() / 2**20
    result, timing = {}, {}
    for name, rows in sets.items():
        texts = [r["text"] for r in rows]
        torch.cuda.synchronize()
        started = time.perf_counter()
        result[name] = windowed(tokenizer, forward, texts)
        torch.cuda.synchronize()
        timing[name] = (len(texts), time.perf_counter() - started)
        if key == "fakespot":
            result[f"{name}-clean"] = windowed(tokenizer, forward, [fakespot_clean(t) for t in texts])
        result[f"{name}_ids"] = np.array([r["id"] for r in rows])
        bad = np.isnan(result[name]).sum()
        print(f"{name}: {len(texts)} texts in {timing[name][1]:.0f} s" + (f", {bad} NaN" if bad else ""), flush=True)
    if key == "fakespot":
        # The research windowing must match production's exactly.
        from saturn.trust import ai_text
        from saturn.trust.signals import Item

        sample = sets["check"][:200]
        os.environ.pop("HF_HUB_OFFLINE")
        theirs = ai_text.score([Item(id=0, text=r["text"], language="english") for r in sample])
        pairs = [(a, b) for a, b in zip(theirs, result["check"][:200], strict=True) if a is not None]
        gap = max(abs(a - b) for a, b in pairs)
        print(f"production ai_text.score vs this script on {len(pairs)} texts: largest difference {gap:.2e}")
    n = sum(t[0] for t in timing.values())
    seconds = sum(t[1] for t in timing.values())
    meta = {"model": DETECTORS[key][0], "revision": DETECTORS[key][1], "weights_mib": round(weights),
            "peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20),
            "speed_texts_per_s": round(n / seconds, 1), "dtype": str(next(model.parameters()).dtype),
            "gpu_before_load": before, "measured": time.strftime("%Y-%m-%d %H:%M")}
    SCORES.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(SCORES / f"{key}.npz", **result)
    (SCORES / f"{key}.json").write_text(json.dumps(meta, indent=1), encoding="utf8")
    print(json.dumps(meta))


# ---------------------------------------------------------------- report


def auc_of(y: np.ndarray, s: np.ndarray) -> float:
    from scipy.stats import rankdata

    positives = y.astype(bool)
    n_pos, n_neg = positives.sum(), (~positives).sum()
    if not n_pos or not n_neg:
        return float("nan")
    ranks = rankdata(s)
    return float((ranks[positives].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def upper95(k: int, n: int) -> float:
    """Exact one-sided 95% upper bound on a rate seen k times in n."""
    from scipy.stats import beta

    return 1.0 if k >= n else float(beta.ppf(0.95, k + 1, n - k))


def threshold_for(scores: np.ndarray, target: float) -> float:
    """The lowest threshold whose false-alarm rate on these human texts is at most `target`."""
    ordered = np.sort(scores)[::-1]
    allowed = int(np.floor(target * len(ordered)))
    return float(ordered[allowed]) if allowed < len(ordered) else 0.0


def report() -> None:
    sets = all_sets()
    words = {name: np.array([len(r["text"].split()) for r in rows]) for name, rows in sets.items()}
    prod = {name: np.array([scored_in_production(r["text"]) for r in sets[name]]) for name in ("calibrate", "check")}
    for name in ("calibrate", "check"):
        print(f"Human Steam reviews, {name}: {len(sets[name])} with 20+ words, {prod[name].sum()} that production "
              f"would score (50+ words, passes the English test)")
    keys = [k for k in DETECTORS if (SCORES / f"{k}.npz").exists()]
    variants = keys + (["fakespot-clean"] if "fakespot" in keys else [])
    summary = {}
    for key in variants:
        saved = np.load(SCORES / f"{key.removesuffix('-clean')}.npz")
        suffix = "-clean" if key.endswith("-clean") else ""
        s = {name: saved[f"{name}{suffix}"] for name in sets}
        for name in sets:
            assert list(saved[f"{name}_ids"]) == [r["id"] for r in sets[name]], f"{key}: {name} changed, score again"
        meta = json.loads((SCORES / f"{key.removesuffix('-clean')}.json").read_text("utf8"))
        cal, chk = s["calibrate"][prod["calibrate"]], s["check"][prod["check"]]
        chosen = {t: threshold_for(cal, t) for t in TARGETS}
        print(f"\n=== {key}: {meta['model']} @ {meta['revision'][:8]}, {meta['speed_texts_per_s']} texts/s, "
              f"peak {meta['peak_allocated_mib']} MiB")
        print("Thresholds chosen on the calibration games: "
              + ", ".join(f"{t:.1%} false alarms -> {v:.4f}" for t, v in chosen.items()))
        print(f"{'':8} {'threshold':>10} | {'Steam human false alarms':^39} | {'caught / false alarms (Amazon human)':^52}")
        print(f"{'words':8} {'':>10} | {'calibrate':>12} {'check':>12} {'check 95% up':>12} | "
              + " ".join(f"{name:>16}" for name in sets if name not in ("calibrate", "check")))
        result = {}
        for label, threshold in [("0.99 now", PRODUCTION_THRESHOLD)] + [(f"{t:.1%} cal", v) for t, v in chosen.items()]:
            print(f"-- threshold {label}: {threshold:.4f}")
            for low, high in BUCKETS + [(MIN_WORDS, 10**9)]:
                def part(name):
                    m = (words[name] >= low) & (words[name] < high)
                    if name in prod and low >= MIN_WORDS:
                        m &= prod[name]
                    return m
                c, k = s["calibrate"][part("calibrate")], s["check"][part("check")]
                hits = int((k > threshold).sum())
                tag = f"{low}-{high - 1}" if high < 10**9 else f"{low}+"
                if (low, high) == (MIN_WORDS, 10**9):
                    tag = "ALL 50+"
                line = (f"{tag:8} {threshold:10.4f} | {(c > threshold).mean():7.2%} {len(c):>4} "
                        f"{hits / max(len(k), 1):7.2%} {len(k):>4} {upper95(hits, len(k)):12.2%} |")
                for name in sets:
                    if name in ("calibrate", "check"):
                        continue
                    m = part(name)
                    ai = np.array([r["ai"] for r in sets[name]])
                    caught = (s[name][m & ai] > threshold).mean() if (m & ai).any() else float("nan")
                    false = (s[name][m & ~ai] > threshold).mean() if (m & ~ai).any() else float("nan")
                    line += f" {caught:7.1%}/{false:5.1%} {int((m & ai).sum()):>3}"
                print(line)
                result[f"{label}|{tag}"] = {"calibrate": float((c > threshold).mean()) if len(c) else None,
                                            "check": hits / max(len(k), 1), "check_n": len(k), "check_hits": hits}
        aucs = {}
        for name in sets:
            if name in ("calibrate", "check"):
                continue
            ai = np.array([r["ai"] for r in sets[name]])
            m = words[name] >= MIN_WORDS
            if (~ai).any():
                aucs[f"{name} (own human half)"] = auc_of(ai[m], s[name][m])
            human = s["check"][prod["check"]]
            aucs[f"{name} AI vs Steam human"] = auc_of(np.r_[np.zeros(len(human)), np.ones((m & ai).sum())],
                                                       np.r_[human, s[name][m & ai]])
        print("AUROC, 50+ words: " + ", ".join(f"{k} {v:.3f}" for k, v in aucs.items()))
        summary[key] = {"meta": meta, "thresholds": chosen, "rates": result, "auroc": aucs}
    (HERE / "report.json").write_text(json.dumps(summary, indent=1), encoding="utf8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    args = sys.argv[1:]
    if args == ["fetch"]:
        for name, rows in all_sets().items():
            print(name, len(rows))
    elif len(args) == 2 and args[0] == "score" and args[1] in DETECTORS:
        score(args[1])
    elif args == ["report"]:
        report()
    else:
        sys.exit(__doc__)
