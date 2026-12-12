# 02 Intake

Builds [LLD 1](../lld/01-intake.md). Status: in progress (2026-12-12). Parts not listed under Done are not finished.

## Done

- **Address safety** (`scraping/safety.py`): `fetch(url, before=, missing_ok=, interval=, max_bytes=)`. Public addresses only, connection pinned to the checked address with the right SNI and `Host`, certificate checked, redirects by hand (5), 8 MB of unpacked bytes, 60 s in total, 3 tries, paced per host.
- **Robots** (`scraping/robots.py`): `check(url)` raises if disallowed and returns the crawl delay. Kept for a day. 404 means allowed; 401, 403 and a server error mean no.
- **Embedded extractor** (`extract/values.py`, `candidates.py`, `embedded.py`) and `extract_capture` in `sources/webpage.py`. No rules for any one site, except that Metacritic's 10-point scale is written down (a page of only low scores would otherwise be read as out of 5).
  - Groups in which most objects have a rating win over longer lists of undated comments. The LLD only says "most distinct texts"; a product page with a long Q&A list would lose its reviews that way.
  - A date is kept only if its day is certain. "5/6/2025" is decided by the other dates on the page, and stays empty if nothing decides it. A wrong or rounded date would create false timing signals.
  - An account known only by a display name is hashed together with the product, so "John" on two products is never linked. A name seen twice on a page, or a shared one such as "Amazon Customer", gets no hash.
- **Vehicles** (`sources/vehicles.py`, name `vehicles`, `kind = "complaints"`): search by "2022 Tesla Model 3" against NHTSA's own lists, start by id (`2022/TESLA/MODEL 3`) or by the link search returns. `rating` and `author_hash` stay empty. `meta` holds `incident_date`, `components`, `crash`, `fire`, `injuries`, `deaths`. Full vehicle numbers, phone numbers and email addresses are cut from the text, and the raw page holds only the cleaned fields.
- **Any public page** (`sources/webpage.py`, name `web`): robots and address checks on every redirect, one second read if a page comes back without reviews, then an error. Amazon, Flipkart and IMDb are refused without a request, because their terms bar collection. Reads the linked page only and says so in `Page.note`.
- **Files** (`extract/files.py`): `read_file(filename, data) -> (Found, list[RawReview])` for CSV, TSV, JSON and JSON Lines. Columns are matched by name, unknown columns (such as an email) are dropped. Text alone is enough in a file. The product id is a hash of the content, because two products can both come as `reviews.csv`; ask the user for a product name and put it over `found.name`.
- **Markup rules** (`extract/markup.py`): Amazon, Flipkart, IMDb, for captured pages only. Every page of one product gives one subject id.
- **Extension** (`extension/`): one button, options for address and token. Permissions: `activeTab`, `scripting`, `storage`, and `http://127.0.0.1:8000/*`. Another local port is asked for when it is saved. Addresses other than this computer are refused. Scripts, pictures and form fields are left out of the copy it sends. Load it from `chrome://extensions`, Developer mode, Load unpacked.

## Checked

`../.venv/Scripts/python -m pytest tests/test_safety.py -q`: 61 passed.

Live, through `safety.fetch`:

| Request | Result |
|---|---|
| `https://example.com/` | 200, 577 bytes |
| `http://localhost/`, `http://169.254.169.254/latest/meta-data/` | Refused: "is not a public address" |
| `https://example.com/` with the connection pinned to GitHub's address | `CERTIFICATE_VERIFY_FAILED: Hostname mismatch`, so the certificate is checked against the name, not the address |

`tests/test_extract.py -q`: 73 passed, including the file and markup rules.

The four whole saved pages (not the cut-down fixtures):

| Page | Reviews | Rated | Dated | Accounts |
|---|---|---|---|---|
| Metacritic film | 50 | 50 | 50 | 50 |
| Metacritic game | 50 | 50 | 50 | 50 |
| Walmart | 10 | 10 | 10 | 10 |
| Goodreads | 30 | 29 (one gave no stars) | 30 | 30 |
| Rotten Tomatoes, Capterra block page | refused: "No reviews were found in the page." | | | |

`tests/test_vehicles.py -q`: 29 passed.

Live, through `Vehicles` (2022 Tesla Model 3): search 2.3 s, one match; 783 complaints in 5.0 s, filed 2021-12-04 to 2026-12-08; 58 crash, 4 fire, 49 injuries, 1 death; none without text or date. One vehicle number was found in the text and removed, and none was left. "2022/TESLA/CYBERTRUCK" was refused: "NHTSA lists no complaints for a 2022 TESLA CYBERTRUCK."

