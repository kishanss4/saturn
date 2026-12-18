# Models: sentiment and the AI-text check

Started 2026-12-17. Scope: pick the sentiment model ("How the text reads", the rating/text mismatch signal, per-theme sentiment) and verify the AI-text detector in `trust/ai_text.py`, with honest measurements. Research only: nothing in `backend/` or the database was changed.

**Status: in progress.** Part 1: sets built, models being scored. Part 2: the original script ran; the extended version is not yet run.

## Picking up from here

Run from the project root with `.venv/Scripts/python`, `PYTHONIOENCODING=utf-8`. Everything caches under `var/research/`.

1. Sets: `research/sentiment_data.py fetch` then `build` (done: 880 API requests, 0 failed).
2. Scores: `research/sentiment_benchmark.py score KEY` for each key in `MODELS`, and `embed-lr`. Then `report dev`, choose by the rule below, then `report test` once.
3. Part 2: `research/ai_text_benchmark.py fetch`, `score KEY` for each detector, `report`.

## Done

- `research/sentiment_data.py`: fixed test set and development set (rules below).

## Test set (fixed before measuring)

Thumbs up or down is the label. Written down before any model was run on it:

- **Test**: 20 games that are not in the database and not used for development; reviews written 2026-06-01 to 2026-11-30, after every candidate's training data; at most 40 per game and language group, drawn with a fixed seed from the newest 100 in each of two windows (June to August, September to November). 14 language groups.
- **Dev**: the 10,968 Steam reviews in the database (5 games) plus up to 100 per game and language of 15 other games, written 2025-06-01 to 2026-05-31.
- Built: test **10,968 reviews**, 20 games, 734 to 800 per language group, thumbs down 6.9% (Portuguese) to 29.3% (Japanese); `var/research/sentiment/test.jsonl`, sha256 `f0047d17324c6e554f734ce8e0e229c56a0fa0563ff92141bbe89025441fe6f5`. Dev **33,311 reviews**, 15 games, sha256 `fa8044d6…f787f1c`. No game is in both.
- None of the candidates was trained on Steam reviews (checked on each card; clapAI's training set lists 54 sources, none of them games).
- Anything tuned (thresholds, calibration, the logistic regression) is fitted on dev only. Models are chosen on dev; test is read once afterwards.

**Decision rule, written before any candidate was scored:** among models with a permissive licence, pick the highest dev ROC AUC averaged over the language groups (each group counts the same, because a review in Turkish matters as much as one in English), provided it runs in at most 1.5 GB of GPU memory at the production batch size. If two are within 0.01, prefer the faster one. Calibration, the mismatch flags and speed are reported as trade-offs, not folded into one number.

My metric code reproduces the earlier figures from the scores stored in the database: ROC AUC 0.855, macro-F1 0.706 at score > 0, Korean 0.692, Turkish 0.688, Russian 0.767.

## Checked with numbers

### Part 2, first run: the original script, unchanged

`research/ai_text_benchmark.py` as committed ran without error (exit 0) with `fakespot-ai/roberta-base-ai-text-detection-v1`. Its output is in `var/research/ai_text/original-run.txt`. Its own design picks a threshold per length bucket at the 99th percentile of the calibration games and checks it on the others:

| Words | Threshold | False alarms, held-out Steam (n) | DeepSeek caught | GLM caught |
|---|---|---|---|---|
| 1-19 | 0.81 | 1.3% (2,854) | 1.6% | 0.4% |
| 20-49 | 0.86 | 1.7% (406) | 10.9% | 3.6% |
| 50-99 | 0.98 | 1.9% (157) | 27.8% | 11.3% |
| 100+ | 0.84 | **9.0%** (111) | 80.4% | 44.9% |

Two problems made me extend it rather than trust it: it takes only the newest reviews before 30 Nov 2022, which fall in the autumn sale and are mostly short (476 of 6,958 have 50+ words, so the buckets production actually scores hold 111 to 157 texts), and it never measures production's own threshold (0.99) and rules (50+ words, English test). The rewritten script keeps the same game split and data sources but samples four periods from 2018 to 2022, applies production's skip rules, and reports false alarms at 0.99.

### Part 2, rule written before any detector was scored on the larger sets

Only texts production would score are used (50+ words, passes its English test). For each detector the threshold is the lowest one that flags at most **0.5%** of the human reviews of the 8 calibration games. Among permissive detectors under 2 GB of GPU memory, the choice is the one that catches most generated reviews at that threshold, measured on the even rows of the two public sets. The 8 held-out games and the odd rows are then read once. If nothing catches a useful share at that rate, the recommendation is to switch the signal off, not to loosen it.

## Known gaps

- Steam's review API host (`api.steampowered.com`) has a robots.txt that disallows everything. The production Steam source uses this API as Valve's official keyless API, and so does this research, at one request per 1.2 s. The robots-allowed store page (`store.steampowered.com/appreviews/`) redirects our honest user agent to the home page, so it cannot be used without disguise. `Fetcher` paces requests but does not read robots.txt. Decide whether that is acceptable.

## Integration needed

Not yet.

## Next step

Finish Part 1.
