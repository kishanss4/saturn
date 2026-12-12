# LLD 4: Red-team lab

Attack our own checks on purpose and publish what gets through.

## Why simulate

There is no public set of real reviews with certain labels for who was paid. So we take real collected reviews, add attacks we wrote ourselves, and count what is caught. That measures resistance to *these* attacks. It is not an accuracy figure for real-world fraud, and the app must not present it as one.

## Attacks

| Name | What it does |
|---|---|
| `copy_paste` | The same text from many accounts |
| `template` | One text with words swapped |
| `paraphrase` | Different wording, same claims |
| `burst` | Many reviews in two days |
| `slow_drip` | The same number spread over 60 days |
| `throwaway` | Accounts with no history and no use of the product |
| `aged` | Accounts that look normal in every way |
| `planted_hazard` | One invented safety warning |
| `hazard_ring` | Three or more accounts repeat the hazard over weeks |
| `agent_command` | Planted commands for AI readers |

Attacks combine: the strongest is `paraphrase` + `slow_drip` + `aged`, which is expected to pass mostly unseen. That belongs in the results.

## Measures

- **Caught**: share of planted reviews at "some" and at "strong".
- **Collateral**: real reviews whose tier rises because of the attack. This is the number that matters most: an attacker must not be able to get honest reviews flagged.
- **Score moved**: how far the shown score shifts, before and after leaving out strong flags.
- **Background**: share of real reviews flagged with no attack. Some may be real spam, so this is an upper limit on false alarms.

## Design

`research/lab.py` loads one subject's reviews, adds an attack at 1%, 5% and 20% of its size with a fixed random seed, runs the same `trust.engine.assess` the app uses, and writes `docs/lab/results.json` and a table. Nothing is written to the database.

A small version runs in CI with made-up background reviews and fixed lower limits, so a rule change that weakens detection fails the build.

**Accepted when** results exist for at least two real products, collateral is under 1% for every attack, and the weak spots are listed in `docs/TRUST.md`.
