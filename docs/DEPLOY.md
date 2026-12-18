# Deploying SATURN

The public site is at https://saturn-indol-one.vercel.app.

## How it is put together

```
Visitors -> Vercel (Singapore, sin1): website + web API (api/index.py)
                 |
               Neon (Singapore): PostgreSQL 18, project "saturn"
                 |
           Owner's PC: python dev.py online  (worker and AI models, GTX 1650)
```

- **Vercel** builds `frontend/` and serves the API as one Python function. It installs only the light
  packages in `requirements.txt`; `tests/test_api_weight.py` keeps the API free of torch, transformers,
  scikit-learn and scipy.
- **Neon** holds the data. The `main` branch serves production. The `preview` branch is a copy used by
  every preview deployment, so previews can never change live data.
- **The owner's PC** runs new analyses, answers questions and checks texts. While it is off, those wait
  in the queue, and the site shows "Analysis machine offline".

Everything is free: Vercel Hobby, and the Neon free plan (1 GB storage, 100 compute-hours a month; the
data uses 36 MB). Neither has a card on file.

## Settings

Stored in Vercel (Project → Settings → Environment Variables) for Production and Preview:

| Name | Value |
|---|---|
| `DATABASE_URL` | Neon's direct connection string, as `postgresql+psycopg://…` (never the `-pooler` one) |
| `AUTHOR_HASH_KEY` | The same value as in the local `.env`, so reviewer pages keep their addresses |
| `OWNER_KEY` | `PUBLIC_OWNER_KEY` from the local `.env` |
| `ALLOWED_HOSTS` | `["*.vercel.app", "saturn.vercel.app"]`, plus any custom domain |

The local `.env` holds `ONLINE_DATABASE_URL` (Neon, direct) and `PUBLIC_OWNER_KEY`. Do not set
`OWNER_KEY` locally: it would lock your own machine's API too.

## Everyday tasks

| Task | Command |
|---|---|
| Take the public site's jobs (analyses, questions, checks) | `python dev.py online` |
| Replace the online data with this machine's | `python dev.py publish` |
| Start an analysis on the public site | Click **Owner key** in the site's top bar, paste `PUBLIC_OWNER_KEY` once |

`python dev.py online` keeps the database awake, at about a quarter of a compute-hour per hour. The free
plan therefore allows about 400 hours of it a month, so run it when it is needed rather than all day.
Without it, Neon sleeps when nobody visits, and the first visit after that takes a second longer.

`publish` replaces everything online, including questions visitors asked. Run it after analysing
locally, not while the online worker is busy.

## Branches

| Branch | Deploys to | Rule |
|---|---|---|
| `main` | Production | Only merges from `development`, each a release |
| `development` | Preview: `saturn-git-development-….vercel.app` | Receives finished features |
| `feature/<name>` | Its own preview | One change each, started from `development` |

The flow for every change:

```
git switch development && git pull
git switch -c feature/<name>
# work, commit, test: python dev.py test
git push -u origin feature/<name>          # Vercel builds a preview
git switch development && git merge --no-ff feature/<name> && git push
# check the development preview, then release:
git switch main && git merge --no-ff development && git push
```

Preview deployments sit behind Vercel's login (Deployment Protection), so only the owner sees them.

## Schema changes

`publish` copies the schema along with the data. To migrate online data in place instead:

```
cd backend
DATABASE_URL=<ONLINE_DATABASE_URL as postgresql+psycopg://…> ../.venv/Scripts/python -m saturn.cli migrate
```

Do the same for Neon's `preview` branch, before merging code that needs the new schema.

## Moving the backend to an Oracle server

Not live yet. `deploy/oracle/` puts the API, the worker, the models and PostgreSQL on one Oracle Always
Free server, so the public site no longer needs the owner's PC. Vercel keeps serving the website and
forwards `/api` to the server. Neon becomes the nightly copy.

`.github/workflows/server.yml` runs the whole setup on a fresh ARM Ubuntu 24.04 machine whenever those
files change. It does not cover Oracle's own network, a public certificate, or an analysis with the models.

### 1. Create the server (in Oracle's console)

- Image Ubuntu 24.04, shape VM.Standard.A1.Flex, 2 OCPU and 12 GB, with a public IPv4 address.
- SSH key: the public half only, `saturn_oracle.pub`.
- In the subnet's security list, allow TCP 80 and 443 from `0.0.0.0/0`.

### 2. Set it up

Stop `python dev.py online` first, and let running analyses finish: setup copies the data from Neon once.

Create `saturn.env` with three lines. The keys must match Vercel's, or reviewer pages change address.

```
AUTHOR_HASH_KEY=<from the local .env>
OWNER_KEY=<PUBLIC_OWNER_KEY from the local .env>
NEON_URL=<ONLINE_DATABASE_URL from the local .env, starting postgresql://>
```

```
scp -i ~/.ssh/saturn_oracle -r deploy/oracle saturn.env ubuntu@<ip>:
ssh -i ~/.ssh/saturn_oracle ubuntu@<ip> 'sudo bash oracle/setup.sh saturn.env && rm saturn.env'
```

It ends with `Ready: https://<ip>.sslip.io`. That name needs no domain; add `SITE_HOST=<name>` to
`saturn.env` to use another. Setup can be run again at any time and keeps the server's data.
Delete the local `saturn.env` too.

### 3. Send the site's traffic there

Add this as the first entry of `rewrites` in `vercel.json`, and release it:

```json
{
  "source": "/api/:path*",
  "has": [{ "type": "host", "value": "saturn-indol-one.vercel.app" }],
  "destination": "https://<ip>.sslip.io/api/:path*"
}
```

Only production is forwarded. Previews keep using the Vercel function and Neon's `preview` branch.

**From then on, do not run `python dev.py publish` or `online`.** Both work on Neon, which the server
overwrites every night.

### Running it

| What | How |
|---|---|
| Releases | The server checks `main` every five minutes. It waits for running analyses, and goes back to the previous version if the new one does not start. Migrations are not undone. |
| Backups | 21:30 UTC: a dump in `/var/lib/saturn/backups` (kept a week), then Neon |
| Logs | `journalctl -u saturn-api -u saturn-worker -f` |
| Back up now | `sudo systemctl start saturn-backup` |
| Change these scripts or services | Copy `deploy/oracle` over and run setup again; releases do not update them |

**If the server is lost:** remove the rewrite and release. The site then runs on Vercel and Neon again, with
the data of the last backup, and `python dev.py online` takes the jobs.
