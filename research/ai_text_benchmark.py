"""How far can an AI-text detector be trusted on reviews?

Human reviews: English Steam reviews written, and last edited, before ChatGPT was released (30 Nov 2022).
They matter most: they are the kind of text we score in production, and flagging one is a false accusation.
They come from 16 games in two halves, so a threshold is chosen on the calibration games and checked once
on the others. Each game gives up to 1,200 reviews from each of four periods between 2018 and 2022.
Generated reviews: two public sets (CC-BY-4.0) whose machine half was written by DeepSeek-v4-pro and GLM-5.2,
each grounded on a real Amazon review from their human half (Salminen et al.); and a small set of Steam-style
reviews written for this test by Claude (research/data/ai_steam_reviews.jsonl).

    python research/ai_text_benchmark.py fetch        download the human Steam reviews (cached)
    python research/ai_text_benchmark.py score KEY    score every set with one detector (cached, one per process)
    python research/ai_text_benchmark.py choose       calibration games and half of the generated texts only
    python research/ai_text_benchmark.py check        the held-out games and the other half: read once, after choosing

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
SET_REVISIONS = {
    "deepseek": "bf57dfbbfa532f44ab26509e644329af00ff904a",
    "glm": "864f241038d4ad548d78ab63365b5cdced906a48",
}
# Split by game, so thresholds are chosen on one half and checked on the other.
CALIBRATE = [620, 440, 105600, 413150, 292030, 271590, 252490, 381210]
CHECK = [570, 730, 1091500, 1174180, 367520, 1145360, 227300, 322330]
CHATGPT = 1669766400  # 2022-11-30 00:00 UTC
PERIODS = [
    (1514764800, 1546300800),
    (1577836800, 1609459200),
    (1622505600, 1640995200),
    (1651363200, 1667260800),
]
PAGES = 12
BUCKETS = [(50, 100), (100, 200), (200, 400), (400, 10**9)]
MIN_WORDS = 50
PRODUCTION_THRESHOLD = 0.99
TARGET = 0.005  # false alarms allowed on the calibration games

# key: (hub id, pinned revision, licence on the card, head)
DETECTORS = {
    "fakespot": (
        "fakespot-ai/roberta-base-ai-text-detection-v1",
        "f9cdb14d1f8b105f597d80fa7b56f20c6ea0e9db",
        "Apache-2.0",
        "softmax:ai",
    ),
    "tropa-mini": (
        "wasitaigeneratedcom/tropa-mini-ai-text-detector",
        "10fecd0856ed65ddfe92b88416b0a1e1350d8fb8",
        "Apache-2.0 (from MIT desklib)",
        "meanpool:4",
    ),
    "desklib": (
        "desklib/ai-text-detector-v1.01",
        "5fdea974cd4287c61674951ec78803aa274e2fb7",
        "MIT",
        "meanpool:1",
    ),
    "tmr": ("Oxidane/tmr-ai-text-detector", "0ceddea903015ef99cbaa040a4d8a216aed9c683", "MIT", "softmax:ai"),
    "vanguard": (
        "ShantanuT01/vanguard-ai-text-detector",
        "823061be63b90f2b42f64ac1e1f82772e872533b",
        "MIT",
        "sigmoid",
    ),
    "tabularis-ai": (
        "tabularisai/ai-text-detection",
        "4bf4a146a66df346e5b54e4b5ebda3fee1a19a86",
        "MIT",
        "softmax:1",
    ),
}
WINDOW, MAX_WINDOWS = 256, 8  # as saturn.analysis.classifier


# ---------------------------------------------------------------- data


def steam_before_chatgpt(apps: list[int]) -> list[dict]:
    from saturn.scraping.fetcher import Fetcher
    from saturn.sources.steam import REVIEWS, parse

    rows = []
    with Fetcher(min_interval=1.2) as fetcher:
        for app in apps:
            path = HERE / f"steam-{PAGES}p" / f"{app}.json"
            if not path.exists():
                found = {}
                for start, end in PERIODS:
                    cursor = "*"
                    for _ in range(PAGES):
                        request = {
                            "appid": app,
                            "filter": 1,
                            "languages": ["english"],
                            "num_per_page": 100,
                            "purchase_type": 1,
                            "filter_offtopic_activity": False,
                            "date_range_start": start,
                            "date_range_end": end - 1,
                            "cursor": cursor,
                        }
                        body = fetcher.get(REVIEWS, {"input_json": json.dumps(request)}).json()
                        raw = {str(r["recommendationid"]): r for r in body["response"].get("reviews", [])}
                        for review in parse(body, "").reviews:
                            item = raw[review.external_id]
                            # An edit made later could contain generated text.
                            if (
                                item["timestamp_updated"] < CHATGPT
                                and start <= item["timestamp_created"] < end
                            ):
                                found[review.external_id] = {
                                    "id": review.external_id,
                                    "app": app,
                                    "created": item["timestamp_created"],
                                    "text": review.body,
                                }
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

    path = hf_hub_download(
        SETS[name],
        "data/test-00000-of-00001.parquet",
        repo_type="dataset",
        revision=SET_REVISIONS[name],
        cache_dir=CACHE,
    )
    rows = pq.read_table(path).to_pylist()
    rows = [rows[i] for i in np.random.default_rng(0).permutation(len(rows))[:limit]]
    return [{"id": f"{name}-{i}", "text": r["text_"], "ai": r["label"] == "CG"} for i, r in enumerate(rows)]


def mine() -> list[dict]:
    return [
        json.loads(line) | {"ai": True}
        for line in MINE.read_text(encoding="utf8").splitlines()
        if line.strip()
    ]


def all_sets() -> dict[str, list[dict]]:
    """Every set, cut to the texts production would score."""
    sets = {"calibrate": steam_before_chatgpt(CALIBRATE), "check": steam_before_chatgpt(CHECK)}
    sets |= {name: public_set(name) for name in SETS}
    sets["claude"] = mine()
    return {name: [r for r in rows if scored_in_production(r["text"])] for name, rows in sets.items()}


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
            raise RuntimeError(
                f"{key}: weights do not fit: missing {missing[:5]}, unexpected {unexpected[:5]}"
            )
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
        print(
            f"{name}: {len(texts)} texts in {timing[name][1]:.0f} s" + (f", {bad} NaN" if bad else ""),
            flush=True,
        )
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
    meta = {
        "model": DETECTORS[key][0],
        "revision": DETECTORS[key][1],
        "weights_mib": round(weights),
        "peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20),
        "speed_texts_per_s": round(n / seconds, 1),
        "dtype": str(next(model.parameters()).dtype),
        "gpu_before_load": before,
        "measured": time.strftime("%Y-%m-%d %H:%M"),
    }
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


def threshold_for(scores: np.ndarray, target: float) -> float | None:
    """The lowest threshold, to 6 decimals, that flags (score >= threshold) at most `target` of these texts.

    None when even a threshold of 1 flags more.
    """
    ordered = np.sort(scores)[::-1]
    worst_allowed_to_pass = ordered[int(np.floor(target * len(ordered)))]
    threshold = (np.floor(worst_allowed_to_pass * 1e6) + 1) / 1e6
    return float(threshold) if threshold <= 1 else None


def report(stage: str) -> None:
    """`choose` shows nothing of the held-out games. Generated sets are halved: even rows choose, odd rows check."""
    sets = all_sets()
    human = "calibrate" if stage == "choose" else "check"
    half = 0 if stage == "choose" else 1
    keys = [k for k in DETECTORS if (SCORES / f"{k}.npz").exists()]
    variants = keys + (["fakespot-clean"] if "fakespot" in keys else [])
    words = {name: np.array([len(r["text"].split()) for r in rows]) for name, rows in sets.items()}
    used = {name: np.arange(len(rows)) % 2 == half for name, rows in sets.items()}
    used[human][:] = True
    used["claude"][:] = True  # too few to halve; never used to choose
    ai = {name: np.array([r["ai"] for r in sets[name]]) for name in (*SETS, "claude")}
    columns = [*SETS] + (["claude"] if stage == "check" else [])
    print(f"{stage}: {len(sets[human])} human Steam reviews that production would score, from 8 games")
    summary = {}
    for key in variants:
        base, suffix = key.removesuffix("-clean"), "-clean" if key.endswith("-clean") else ""
        saved = np.load(SCORES / f"{base}.npz")
        for name in sets:
            if list(saved[f"{name}_ids"]) != [r["id"] for r in sets[name]]:
                sys.exit(f"{key}: {name} changed, score it again.")
        s = {name: saved[f"{name}{suffix}"] for name in sets}
        meta = json.loads((SCORES / f"{base}.json").read_text("utf8"))
        chosen = threshold_for(s["calibrate"], TARGET)
        print(f"\n=== {key}: {meta['speed_texts_per_s']} texts/s, peak {meta['peak_allocated_mib']} MiB")
        entry = {"meta": meta, "chosen": chosen, "rates": {}}
        for label, threshold in (
            ("production 0.99", PRODUCTION_THRESHOLD),
            (f"{TARGET:.1%} on calibration", chosen),
        ):
            if threshold is None:
                print(f"-- {label}: cannot be reached")
                continue
            print(f"-- {label}: threshold {threshold:.6f}")
            print(
                f"   {'words':9} {'human Steam flagged':>24} {'95% up to':>9}"
                + "".join(f" | {name + ' caught':>15} {'own human':>9}" for name in columns)
            )
            for low, high in [*BUCKETS, (MIN_WORDS, 10**9)]:
                inside = {n: used[n] & (words[n] >= low) & (words[n] < high) for n in sets}
                h = s[human][inside[human]]
                hits = int((h >= threshold).sum())
                tag = (
                    "all 50+"
                    if (low, high) == (MIN_WORDS, 10**9)
                    else f"{low}-{high - 1}"
                    if high < 10**9
                    else f"{low}+"
                )
                row = {"n": len(h), "hits": hits, "upper95": upper95(hits, len(h))}
                line = (
                    f"   {tag:9} {hits:6} of {len(h):5} ({hits / max(len(h), 1):6.2%}) {row['upper95']:9.2%}"
                )
                for name in columns:
                    caught, own = (
                        s[name][inside[name] & kind] >= threshold for kind in (ai[name], ~ai[name])
                    )
                    row[name] = [int(caught.sum()), len(caught), int(own.sum()), len(own)]
                    line += (
                        f" | {caught.mean() if len(caught) else np.nan:8.1%} /{len(caught):4}  "
                        f"{own.mean() if len(own) else np.nan:9.1%}"
                    )
                print(line)
                entry["rates"][f"{label}|{tag}"] = row
        entry["auroc"] = {
            name: auc_of(
                np.r_[np.zeros(len(s[human])), np.ones(int((used[name] & ai[name]).sum()))],
                np.r_[s[human], s[name][used[name] & ai[name]]],
            )
            for name in columns
        }
        print(
            "   AUROC, generated against human Steam: "
            + ", ".join(f"{k} {v:.3f}" for k, v in entry["auroc"].items())
        )
        summary[key] = entry
    (HERE / f"report-{stage}.json").write_text(json.dumps(summary, indent=1), encoding="utf8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    args = sys.argv[1:]
    if args == ["fetch"]:
        for name, rows in all_sets().items():
            print(name, len(rows))
    elif len(args) == 2 and args[0] == "score" and args[1] in DETECTORS:
        score(args[1])
    elif args in (["choose"], ["check"]):
        report(args[0])
    else:
        sys.exit(__doc__)
