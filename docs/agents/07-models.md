# Models: sentiment and the AI-text check

Started 2026-12-17. Scope: pick the sentiment model ("How the text reads", the rating/text mismatch signal, per-theme sentiment) and verify the AI-text detector in `trust/ai_text.py`, with honest measurements. Research only: nothing in `backend/` or the database was changed.

**Status: in progress.** Part 1 (sentiment): data being fetched. Part 2 (AI text): not started.

## Picking up from here

1. `python research/sentiment_data.py fetch`, then `build` (both cached; `fetch` only downloads what is missing).
2. Part 1 scoring and report: not yet written.
3. Part 2: `research/ai_text_benchmark.py`, not yet run.

## Done

- `research/sentiment_data.py`: fixed test set and development set (rules below).

## Test set (fixed before measuring)

Thumbs up or down is the label. Written down before any model was run on it:

- **Test**: 20 games that are not in the database and not used for development; reviews written 2026-06-01 to 2026-11-30, after every candidate's training data; at most 40 per game and language group, drawn with a fixed seed from the newest 100 in each of two windows (June to August, September to November). 14 language groups.
- **Dev**: the 10,968 Steam reviews in the database (5 games) plus up to 100 per game and language of 15 other games, written 2025-06-01 to 2026-05-31.
- Anything tuned (thresholds, calibration, the logistic regression) is fitted on dev only. Models are chosen on dev; test is read once afterwards.

**Decision rule, written before any candidate was scored:** among models with a permissive licence, pick the highest dev ROC AUC averaged over the language groups (each group counts the same, because a review in Turkish matters as much as one in English), provided it runs in at most 1.5 GB of GPU memory at the production batch size. If two are within 0.01, prefer the faster one. Calibration, the mismatch flags and speed are reported as trade-offs, not folded into one number.

My metric code reproduces the earlier figures from the scores stored in the database: ROC AUC 0.855, macro-F1 0.706 at score > 0, Korean 0.692, Turkish 0.688, Russian 0.767.

## Checked with numbers

Not yet.

## Known gaps

- Steam's review API host (`api.steampowered.com`) has a robots.txt that disallows everything. The production Steam source uses this API as Valve's official keyless API, and so does this research, at one request per 1.2 s. The robots-allowed store page (`store.steampowered.com/appreviews/`) redirects our honest user agent to the home page, so it cannot be used without disguise. `Fetcher` paces requests but does not read robots.txt. Decide whether that is acceptable.

## Integration needed

Not yet.

## Next step

Finish Part 1.
