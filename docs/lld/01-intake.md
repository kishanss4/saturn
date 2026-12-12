# LLD 1: Intake

Get reviews in from official APIs, public pages, the user's own browser and files, all ending as the same `RawReview`.

## Parts

| Part | File | Job |
|---|---|---|
| Address safety | `scraping/safety.py` | Refuse non-public addresses and pin the connection to the checked one |
| Robots | `scraping/robots.py` | Fetch, cache for a day and obey `robots.txt` |
| Extractor | `extract/embedded.py` | Find review lists in JSON inside a page |
| Markup rules | `extract/markup.py` | Amazon, Flipkart and IMDb markup, for captured pages |
| File reader | `extract/files.py` | CSV and JSON |
| Sources | `sources/vehicles.py`, `sources/webpage.py` | NHTSA; any public page |
| Capture | `POST /api/captures`, `extension/` | Page sent by the user |

## Address safety

1. Scheme must be `http` or `https`, port 80 or 443, no username in the URL.
2. Resolve the host. Every returned address must be global (`ipaddress.is_global`), including IPv4 addresses wrapped in IPv6.
3. Connect to that checked address, keeping the host name for TLS and the `Host` header. A second lookup could return a different address.
4. Redirects are followed by hand, at most 5, repeating steps 1 to 3.
5. Stop reading at 8 MB.

## Finding reviews in a page

```
json blobs = JSON-LD + application/json scripts
Nuxt blobs are index-encoded, so decode the references first
for every list of objects in every blob:
    map keys by name:  text | rating | date | author | title | id
    keep the object if it has text and (rating or date)
pick the group with the most distinct texts
```

- Key names are matched against a short list (`reviewBody`, `reviewText`, `quote`, `body`, ...), not by site.
- Apollo-style stores keep objects in a dictionary with `__ref` links, so references are followed one level for author and rating.
- Ratings need a scale. Use `bestRating` when given, otherwise the smallest of 5, 10 or 100 that fits every rating in the group, and record that it was inferred.
- HTML inside a review is reduced to text.

If nothing is found, the run fails with "No reviews were found in the page", never "0 reviews".

## Vehicles

- Query: a year, make and model such as "2022 Tesla Model 3". Makes and models come from NHTSA's own lists for that year, so spelling is checked.
- A complaint is an account of a problem, not a rating. `rating` stays empty and the subject is marked `kind = complaints`, so the site hides positive share and says why.
- Kept: text, date filed, date of incident, components, crash, fire, injuries, deaths. Dropped: the partial vehicle number.

## Capture

- The extension adds one button. It sends the current page's HTML and address to the local SATURN, and only when pressed. It never pages or clicks.
- `POST /api/captures` needs `X-Saturn-Token`, from `.env`. Limit 8 MB.
- The HTML is parsed and dropped. Only reviews are stored, because the page may contain the sender's own name.
- Repeated captures of the same product add to the same subject.

## Data

`subjects.kind`: `reviews` or `complaints`. `subjects.source` gains `vehicles`, `web`, `capture`, `file`.

## Tests

- Saved pages from Metacritic (two), Walmart and Goodreads: reviews found with no site-specific code. The saved copies are cut down and reviewer names replaced.
- Amazon, Flipkart, IMDb: hand-made fixtures. These prove the rules run, not that the sites still look like that. They need a real page saved by the user.
- Address safety: loopback, private ranges, link-local metadata address, IPv6-wrapped, redirect to private, DNS answer that changes between check and connect.

**Accepted when** one real product from each of Steam, vehicles and a web page goes from link to dashboard, and every address-safety case is refused.
