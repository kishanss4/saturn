"""Which sentiment model reads Steam reviews best, in each language?

    python research/sentiment_benchmark.py score KEY      score dev and test with one model (cached)
    python research/sentiment_benchmark.py embed-lr       the trained option: logistic regression on MiniLM vectors
    python research/sentiment_benchmark.py speed          all scored models back to back on the same reviews
    python research/sentiment_benchmark.py report dev     per-language numbers on the development set
    python research/sentiment_benchmark.py report test    the fixed test set: read once, after choosing on dev
    python research/sentiment_benchmark.py examples       thumbs-up reviews the current model reads as strongly negative

Build the sets first with research/sentiment_data.py. The label is the thumbs. Each model's score is
P(positive) - P(negative), as `analysis/sentiment.py` stores it, with 1-2 stars or "very negative" counted
as negative and 4-5 stars as positive. Models run through the production `Classifier` (half precision,
256-token windows), one model per process so the shared GPU is freed after each.

Anything fitted (a decision threshold, a calibration map, the logistic regression) is fitted on dev.
"""

import json
import os
import sys
import time
from collections import defaultdict

import numpy as np
from saturn.config import ROOT
from scipy.stats import rankdata

HERE = ROOT / "var" / "research" / "sentiment"
SCORES = HERE / "scores"
RESEARCH_MODELS = ROOT / "var" / "research" / "models"

# key: (hub id, pinned revision, licence on the card, where the weights are cached)
MODELS = {
    "lxyuan": (
        "lxyuan/distilbert-base-multilingual-cased-sentiments-student",
        "cf991100d706c13c0a080c097134c05b7f436c45",
        "Apache-2.0",
        "production",
    ),
    "horizon-base": (
        "Horizon-Labs/multilingual-sentiment-base",
        "e3207e87769ce95bf91083dd1005bf41b34589b8",
        "Apache-2.0",
        "research",
    ),
    "horizon-small": (
        "Horizon-Labs/multilingual-sentiment-small",
        "3144be6097c0028641c7a270dd3963fd0fd92794",
        "Apache-2.0",
        "research",
    ),
    "clap-xlmr": (
        "clapAI/roberta-base-multilingual-sentiment",
        "5986405bd6f2fbaf98b2a5568fdbc02d74546694",
        "Apache-2.0",
        "research",
    ),
    "clap-xlmr-large": (
        "clapAI/roberta-large-multilingual-sentiment",
        "ef7c7b629c20562875a3bfe807880b41ba94602c",
        "Apache-2.0",
        "research",
    ),
    "clap-modernbert": (
        "clapAI/modernBERT-base-multilingual-sentiment",
        "baa7f26fee4eca5aec35538caa5fdda7b86d83c6",
        "Apache-2.0",
        "research",
    ),
    "clap-mmbert": (
        "clapAI/mmBERT-small-multilingual-sentiment",
        "8a91a1c31d8e2756cb8f6f8bb7ef6ff4386c42ed",
        "MIT",
        "research",
    ),
    "nlptown": (
        "nlptown/bert-base-multilingual-uncased-sentiment",
        "8f6f4e3a8f70be4b65d3a4a8762b6d781cda240d",
        "MIT",
        "research",
    ),
    "tabularis": (
        "tabularisai/multilingual-sentiment-analysis",
        "eea032081f8d247b4303ef3565e7cec1b6f201c9",
        "CC-BY-NC-4.0 (not usable)",
        "research",
    ),
    "cardiff": (
        "cardiffnlp/twitter-xlm-roberta-base-sentiment-multilingual",
        "82107f4ccba672c9ab1eee538e727e462cad21de",
        "none given (not usable)",
        "research",
    ),
    "embed-lr": (
        "logistic regression on paraphrase-multilingual-MiniLM-L12-v2 vectors, fitted on dev",
        "e8f8c211226b894fcb81acc59f3b34ba3efd5f42",
        "Apache-2.0",
        "production",
    ),
}
CURRENT = "lxyuan"
SPEED_SAMPLE = 2000
DEV_PER_GROUP = 800
GROUP_ORDER = [
    "English",
    "Russian",
    "Chinese",
    "Chinese (Trad.)",
    "Spanish",
    "Portuguese",
    "German",
    "French",
    "Korean",
    "Turkish",
    "Polish",
    "Japanese",
    "Ukrainian",
    "Italian",
]
NEGATIVE = {"negative", "very negative", "1 star", "2 stars"}
NEUTRAL = {"neutral", "3 stars"}
POSITIVE = {"positive", "very positive", "4 stars", "5 stars"}