`tests/test_webpage.py -q`: 21 passed.

Live, through `WebPage`:

| Link | Result |
|---|---|
| `metacritic.com/movie/dune-part-two/user-reviews/` | 50 reviews in 7.9 s (one robots and one page request), 50 rated, mean 0.756, 50 accounts, 2025-01-01 to 2026-12-07 |
| `trustpilot.com/review/www.apple.com` | Refused by `robots.txt` |
| `amazon.in/product-reviews/...` | Refused, no request made |
| `127.0.0.1:8000`, `127.0.0.1`, `localhost` | Refused |

Hostile pages of up to 8 MB through `extract_capture`, on this laptop while it was busy:

| Page | Time | Result |
|---|---|---|
| 1.6 million nested `<div>` | 70 s | "No reviews were found" |
| 8 million `<` | 9 s | "No reviews were found" |
| 100,000 JSON scripts | 10 s | "No reviews were found" |
| 90,000 reviews with markup | 23 s | All read |
| Nuxt list of 400,000 entries in loops | 4 s | "No reviews were found" |
| Score of 3 million digits | Hung at first. Scores and dates are now cut to 200 characters: 0.7 s | Fixed, tested |

## Integration needed

None of this is wired in yet. The exact changes, by file:

**`sources/registry.py`**: register in this order. `WebPage` must be last, because it matches any http link.

```python
from saturn.sources.steam import Steam
from saturn.sources.vehicles import Vehicles
from saturn.sources.webpage import Sent, WebPage

SOURCES: dict[str, Source] = {
    source.name: source
    for source in [
        Steam(),
        Vehicles(),
        Sent("capture", "Captured page"),
        Sent("file", "Uploaded file"),
        WebPage(),
    ]
}
```

`Sent` never matches or searches. It is there because `subject_view` reads `SOURCES[subject.source].label`, which would fail for a captured product.

**`sources/base.py`**: add `kind: str  # "reviews" or "complaints"` to `Source`. `Steam` needs `kind = "reviews"`. Mine all have it.

**`api/main.py`**

- `start`: set `kind=source.kind` on the subject.
- `search`: one slow or failing source must not hide the others. Catch `SourceError` per source, and raise 502 only if every source failed. `Vehicles.search` makes no request unless the query starts with a year and a make.
- `POST /api/captures`: see Capture below.

**Files**: if an upload endpoint is added, `from saturn.extract.files import read_file`, subject `source="file"`, then the same steps as a capture.

**Capture**: `from saturn.sources.webpage import extract_capture`; `extract_capture(html, url) -> (Found, list[RawReview])`. It raises `SourceError` with a message for the user when there are no reviews; answer 422 with it as `detail`. Upsert the subject with `source="capture"` and `external_id=found.external_id`, call `pipeline.save(session, subject.id, reviews)`, then start a run that only analyses. Do not store or log the HTML.

The extension expects this of `POST /api/captures`:

- Request: JSON `{"url": str, "html": str}`, header `X-Saturn-Token`. Refuse a body over 8 MB (`Content-Length` first, then while reading) with 413, and a wrong token with 401 (compare with `hmac.compare_digest`).
- Success: JSON with at least `found` (reviews in the page), `added` (new ones) and `name` (the product).
- Failure: JSON `{"detail": "a sentence for the user"}`.
- Make it a plain `def` endpoint, so a slow page does not hold up the event loop.

**`config.py`, `dev.py`, `.env.example`**: a setting `capture_token: str`, filled with `secrets.token_urlsafe(24)` by `dev.py` like the other secrets. The options page calls it `CAPTURE_TOKEN`. With no token set, the endpoint should refuse everything.

## Known gaps

- **Amazon, Flipkart and IMDb rules are untested on real pages.** The fixtures are hand-made from memory, so they prove the rules run, not that the sites look like that. Flipkart's class names change often and are the likeliest to fail. Each needs one page saved by the user.
- A page built to be slow can hold a worker for about a minute (first row of the table above). Only the user can send a page, and only with the token, so I left it.
- Ambiguous dates stay empty, so some captures will show reviews without a date, mainly Flipkart's "8 months ago".

- The `nhtsa.gov/vehicle/...` link shown to users could not be checked: the site answers our honest bot with 403. Open one in a browser before relying on it. Data comes from `api.nhtsa.gov`, which is not affected.
- NHTSA counts are as filed. Several complaints can describe one event.

- `safety.fetch` limits each read to 15 s and the whole body to 60 s, but a server that drips its headers is only limited by the 15 s read timeout.
