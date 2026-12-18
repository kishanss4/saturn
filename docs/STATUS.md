# Where the build stands

Updated 2026-12-12. Read this first when picking the work up again.

## Working and tested

- Collecting: Steam, US vehicle complaints (NHTSA), any public page with reviews, CSV and JSON files, pages sent by the browser extension.
- Trust checks, version `trust-3`. Text typed by agency staff no longer counts as copied, and writers the source does not name are never counted as separate accounts.
- Safety radar: reports of harm, official recalls, and complaints beside recall dates, all shown on the product page.
- Red-team lab: copied and word-swapped campaigns were strongly flagged every time on five games. Reworded campaigns mostly got through.

## Written but not wired in

- Agent shield (`docs/agents/04-agent-shield.md`): its 89 tests pass and the slow pattern is fixed. Detection is weak. It flags 76 of 78 known phrasings and none of 14,936 real reviews, but almost no reworded commands (2 of 60). Decide first whether review quotes should be off by default for AI agents; the agent that built it suggests they should.
- Understanding (`docs/agents/05-understanding.md`): themes, questions and change detection are written. `test_themes.py` last finished with 4 failures. The cause was fixed but the rerun timed out, so run it first. Then raise `NEAR` in `ask.py` to 0.55 and time about 5,000 reviews against the 3-minute target.

## Next

1. Run the 2022 Tesla Model 3 again ("Get new complaints" on its page). Its stored flags are wrong: they were made while a bug counted every unnamed writer as a copy of themselves. The bug is fixed and tested, but not yet confirmed on live data. Run any file or captured page added on 2026-12-12 again too. Then run the full test suite, because only the trust tests were run after this fix.
2. Finish and wire in the shield and understanding, from their "Integration needed" sections.
3. Build campaigns, case files and alerts (`docs/lld/06-campaigns-cases-watches.md`). Campaigns should catch reworded copies.
4. Run the lab again on `trust-3`; add hazard and agent-command attacks.
5. Compare better sentiment models, and check the AI-text threshold.
6. Update `docs/TRUST.md`, `docs/HLD.md`, `docs/PLAN.md` and the README. Drop the spare `saturn_old` database.

## Not verified

- The Amazon, Flipkart and IMDb rules have only been tried on pages we made by hand. They need a real saved page.
- The extension has not been run in a real browser.
- The hazard check found 27 of 50 real reports in its test, and 7 of the 34 sentences it picked were wrong. We labelled that test ourselves.

## Starting it

`python dev.py up`, then open http://127.0.0.1:5173.

## 2026-12-17: where this session stopped

- Themes: the grouping now never makes more groups than the sentences can fill (`FILL = 3` in
  `understand/themes.py`). On real products cut to 120 and 250 reviews this lifts sentences in a theme
  from 25% to 30% and from 36% to 38% on average; products with 500+ reviews are unchanged. Groups that
  share a word most of their writers use are merged (`MAIN = 0.5`). `tests/test_themes.py`: 23 pass.
- Understanding is wired into the database (migration 0004), worker (stage "themes"), and API (themes,
  changes, questions, agent endpoints). `tests/test_understanding_api.py`: 6 of 7 pass.
- The purity check now asks that most (80%) of a theme's reviews share one subject. The test embedding is a
  bag of words, so filler such as "on calls" pulls a few strays in; real models weigh the subject.
- Full suite: 555 passed, ruff clean (2026-12-17).
- Next: restart the API and worker, run real products through the themes stage, then the site sections
  (themes, "when opinion moved", ask box, hostile signal names, "themes" stage name).

### Later the same day

- The product page shows "What people talk about" (themes; a click filters the reviews), "When opinion
  moved" and "Ask the reviews". Checked in Edge on desktop and phone widths, no console errors.
- Themes stage on real data: Helldivers 2, first full read of 7,782 sentences in 172 s (47% in a theme);
  Tesla Model 3 in 59 s (71%). Later runs read only new reviews.
- Playwright is installed in `.venv` for browser checks; it drives the installed Edge (`channel="msedge"`).
- The campaigns and models agents were resumed after the usage limit; integrate their "Integration
  needed" sections when they report.
- Next: hostile-text lab re-run on trust-4, docs/TRUST.md and the HLD build table, case files and
  watches (LLD 6).
- Campaigns agent finished (docs/agents/06-campaigns.md). Decision: `trust/reworded.py` and
  `trust/campaigns.py` stay as tested modules, not wired into scoring. Reworded check caught 0 of 40
  hand-written reworded reviews; campaigns found 0 groups because only 34 accounts reviewed 2+ products.
  Revisit campaigns once more products are collected; for rewording, try claim-by-claim sentence matching.
- Vercel agent skills installed in `.claude/skills/` (react best practices, composition patterns,
  web design guidelines, writing guidelines). The web design review led to accessibility fixes in
  `frontend/src/Understanding.tsx`.

## 2026-12-17, end of session

- Live: https://saturn-indol-one.vercel.app (Vercel + Neon). Runbook and branch rules: docs/DEPLOY.md.
- Next: Oracle Always Free server for the whole backend (API, worker, PostgreSQL), with Vercel forwarding
  /api to it and a nightly backup to Neon. A 24/7 worker on Neon would use up its free compute hours.
  The user signs up and creates the server (A1.Flex, 2 OCPU / 12 GB, Ubuntu 24.04, key
  ~/.ssh/saturn_oracle.pub); the work goes on branch feature/oracle.
- Portfolio fixes wait on branch fix/canonical-domain in kishan-portfolio (www links, old résumé removed).
- Models agent was asked to save and stop; its notes are in docs/agents/07-models.md.

## 2026-12-18: where this session stopped

- Live site unchanged (Vercel and Neon). `development` and `main` are at `ef219ee`.
- **Oracle server**, branch `feature/oracle` (pushed, not merged): setup scripts in `deploy/oracle/`, runbook in
  its `docs/DEPLOY.md`. GitHub runs the whole setup on a fresh ARM Ubuntu 24.04 machine, and it passes.
- The Oracle network `saturn` exists in Hyderabad with ports 22, 80 and 443 open. There is no server: every
  attempt until 21:53 was refused with "Out of host capacity". To resume, run `~/.saturn-oci/wait-for-server.sh`;
  after a day, or if the session has expired, sign in again first (`oci session authenticate`, profile `SATURN`).
- When the server exists: follow the runbook, run one real analysis and time it, then add the `vercel.json`
  rewrite and release.
- **Model benchmark**, branch `feature/model-benchmark`: stopped part-way. `docs/agents/07-models.md` has the rules
  and the results so far; check the files in `var/research` before running anything again. Not reviewed yet.