def gpu_load() -> str:
    """What else is using the shared GPU, so speed figures can be read in context."""
    import subprocess

    query = ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader"]
    try:
        return subprocess.run(query, capture_output=True, text=True, timeout=20).stdout.strip()
    except OSError:
        return "unknown"


def load(split: str) -> list[dict]:
    """dev is cut to at most DEV_PER_GROUP reviews per language group, drawn with a fixed seed, so each model
    takes minutes on the shared GPU; "dev-full" is the whole set (the logistic regression trains on it)."""
    path = HERE / f"{split.removesuffix('-full')}.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    if split != "dev":
        return rows
    keep = set()
    by_group = defaultdict(list)
    for i, r in enumerate(rows):
        by_group[r["group"]].append(i)
    for group, members in sorted(by_group.items()):
        rng = np.random.default_rng(int.from_bytes(group.encode()[:8], "little"))
        keep.update(rng.permutation(members)[:DEV_PER_GROUP].tolist())
    return [r for i, r in enumerate(rows) if i in keep]


def collapse(labels: list[str], probs: np.ndarray) -> np.ndarray:
    """Columns negative, neutral, positive."""
    out = np.zeros((len(probs), 3))
    for i, label in enumerate(labels):
        column = 0 if label in NEGATIVE else 1 if label in NEUTRAL else 2 if label in POSITIVE else None
        if column is None:
            raise ValueError(f"Unknown label {label!r}")
        out[:, column] += probs[:, i]
    return out


def score(key: str) -> None:
    import torch

    hub_id, revision, _, cache = MODELS[key]
    if cache == "research":
        os.environ["MODEL_DIR"] = str(RESEARCH_MODELS)
    os.environ["HF_HUB_OFFLINE"] = "1"  # only the pinned, downloaded revision
    from saturn.analysis.classifier import Classifier
    from saturn.config import settings

    dev, test = load("dev"), load("test")
    before = gpu_load()
    torch.cuda.reset_peak_memory_stats()
    started = time.perf_counter()
    model = Classifier(hub_id, revision=revision)
    loaded = time.perf_counter() - started
    weights = torch.cuda.memory_allocated() / 2**20
    print(
        f"{hub_id} from {settings().model_dir}: labels {model.labels}, {weights:.0f} MiB of weights",
        flush=True,
    )

    rng = np.random.default_rng(0)
    sample = [dev[i]["text"] for i in rng.permutation(len(dev))[:SPEED_SAMPLE]]
    model.predict(sample[:64])  # warm up
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    started = time.perf_counter()
    model.predict(sample)
    torch.cuda.synchronize()
    seconds = time.perf_counter() - started
    peak = torch.cuda.max_memory_allocated() / 2**20
    reserved = torch.cuda.max_memory_reserved() / 2**20
    print(
        f"speed {len(sample) / seconds:.1f} reviews/s, peak {peak:.0f} MiB allocated, {reserved:.0f} reserved",
        flush=True,
    )

    result = {}
    for split, rows in (("dev", dev), ("test", test), ("other", load("other"))):
        started = time.perf_counter()
        probs = model.predict([r["text"] for r in rows])
        print(f"{split}: {len(rows)} reviews in {time.perf_counter() - started:.0f} s", flush=True)
        result[split] = collapse(model.labels, probs)
        result[f"{split}_ids"] = np.array([r["id"] for r in rows])
    SCORES.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(SCORES / f"{key}.npz", **result)
    meta = {
        "model": hub_id,
        "revision": revision,
        "labels": model.labels,
        "load_seconds": round(loaded, 1),
        "weights_mib": round(weights),
        "speed_reviews_per_s": round(len(sample) / seconds, 1),
        "peak_allocated_mib": round(peak),
        "peak_reserved_mib": round(reserved),
        "gpu": torch.cuda.get_device_name(),
        "dtype": str(next(model.model.parameters()).dtype),
        "gpu_before_load": before,
        "measured": time.strftime("%Y-%m-%d %H:%M"),
    }
    (SCORES / f"{key}.json").write_text(json.dumps(meta, indent=1), encoding="utf8")
    print(json.dumps(meta))


