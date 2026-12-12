# SATURN

Sentiment Analysis, Trust and Understanding for Review Networks. Collects public reviews and analyses them in depth. The roadmap, architecture and source decisions are in `docs/PLAN.md`; read it before starting a phase.

`backend/` is the API, worker and analysis. `frontend/` is the website. `python dev.py up` runs everything, `python dev.py test` checks it. The trust engine is explained in `docs/TRUST.md`.

## Rules

- Scraping: respect `robots.txt` and per-site rate limits. No CAPTCHA solving, proxy rotation or browser disguise. Blocked sites use an official API or file import.
- Any user-supplied URL goes through the URL safety check, including each redirect.
- An empty response from a source is not "no reviews". Retry, then report the source as failed.
- Parsers are tested on saved pages, never on the live site in CI.
- Every figure shown to users must trace back to stored review IDs.
- Never tune a model on the fixed test set.

## Environment

Windows 11, Python 3.13, Node 22, GTX 1650 with 4 GB. PostgreSQL 19 from Scoop; `dev.py` runs a private cluster on port 54329. No Docker.

## Workflow

Use the superpowers skills for planning, test-first work and debugging. Use `webapp-testing` for browser checks.
