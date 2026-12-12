# SATURN v2 plan

Written 2026-12-12. This is the master roadmap. Each phase gets its own detailed task plan when it starts.

## What we are building

You give SATURN a product, app, game or page URL. It collects the public reviews, works out what people like and dislike and how that is changing, and shows the evidence: every chart and claim links back to the reviews behind it.

The four questions it must answer for any product:

1. How do people feel, and is it getting better or worse?
2. Which specific things (battery, price, support) drive that feeling?
3. What changed, and when?
4. How does it compare with a competitor?

## Where the project is today

| Finding | Consequence |
|---|---|
| The page picks the largest of VADER's positive, negative and neutral shares. Neutral is nearly always the largest. All 4 sample reviews I tried showed "Neutral", including "Terrible product... refused to refund me". | The core result is wrong, so the analysis is replaced, not extended. |
| `Procfile` starts `sentiment-analysis.app:app`, but `app.py` now lives in the root. | The deploy command points at a module that no longer exists. |
| `node_modules/flask` is an unrelated Sass font library, committed to git. | Delete it along with `package.json` and `package-lock.json`. |
| No database, tests, background jobs or scraping. | Nothing to migrate. We can restructure freely. |
| The repo has been stuck mid-rebase since August 2025. Local `main` equals GitHub `main`; the rebase adds only a broken `sentiment-analysis/Procfile`. | Abort the rebase before starting. Nothing of value is lost. |

## Where reviews come from

This decides what the product can be, so each source was checked on 2026-12-12.

### Build these

| Source | Method | Result of the check |
|---|---|---|
| Steam | Official `IUserReviewsService/GetAppReviews/v1`, no key | Works. Returns text, votes, playtime and refund flag. The older `appreviews` URL used in most tutorials now redirects to the homepage. |
| Metacritic | HTML parsed with BeautifulSoup | Works. Reviews are in the served HTML, and `robots.txt` does not block the review pages for general crawlers. |
| Hacker News | Algolia API, no key | Works. Discussion, not star reviews. |
| Apple App Store | Public RSS feed | Works intermittently: the same URL returned 0 reviews, then 50. An empty reply must be retried and never reported as "no reviews". |
| Stack Exchange, GitHub issues | Official APIs | Both work. Useful for developer tools. |
| Any URL | BeautifulSoup, reading schema.org `Review` data (JSON-LD, microdata) | Covers shops and review pages that publish structured data, without a custom parser for each. |
| CSV / JSON upload | Import | Covers every site we cannot collect from, and your own data. |

### Only with an account or key

| Source | What is needed |
|---|---|
| YouTube comments | Free API key. Default 10,000 units a day; a comment page costs 1 unit. |
| Trustpilot | API key from Trustpilot. |
| Reddit | Approval from Reddit. Third-party reports say new requests closed on 2026-10-31; confirm with Reddit before planning around it. |

### Not by scraping

Trustpilot, Reddit, IMDb and Yelp set `Disallow: /` for general crawlers. Flipkart and Goodreads disallow their review paths, and Amazon disallows several of its own. SATURN will not bypass these with proxies, fake browsers or CAPTCHA solving: it breaks constantly and puts the project at legal risk. Use a key or a file import instead.

Still unchecked: G2, Tripadvisor and Google Play reviews (the Play page loads, but its structured data has only the overall rating). `robots.txt` is also not the same as a site's terms, so read the terms of each source before any commercial use.

## Architecture

```
 Browser (React)
     |  REST + live progress (SSE)
 API (FastAPI) ---------------- PostgreSQL
     |  enqueue                  reviews, results, job queue
     v                              ^
 Scrape workers  -> raw pages ------+
 Analysis workers (GPU or CPU) -----+
 Report worker (LLM, optional) -----+
```

| Part | Choice | Why |
|---|---|---|
| API | FastAPI, SQLAlchemy, Alembic | Async, typed, and generates the API contract the frontend uses. |
| Database and queue | PostgreSQL, with Procrastinate for jobs | One service to run instead of three. Redis has no good native Windows build. |
| Fetching | httpx; Playwright only for pages that need JavaScript | Plain HTTP is far cheaper. |
| Parsing | BeautifulSoup with lxml | As requested, and fast enough: the network is the bottleneck. |
| Analysis | PyTorch and Transformers | Runs on your GTX 1650 (4 GB), falls back to CPU. |
| Frontend | React, TypeScript, Vite, Tailwind | A dashboard behind a login does not need server rendering. |
| 3D | three.js through react-three-fiber | Topic map only. |

How it scales: the API holds no state and workers pull from the queue, so you add capacity by starting more of either. Dashboards read pre-computed daily totals, not raw reviews. Analysis results are stored per model version, so a better model can re-score old reviews without scraping again.

### Folder layout

```
backend/
  saturn/
    api/          routes, auth, live progress
    sources/      one file per source, all with the same interface
    scraping/     fetcher, robots, rate limits, URL safety, page archive
    analysis/     sentiment, aspects, emotions, topics, authenticity
    insights/     trends, comparisons, reports
    jobs/         queue tasks
    db/           models, migrations
  tests/          includes saved pages for parser tests
frontend/src/
research/         model evaluation and tuning
docs/
```

### Scraping rules built into the engine

- Check `robots.txt`, and limit request rate per site.
- Retry with backoff; stop a source automatically after repeated failures.
- Save each raw page, so a parser fix can be replayed without fetching again.
- Block private and internal addresses, including after redirects. Users submit URLs, so without this the server could be used to reach internal systems.
- Store author names only as a hash.
- Test every parser on saved pages, with a daily live check that reports when a site changes its layout.