def speed() -> None:
    """Every scored model on the same 1,000 dev reviews, back to back, three times: the middle run counts.

    The figures saved while scoring were taken on different days, some with other work on the GPU.
    """
    import torch
    from saturn.analysis.classifier import Classifier
    from saturn.config import settings

    dev = load("dev")
    sample = [dev[i]["text"] for i in np.random.default_rng(0).permutation(len(dev))[:1000]]
    result = {"gpu_before": gpu_load(), "measured": time.strftime("%Y-%m-%d %H:%M"), "models": {}}
    for key in available():
        hub_id, revision, _, cache = MODELS[key]
        if key == "embed-lr":
            from saturn.understand.embed import embed as run
        else:
            os.environ["MODEL_DIR"] = str(RESEARCH_MODELS if cache == "research" else ROOT / "var" / "models")
            settings.cache_clear()
            model = Classifier(hub_id, revision=revision)
            run = model.predict
        run(sample[:64])
        torch.cuda.reset_peak_memory_stats()
        times = []
        for _ in range(3):
            started = time.perf_counter()
            run(sample)
            times.append(time.perf_counter() - started)
        result["models"][key] = {
            "per_s": round(len(sample) / sorted(times)[1], 1),
            "runs_s": [round(t, 1) for t in times],
            "peak_mib": round(torch.cuda.max_memory_allocated() / 2**20),
            "reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20),
        }
        print(key, result["models"][key], flush=True)
        run = model = None
        torch.cuda.empty_cache()
    result["gpu_after"] = gpu_load()
    (HERE / "speed.json").write_text(json.dumps(result, indent=1), encoding="utf8")


