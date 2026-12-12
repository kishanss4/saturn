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
