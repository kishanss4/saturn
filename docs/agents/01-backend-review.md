<!-- Agent report, 2026-12-12. Reviewed commit f67026d by reading; no code was run. -->

# Backend review: ranked findings

I ran none of the project's code. Everything below comes from reading it, the installed library sources (procrastinate 3.12, SQLAlchemy 2.1.10, transformers 5.27.1, sklearn) and some arithmetic in awk. Files were reformatted while I worked; line numbers match the tree at about 13:55 today.

**Side effect:** one of my commands included a whole-disk `find`, which went into the background. I stopped that task, which was my own. I changed no project files.

## High

**1. Honest reviewers get "strong" for a stock phrase. Certain.** `trust/copies.py:12-13, 65`
- **Trigger:** "One of the best games I have ever played" is 9 words and exactly 40 characters, so it passes both minimums. Three accounts posting it get weight 0.6, which is risk 60 and "strong" with no other evidence. They are then left out of the adjusted score.
- **Fix:** raise the minimums (about 20 words and 100 characters) before copying can be strong alone. Below that, cap the weight at 0.45 so a second family is needed.

**2. Steam checklist reviews cluster whichever boxes are ticked. Certain when boxes are space-separated ("☐ Bad ☑ Good").** `trust/copies.py:35-42`
- **Trigger:** `char_wb` n-grams do not cross words, so "☐" and "☑" become standalone tokens. Two people who tick the same number of boxes but opposite answers get identical vectors (similarity 1.0). Five users of the template all get 0.75, "strong".
- **Fix:** drop unticked lines and template headings before comparing, or leave texts with several ☐/☑ out of the copy check.

**3. AI wording can tip a case to "strong", which TRUST.md forbids. Certain.** `trust/score.py:24-34`
- `corroborated` ignores MACHINE, but `risk` still includes it.
- **Trigger:** link 0.25 + barely_used 0.3 gives about 47, "some". Adding ai_text 0.3 gives 63, "strong". An open free-copy disclosure (0.2) + under 10 minutes' play (0.3) + AI-tidied text gives 61, "strong".
- **Fix:** compute the risk without MACHINE and require that to be at least 60 for STRONG.
- The existing tests miss it: they only pair MACHINE with nothing or with one family.

**4. A run can stay "queued" forever and block its product. Certain.** `api/main.py:100-101`, `jobs/queue.py:21-28, 65`
- **Trigger A:** the run is committed, then `defer` fails or the API dies.
- **Trigger B:** the worker is killed after fetching the job but before the first commit in `execute`. That window includes the sklearn/scipy import. The Procrastinate job stays `doing` and is never fetched again.
- The sweeper only looks at `running`, so every later POST returns the dead run.
- **Fix A:** defer inside the same transaction. 3.12 supports it: pass `connection=session.connection().connection.driver_connection` to `configure_task`, then commit.
- **Fix B:** also fail old queued runs that have no `todo` job.

**5. "Leave out the N flagged reviews and the score goes from X to Y" compares different sets. Certain.** `insights/overview.py:27-36`
- The first figure covers all reviews. The second inner-joins Trust, so it also drops reviews not yet assessed.
- **Trigger:** a finished product with 1,000 reviews; a second run saves 900 more and then fails on a 429. The change shown is mostly the 900 unassessed reviews. The same happens while a run is in progress.
- **Fix:** compute both figures over assessed reviews only, and show the unassessed count.

**6. Collection gaps are read as zero-review days, so ordinary days become surges. Certain.** `trust/timing.py:44-54`
- **Trigger:** a game with 200 reviews a day, collected today and again 3 months later, 1,000 each time. About 85 uncollected days count as 0, so the median is 0 and nearly every collected day is reported as a surge, "usually 0".
- **Fix:** record the date range each run covered and use only covered days. The simplest version starts at the latest run's oldest review.

## Medium

**7. Surge days use the machine's time zone; the trend uses UTC. Certain.** `trust/timing.py:38`, `db/session.py:12`
- `var/postgres/postgresql.conf` has `timezone = 'Asia/Calcutta'`, and psycopg returns datetimes in that zone.
- **Trigger:** a review at 20:00 UTC on 1 March counts towards a 2 March surge but sits on 1 March in the chart. CI's container normally runs in UTC, so CI would not show it.
- **Fix:** `create_engine(..., connect_args={"options": "-c timezone=utc"})`.

**8. A long review bomb is labelled "The mix of opinions was normal". Certain.** `trust/timing.py:56-58`
- The baseline includes the other bomb days.
- **Trigger:** 2 reviews a day at 90% positive for 30 days, then 200 negatives a day. From about the 7th bomb day the baseline falls to 5% positive and p is above 0.001, so all bomb days become "mixed" and no review is flagged.
- **Fix:** find surge days first, then build the baseline from the other days.

**9. Ordinary sentences match the promotion and contact patterns, and the stated reason is false. Certain.** `trust/text.py:9-18`
- "Support promised to contact me and never did" gives "Asks readers to get in touch" (0.5).
- "The telegram missions are great" also gives 0.5. With under 10 minutes' play that is 65, "strong".
- "Devs give free skins every season" gives promotion 0.6. With a free copy that is 68, "strong".
- **Fix:** require an imperative or a handle/number nearby ("contact me at/on", "telegram: @x", "get/claim free skins"), and lower the bare-word weights.