def embed_lr() -> None:
    """Logistic regression on the sentence vectors the site already computes, fitted on dev thumbs only."""
    import torch
    from saturn.understand.embed import embed
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold

    dev, test, other = load("dev-full"), load("test"), load("other")
    vectors_path = SCORES / "minilm-vectors.npz"
    if vectors_path.exists():
        saved = np.load(vectors_path)
        x_dev, x_test, x_other = saved["dev"], saved["test"], saved["other"]
    else:
        torch.cuda.reset_peak_memory_stats()
        rng = np.random.default_rng(0)
        sample = [dev[i]["text"] for i in rng.permutation(len(dev))[:SPEED_SAMPLE]]
        embed(sample[:64])
        torch.cuda.synchronize()
        started = time.perf_counter()
        embed(sample)
        torch.cuda.synchronize()
        speed = SPEED_SAMPLE / (time.perf_counter() - started)
        peak = torch.cuda.max_memory_allocated() / 2**20
        x_dev, x_test = embed([r["text"] for r in dev]), embed([r["text"] for r in test])
        x_other = embed([r["text"] for r in other])
        SCORES.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(vectors_path, dev=x_dev, test=x_test, other=x_other)
        (SCORES / "minilm-vectors.json").write_text(
            json.dumps({"speed_reviews_per_s": round(speed, 1), "peak_allocated_mib": round(peak)}), "utf8"
        )
    y = np.array([r["label"] for r in dev])
    games = np.array([r["app"] for r in dev])

    # C by cross-validation over whole games, on dev only. Out-of-fold predictions give honest dev numbers.
    folds = list(GroupKFold(n_splits=5).split(x_dev, y, games))
    best = None
    for c in (0.1, 0.3, 1, 3, 10, 30):
        oof = np.zeros(len(y))
        for train, held in folds:
            fitted = LogisticRegression(C=c, max_iter=5000).fit(x_dev[train], y[train])
            oof[held] = fitted.predict_proba(x_dev[held])[:, 1]
        auc = auc_of(y, oof)
        print(f"C={c}: dev out-of-fold AUC {auc:.4f}")
        if best is None or auc > best[0]:
            best = (auc, c, oof)
    _, c, oof = best
    fitted = LogisticRegression(C=c, max_iter=5000).fit(x_dev, y)
    p_test = fitted.predict_proba(x_test)[:, 1]
    as3 = lambda p: np.stack([1 - p, np.zeros_like(p), p], axis=1)  # noqa: E731
    np.savez_compressed(
        SCORES / "embed-lr.npz",
        dev=as3(oof),
        test=as3(p_test),
        other=as3(fitted.predict_proba(x_other)[:, 1]),
        dev_ids=np.array([r["id"] for r in dev]),
        test_ids=np.array([r["id"] for r in test]),
        other_ids=np.array([r["id"] for r in other]),
    )
    vectors = json.loads((SCORES / "minilm-vectors.json").read_text("utf8"))
    meta = {
        "model": MODELS["embed-lr"][0],
        "C": c,
        "dev_predictions": "out-of-fold, 5 folds grouped by game",
        "speed_reviews_per_s": vectors["speed_reviews_per_s"],
        "peak_allocated_mib": vectors["peak_allocated_mib"],
    }
    (SCORES / "embed-lr.json").write_text(json.dumps(meta, indent=1), encoding="utf8")
    print(json.dumps(meta))


# ---------------------------------------------------------------- metrics