## The analysis

| Layer | What you get | Starting model |
|---|---|---|
| Sentiment | Score and confidence per review and per sentence | `lxyuan/distilbert-base-multilingual-cased-sentiments-student` (135M parameters, Apache-2.0) vs `cardiffnlp/twitter-roberta-base-sentiment-latest` (CC-BY-4.0); the benchmark decides |
| Aspects | "Battery: 82% negative, 140 mentions" | `yangheng/deberta-v3-base-absa-v1.1` (184M, MIT) |
| Emotion | Anger, joy, disappointment and more | `SamLowe/roberta-base-go_emotions` (125M, MIT) |
| Topics | Themes nobody listed in advance | BERTopic with `paraphrase-multilingual-MiniLM-L12-v2` (Apache-2.0) |
| Change detection | The date sentiment shifted and the topics behind it | Statistical, no model |
| Authenticity signals | Near-duplicates, bursts, rating and text that disagree | Rules. Shown as signals, never as "this review is fake". |
| Reports and Q&A | Written summary and answers, each citing review IDs | LLM behind a switchable interface. Optional; everything else works without it. |

**Measuring accuracy.** A fixed test set of 500 hand-labelled reviews across sources, plus star ratings as rough extra labels. The headline metric is macro-F1, because reviews are mostly positive and plain accuracy would hide weak detection of complaints. VADER, used correctly, is the baseline to beat. The app shows how many reviews each figure rests on and says so when there are too few.

## Phases

Each phase ends with something you can run. A phase is finished only when its check passes.

| # | Phase | Delivers | Finished when |
|---|---|---|---|
| 0 | Clean base | Git repaired, junk removed, new layout, PostgreSQL, tests and CI | One command starts the app; CI is green |
| 1 | First full slice | Enter a Steam game, watch progress, see scored reviews and a trend chart | 1,000 real reviews go from URL to chart |
| 2 | Scraping engine | Scraping rules above; Metacritic, Hacker News, App Store, any-URL and file import | Every parser passes on saved pages; internal URLs are refused |
| 3 | Deep analysis | Aspects, emotions, topics, authenticity; benchmark | The chosen model beats the VADER baseline on the fixed test set |
| 4 | Analytics site | Overview, aspects, topics, review explorer, filters, export | Any figure can be clicked through to its reviews; browser tests pass |
| 5 | Reports and Q&A | Cited summaries, "ask the reviews", PDF export | Every claim cites a real review; invented citations are rejected by code |
| 6 | Compare and monitor | Competitor comparison, scheduled collection, alerts, 3D topic map | A simulated drop in sentiment triggers an alert |
| 7 | Scale and launch | Accounts, workspaces, API keys, limits, monitoring, deployment | With 100,000 reviews, dashboard calls take under 300 ms at the 95th percentile |

Phase 1 comes before the full scraping engine on purpose: it proves the whole path early, on the most reliable source.

## Risks

| Risk | Response |
|---|---|
| A site changes its layout or API, as Steam did in October | Saved pages, daily live check, one isolated file per source |
| Hosting cost. Sentiment, aspect and emotion weights alone are about 1.8 GB at full precision. | API and analysis workers deploy separately, and models are shrunk with ONNX. Small free web tiers will not run the analysis. |
| Sarcasm and mixed reviews | Score per sentence and aspect, show confidence, include hard cases in the test set |
| Scope | Phases 0 to 4 are already a complete product. 5 to 7 can be dropped or reordered. |

## Claude Code tooling

All six repositories were cloned and read. They overlap heavily: three are competing workflow systems, and running them together means conflicting instructions and slower sessions. The project uses one workflow system and one testing skill.

| Repository | Decision | Reason |
|---|---|---|
| obra/superpowers | **Installed**, this project only | Planning, test-first development, debugging and review, with a single start-up hook |
| ComposioHQ/awesome-claude-skills | **One skill installed**: `webapp-testing` | Browser testing for the dashboard. Two Windows problems fixed in our copy. The rest does not apply here. |
| karpathy/autoresearch | **Idea reused in Phase 3** | It trains a language model on a large GPU, so the code does not fit. Its loop does: change one file, score against a locked test, keep or revert. We cap the number of runs and confirm on data the loop never sees. |
| open-gsd/gsd-core | Skipped | Does the same job as superpowers, with about 70 commands and hooks on most tool calls. The best alternative if you want stricter phase tracking. |
| garrytan/gstack | Skipped | Good review and QA tools, but it needs Bun and adds hooks to your global settings for every project. Worth another look at Phase 7. |
| img2threejs/img2threejs | Skipped | Rebuilds an object from a photo. The 3D topic map is drawn from data, so it has no photo to work from. |

The other repositories in your first list (everything-claude-code, anthropics/skills, awesome-claude-code and the autoresearch adaptation) were not inspected.

## Sources

- [Steam IUserReviewsService](https://partner.steamgames.com/doc/webapi/IUserReviewsService)
- [Steam endpoint switch-off](https://mixed-news.com/en/steam-user-reviews-api-october-22-replacement-no-key/)
- [YouTube quota costs](https://developers.google.com/youtube/v3/determine_quota_cost)
- [Trustpilot service reviews API](https://developers.trustpilot.com/service-reviews-api/)
- [Reddit API access in 2026 (third party)](https://data365.co/blog/reddit-api-pricing)
