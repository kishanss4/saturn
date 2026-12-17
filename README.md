# SATURN

**Sentiment Analysis, Trust and Understanding for Review Networks**

SATURN collects public reviews of a product, measures how people feel, and shows which reviews look copied, promotional or coordinated, with the evidence for each.

Version 2 is being built on this branch. Today it covers Steam games. More sources are planned in [docs/PLAN.md](docs/PLAN.md).

## What it does

- **Collects** up to 5,000 of the latest reviews from Valve's official API. No key is needed.
- **Reads sentiment** with a multilingual model, on your GPU if you have one.
- **Checks trust** in six ways: text, copied text, reviewer activity, timing, rating against words, and AI-like wording. See [docs/TRUST.md](docs/TRUST.md).
- **Shows its work.** Every number on the page opens the reviews behind it.

Trust flags are reasons to look closer. They are not proof that a review is fake.

## Set up

You need Python 3.12 or newer, Node.js 22 and PostgreSQL (on Windows: `scoop install postgresql`).

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS and Linux: source .venv/bin/activate

# NVIDIA GPU:
pip install torch --index-url https://download.pytorch.org/whl/cu126
# No GPU:
pip install torch --index-url https://download.pytorch.org/whl/cpu

pip install -e "backend[models,dev]"
```

## Run

```bash
python dev.py up
```

Open http://127.0.0.1:5173. The first run creates a private database in `var/`, and the first analysis downloads the models (about 1 GB).

| Command | What it does |
|---|---|
| `python dev.py up` | Starts the database, API, worker and website |
| `python dev.py test` | Runs the linter and the tests |
| `python dev.py stop` | Stops the database |

The public site, https://saturn-indol-one.vercel.app, runs the same code on Vercel and Neon, with new
analyses done by the owner's computer. How it is deployed, and the branch rules, are in docs/DEPLOY.md.

## For AI agents

SATURN can serve review evidence to an AI assistant over MCP. With the API running, add this server to
the assistant's MCP settings:

```json
{
  "mcpServers": {
    "saturn": {
      "command": "D:/SATURN Project/.venv/Scripts/python",
      "args": ["-m", "saturn.agents.mcp"],
      "cwd": "D:/SATURN Project/backend",
      "env": { "SATURN_API": "http://127.0.0.1:8000" }
    }
  }
}
```

Its tools are read-only: `find_product`, `product_evidence`, `hazard_reports` and `check_text`. Review
text is written by strangers, so quotes are left out unless the agent asks for them, and then they come
marked as untrusted. `check_text` reports text that tries to give orders to an AI reader.

## Layout

```
backend/saturn/
  sources/     where reviews come from, one file per site
  scraping/    HTTP client with pacing and retries
  analysis/    sentiment models
  trust/       the trust checks and how they combine
  insights/    the numbers behind the product page
  understand/  themes, changes in opinion, and answers from review sentences
  agents/      evidence and the MCP server for AI assistants
  jobs/        the background pipeline
  api/         web API
frontend/src/  the website
research/      model benchmarks
docs/          plan and design notes
```

## Licence

MIT