def auc_of(y: np.ndarray, s: np.ndarray) -> float:
    positives = y == 1
    n_pos, n_neg = positives.sum(), (~positives).sum()
    if not n_pos or not n_neg:
        return float("nan")
    ranks = rankdata(s)
    return float((ranks[positives].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def macro_f1(y: np.ndarray, predicted: np.ndarray) -> float:
    scores = []
    for cls in (0, 1):
        tp = np.sum((predicted == cls) & (y == cls))
        fp = np.sum((predicted == cls) & (y != cls))
        fn = np.sum((predicted != cls) & (y == cls))
        scores.append(2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 0.0)
    return float(np.mean(scores))


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    """Expected calibration error: the average gap between predicted and observed thumbs-up rate."""
    edges = np.minimum((p * bins).astype(int), bins - 1)
    total = 0.0
    for b in range(bins):
        inside = edges == b
        if inside.any():
            total += inside.sum() * abs(p[inside].mean() - y[inside].mean())
    return total / len(y)


def platt(score_dev: np.ndarray, y_dev: np.ndarray):
    """A one-feature logistic map from score to P(thumbs up), fitted on dev."""
    from sklearn.linear_model import LogisticRegression

    fitted = LogisticRegression(C=1e6, max_iter=1000).fit(score_dev[:, None], y_dev)
    return lambda s: fitted.predict_proba(np.asarray(s)[:, None])[:, 1]


def best_threshold(score_dev: np.ndarray, y_dev: np.ndarray) -> float:
    candidates = np.quantile(score_dev, np.linspace(0.01, 0.99, 197))
    return float(max(candidates, key=lambda t: macro_f1(y_dev, (score_dev > t).astype(int))))


def mismatch(rows: list[dict], p3: np.ndarray) -> np.ndarray:
    """Where `trust/text.py` would say the rating and the text disagree, with this model's scores."""
    s = p3[:, 2] - p3[:, 0]
    confident = p3.max(axis=1) >= 0.85
    words = np.array([len(r["text"].split()) >= 8 for r in rows])
    y = np.array([r["label"] for r in rows])
    return words & confident & (((y == 1) & (s < -0.8)) | ((y == 0) & (s > 0.8)))


def disagreement(rows: list[dict], p3: np.ndarray) -> np.ndarray:
    """How strongly the text reads against the thumbs, for texts of 8+ words; -1 elsewhere."""
    s = p3[:, 2] - p3[:, 0]
    y = np.array([r["label"] for r in rows])
    words = np.array([len(r["text"].split()) >= 8 for r in rows])
    return np.where(words, np.where(y == 1, -s, s), -1.0)


def bootstrap_auc(y, s, base, rounds=1000, seed=0):
    """95% intervals for this AUC and for its difference from the current model's, over the same reviews."""
    rng = np.random.default_rng(seed)
    own, diff = [], []
    for _ in range(rounds):
        i = rng.integers(0, len(y), len(y))
        a = auc_of(y[i], s[i])
        own.append(a)
        if base is not None:
            diff.append(a - auc_of(y[i], base[i]))
    low, high = np.nanpercentile(own, [2.5, 97.5])
    d = np.nanpercentile(diff, [2.5, 97.5]) if diff else (np.nan, np.nan)
    return (low, high), tuple(d)


def available() -> list[str]:
    return [k for k in MODELS if (SCORES / f"{k}.npz").exists()]


def scores_for(key: str, split: str, rows: list[dict]) -> np.ndarray:
    saved = np.load(SCORES / f"{key}.npz")
    where = {i: n for n, i in enumerate(saved[f"{split}_ids"])}
    if any(r["id"] not in where for r in rows):
        sys.exit(f"{key}: scores do not cover the current {split} set. Score it again.")
    return saved[split][[where[r["id"]] for r in rows]]


def report(split: str) -> None:
    dev = load("dev")
    rows = dev if split == "dev" else load("test")
    y = np.array([r["label"] for r in rows])
    groups = np.array([r["group"] for r in rows])
    y_dev = np.array([r["label"] for r in dev])
    keys = available()
    p3 = {k: scores_for(k, split, rows) for k in keys}
    s_all = {k: p[:, 2] - p[:, 0] for k, p in p3.items()}
    s_dev = {k: (lambda p: p[:, 2] - p[:, 0])(scores_for(k, "dev", dev)) for k in keys}
    base = s_all.get(CURRENT)
    thresholds = {k: best_threshold(s_dev[k], y_dev) for k in keys}
    maps = {k: platt(s_dev[k], y_dev) for k in keys}

    print(f"{split}: {len(rows)} reviews, {len({r['app'] for r in rows})} games, thumbs up {y.mean():.1%}")
    print("Fitted on dev: the threshold for 'F1 tuned' and the map for 'ECE mapped'.\n")
    header = (
        f"{'model':16} {'AUC':>6} {'95% CI':>13} {'vs now':>15} {'F1@0':>6} {'F1 tuned':>8} "
        f"{'ECE':>6} {'ECE mapped':>10} {'Brier':>6} {'mean p':>6} {'flags':>6} {'speed/s':>7} {'peak MiB':>8}"
    )
    summary = defaultdict(dict)
    for group in ["All"] + [g for g in GROUP_ORDER if g in set(groups)] + ["Other"]:
        mask = np.ones(len(y), bool) if group == "All" else groups == group
        if mask.sum() < 30:
            continue
        yy = y[mask]
        print(f"== {group}: n={mask.sum()}, thumbs up {yy.mean():.1%}, thumbs down {int((yy == 0).sum())}")
        print(header)
        for k in keys:
            s = s_all[k][mask]
            threshold = thresholds[k]
            mapped = maps[k](s)
            p_raw = (1 + s) / 2
            auc = auc_of(yy, s)
            (lo, hi), (dlo, dhi) = bootstrap_auc(yy, s, None if k == CURRENT or base is None else base[mask])
            meta = json.loads((SCORES / f"{k}.json").read_text("utf8"))
            flags = mismatch([r for r, m in zip(rows, mask, strict=True) if m], p3[k][mask]).mean()
            vs = "" if k == CURRENT else f"[{dlo:+.3f},{dhi:+.3f}]"
            print(
                f"{k:16} {auc:6.3f} [{lo:.3f},{hi:.3f}] {vs:>15} {macro_f1(yy, (s > 0).astype(int)):6.3f} "
                f"{macro_f1(yy, (s > threshold).astype(int)):8.3f} {ece(yy, p_raw):6.3f} {ece(yy, mapped):10.3f} "
                f"{np.mean((p_raw - yy) ** 2):6.3f} {p_raw.mean():6.3f} {flags:6.2%} "
                f"{meta.get('speed_reviews_per_s', 0):7.0f} {meta.get('peak_allocated_mib', 0):8.0f}"
            )
            summary[group][k] = {
                "n": int(mask.sum()),
                "auc": auc,
                "auc_ci": [lo, hi],
                "diff_ci": [dlo, dhi],
                "f1_at_0": macro_f1(yy, (s > 0).astype(int)),
                "f1_tuned": macro_f1(yy, (s > threshold).astype(int)),
                "ece": ece(yy, p_raw),
                "ece_mapped": ece(yy, mapped),
                "mean_p": float(p_raw.mean()),
                "share_up": float(yy.mean()),
                "flags": float(flags),
            }
        print()

    # One line per model: AUC in each language group, and their plain average (the decision rule).
    shown = [g for g in summary if g not in ("All", "Other")]
    for metric in ("auc", "f1_at_0", "ece"):
        print(f"{metric} by language group; 'mean' is the average over groups, each counted once")
        print(f"  {'model':16}" + "".join(f"{g[:7]:>8}" for g in shown) + f"{'mean':>8}{'All':>8}")
        for k in keys:
            values = [summary[g][k][metric] for g in shown]
            print(
                f"  {k:16}" + "".join(f"{v:8.3f}" for v in values) + f"{np.mean(values):8.3f}"
                f"{summary['All'][k][metric]:8.3f}"
            )
        print()

    # How each model sorts reviews into positive, neutral and negative, as the site shows them.
    print("Read as negative / neutral / positive (argmax), against thumbs down / up:")
    for k in keys:
        top = p3[k].argmax(axis=1)
        print(
            f"  {k:16} {np.mean(top == 0):6.1%} {np.mean(top == 1):6.1%} {np.mean(top == 2):6.1%}"
            f"   thumbs {1 - y.mean():.1%} / {y.mean():.1%}"
        )

    # By length.
    units = np.array([r["units"] for r in rows])
    print("\nAUC by length in words (Chinese and Japanese: 2 characters = 1 word):")
    buckets = [(0, 5), (5, 20), (20, 60), (60, 10**9)]
    print(f"  {'model':16}" + "".join(f"{f'{a}-{b}' if b < 10**9 else f'{a}+':>10}" for a, b in buckets))
    for k in keys:
        line = f"  {k:16}"
        for a, b in buckets:
            m = (units >= a) & (units < b)
            line += f"{auc_of(y[m], s_all[k][m]):10.3f}"
        print(line)
    print("  n" + " " * 15 + "".join(f"{int(((units >= a) & (units < b)).sum()):>10}" for a, b in buckets))

    # Products: does the average score follow each game's share of thumbs up?
    apps = sorted({r["app"] for r in rows})
    app_of = np.array([r["app"] for r in rows])
    share = np.array([y[app_of == a].mean() for a in apps])
    print(
        f"\nPer game ({len(apps)} games): correlation of mean score with thumbs-up share, and mean gap after "
        "the dev map"
    )
    for k in keys:
        mean_s = np.array([s_all[k][app_of == a].mean() for a in apps])
        mapped = maps[k](s_all[k])
        gap = np.mean([abs(mapped[app_of == a].mean() - y[app_of == a].mean()) for a in apps])
        print(f"  {k:16} r={np.corrcoef(mean_s, share)[0, 1]:.3f}  gap {gap:.3f}")
    # The mismatch rule was set for the current model's score spread. For a new model, choose its cut-off on dev
    # so that it flags no more dev reviews than the current model does, then count flags here.
    print(
        "\nMismatch flags (8+ words, rating and text disagree). 'as now': trust/text.py's 0.8 / 0.85;"
        " 'matched': cut-off chosen on dev to flag no more than the current model does there"
    )
    target = mismatch(dev, scores_for(CURRENT, "dev", dev)).sum() if CURRENT in keys else None
    y_dev_rows = dev
    for k in keys:
        p_dev = scores_for(k, "dev", dev)
        cut = 0.8
        if target is not None:
            disagree = disagreement(y_dev_rows, p_dev)
            for c in np.arange(0.8, 1.0, 0.0005):
                if (disagree > c).sum() <= target:
                    cut = float(c)
                    break
        now = mismatch(rows, p3[k])
        matched = disagreement(rows, p3[k]) > cut
        print(
            f"  {k:16} as now {now.sum():4} ({now.mean():.2%})   matched cut {cut:.4f}: {matched.sum():4} "
            f"({matched.mean():.2%}), of them thumbs up {int((matched & (y == 1)).sum())}"
        )
    (HERE / f"report-{split}.json").write_text(json.dumps(summary, indent=1), encoding="utf8")
    if split == "test":
        other_report(keys)


def other_report(keys: list[str]) -> None:
    """Text that is not a Steam review: vehicle complaints and film reviews. Read only, never used to choose."""
    other = load("other")
    print("\nOther kinds of text, read as negative / neutral / positive:")
    for source in sorted({r["source"] for r in other}):
        mask = np.array([r["source"] == source for r in other])
        rated = mask & np.array([r["label"] is not None for r in other])
        y = np.array([r["label"] if r["label"] is not None else -1 for r in other])
        print(
            f"  {source}: {mask.sum()} texts"
            + (
                f", {rated.sum()} rated, {y[rated].mean():.0%} rated above half"
                if rated.any()
                else ", no ratings"
            )
        )
        for k in keys:
            saved = np.load(SCORES / f"{k}.npz")
            if "other" not in saved:
                continue
            p3 = saved["other"]
            top = p3[mask].argmax(axis=1)
            line = (
                f"    {k:16} {np.mean(top == 0):6.1%} {np.mean(top == 1):6.1%} {np.mean(top == 2):6.1%}"
                f"   mean score {np.mean(p3[mask, 2] - p3[mask, 0]):+.2f}"
            )
            if rated.sum() >= 20:
                line += f"   AUC vs rating {auc_of(y[rated], p3[rated, 2] - p3[rated, 0]):.3f}"
            print(line)


def examples() -> None:
    """Thumbs-up reviews of at least 8 words that the current model reads as strongly negative (dev only)."""
    dev = load("dev")
    keys = available()
    p3 = {k: scores_for(k, "dev", dev) for k in keys}
    fired = mismatch(dev, p3[CURRENT])
    up = np.array([r["label"] == 1 for r in dev])
    print(
        f"Current model: the mismatch rule fires on {fired.sum()} of {len(dev)} dev reviews "
        f"({fired[up].sum()} thumbs up, {fired[~up].sum()} thumbs down)\n"
    )
    for k in keys:
        print(f"  {k:16} fires on {mismatch(dev, p3[k]).sum()}")
    english = [i for i in np.flatnonzero(fired & up) if dev[i]["group"] == "English"]
    rng = np.random.default_rng(1)
    print()
    for i in rng.permutation(english)[:25]:
        text = " ".join(dev[i]["text"].split())
        scores = "  ".join(f"{k} {p3[k][i, 2] - p3[k][i, 0]:+.2f}" for k in keys)
        print(f"[{dev[i]['id']}] {text[:300]}\n    {scores}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "score" and args[1] in MODELS and args[1] != "embed-lr":
        score(args[1])
    elif args == ["speed"]:
        speed()
    elif args == ["embed-lr"]:
        embed_lr()
    elif len(args) == 2 and args[0] == "report" and args[1] in ("dev", "test"):
        report(args[1])
    elif args == ["examples"]:
        examples()
    else:
        sys.exit(__doc__)
