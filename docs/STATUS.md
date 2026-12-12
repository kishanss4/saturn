# Where the build stands

Updated 2026-12-12. Read this first when picking the work up again.

## Working and tested

- Collecting: Steam, US vehicle complaints (NHTSA), any public page with reviews, CSV and JSON files, pages sent by the browser extension.
- Trust checks, version `trust-3`. Text typed by agency staff no longer counts as copied, and writers the source does not name are never counted as separate accounts.
- Safety radar: reports of harm, official recalls, and complaints beside recall dates, all shown on the product page.
- Red-team lab: copied and word-swapped campaigns were strongly flagged every time on five games. Reworded campaigns mostly got through.

## In progress

- Agent shield: notes in `docs/agents/04-agent-shield.md`. Not wired in.
- Understanding (themes and questions): notes in `docs/agents/05-understanding.md`. Not wired in.

Both are committed as they stood when the session ended, so their tests may fail. `hostile.py` had a pattern that took over two minutes on crafted text; it must be fixed before wiring in.

## Next

1. Check the latest live run: the 2022 Tesla Model 3 should no longer show 12 strongly flagged phone complaints. Also check an uploaded file and a captured page.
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