**10. Obvious adverts pass. Certain.** `trust/text.py:8`
- A bare domain needs a trailing `/path`. "Buy cheap keys at cheapkeys.com" raises no text signal, and at 6 words 500 identical copies are also ignored.
- **Fix:** make the path optional: `\.(?:com|...)\b(?:/\S*)?`.

**11. An empty page mid-run counts as the end. Certain in code; how often Steam does this is unknown.** `sources/steam.py:73-74`
- **Trigger:** an empty page 4 ends a 5,000-review run at 300, marked "done" with no warning. An empty first page fails without a retry. This breaks the CLAUDE.md rule on empty responses.
- **Fix:** retry the same cursor a few times, then raise `SourceError` or mark the run partial.

**12. Edited reviews are never updated. Certain.** `jobs/pipeline.py:65`
- **Trigger:** a reviewer flips from recommended to not recommended. `on_conflict_do_nothing` keeps the old vote and text forever.
- **Fix:** upsert rating, body and meta, and delete the Sentiment and Trust rows when the body changes. `added` must then count only true inserts.

**13. Steam IDs inside review text are stored and returned. Certain.** `sources/steam.py:91-96, 117`
- Only `author.steamid` is removed.
- **Trigger:** "add me steamcommunity.com/profiles/7656119…" is saved in `reviews.body`, the raw page and the cluster `sample`, and the API returns it.
- **Fix:** replace `7656119\d{10}` in the text before building both `body` and `raw`. Archive an allow-list of author fields instead of removing one.

**14. Stopping mid-run blocks the product for up to 15 minutes; a text check hangs for good. Certain.** `dev.py` `up()`, `jobs/queue.py:42-68`
- Ctrl+C terminates the worker at once. The run stays `running` until the sweep, and a killed `run_text_check` never reports done.
- **Fix:** with a single worker, mark all `running` runs failed at worker start, and give unfinished text checks an age limit.

## Low

**15. One malformed review fails every run for its product. Likely (needs such a review).** `jobs/pipeline.py:32, 65`
- A NUL character raises psycopg `DataError`. A lone surrogate raises `UnicodeEncodeError` in `page.raw.encode()`. Posting `"a\u0000b"` to `/api/checks` gives a 500 the same way.
- **Fix:** strip both in `parse` and in `CheckRequest`.

**16. `rapid_posting` depends on collection order. Certain.** `jobs/pipeline.py:121-131`
- **Trigger:** an account posts on A, B, C and D within 10 minutes and you collect them in that order. Only D is flagged; A to C stay clean until re-run.
- **Fix:** re-assess the other affected products, or compute this signal at read time.

**17. Pasted non-English text is scored as English. Certain.** `trust/ai_text.py:28-32`
- **Trigger:** a 60-word Spanish paragraph in `/api/checks` has no language and over 90% ASCII letters, so it returns `ai_checked: true`.
- **Fix:** add an English stop-word check when the language is unknown.

**18. Search is case-sensitive outside ASCII. Certain.** `dev.py:71`
- With `--locale=C`, "игра" does not find "Игра".
- **Fix:** `--locale-provider=builtin --locale=C.UTF-8`. The existing cluster must be recreated.

**19. Pacing does not apply across requests. Certain.** `scraping/fetcher.py:25`
- `_last` belongs to one `Fetcher`, and every search creates a new one, so quick searches reach Steam unpaced.
- **Fix:** share the timestamps at module level behind a lock.

**20. The example hash key is accepted. Certain if `.env.example` is copied.** `config.py`
- With the public key `change-me`, reviewer hashes can be reversed by trying every account number.
- **Fix:** refuse to start with that value.

## Tests that prove less than they say

- **`test_text_check_is_queued`** never looks in `procrastinate_jobs`. `configure_task` allows unknown names by default, so a misspelled task name would pass.
- **`test_review_bomb_is_found_and_named`** (line 94) uses `all(...)` over flagged items, which passes if nothing is flagged. Assert there are 60 or more.
- **`test_steady_reviews_have_no_surge`** uses 8 a day, below `MIN_COUNT` 15, so the statistics never run. Use 40 a day.
- **No coverage:** pipeline tests call `execute()` directly, so `run_analysis`, its failure path, `fail_abandoned_runs` and `text_check.check` are never exercised.
- I found no test that should fail because the test itself is wrong.

## Traced, no defect found

- **Queue:** deferring from sync endpoints works, because `lifespan` opens the same cached sync connector that `queue.app` uses. The selector loop, periodic task and schema apply also look right.
- **Concurrency:** the row lock does stop two simultaneous POSTs creating two runs.
- **SQLAlchemy:** implicit joins, JSONB `contains`, upserts, `GROUP BY` bucket, and delete-then-insert of Trust.
- **Tokenizer:** overflow mapping and `pad`.
- **Imports:** the API does not import torch.

**Not checked:** whether float16 gives valid numbers on the GTX 1650. Confirm the first real run has no NaN scores.
