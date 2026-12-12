# SATURN

Collects public reviews and analyses them in depth. The roadmap, architecture and source decisions are in `docs/PLAN.md`; read it before starting a phase.

The Flask app in the root (`app.py`, `templates/`) is the old version and is replaced in Phase 0 and 1.

## Rules

- Scraping: respect `robots.txt` and per-site rate limits. No CAPTCHA solving, proxy rotation or browser disguise. Blocked sites use an official API or file import.
- Any user-supplied URL goes through the URL safety check, including each redirect.
- An empty response from a source is not "no reviews". Retry, then report the source as failed.
- Parsers are tested on saved pages, never on the live site in CI.
- Every figure shown to users must trace back to stored review IDs.
- Never tune a model on the fixed test set.

## Environment

Windows 11, Python 3.13, Node 22, GTX 1650 with 4 GB. No Docker or PostgreSQL installed as of 2026-12-12.

## Workflow

Use the superpowers skills for planning, test-first work and debugging. Use `webapp-testing` for browser checks.
