# Research: where reviews can come from

Checked 2026-12-12 by requesting each address with an honest bot name. `robots.txt` is a site's crawling preference, not its terms of use. Read a site's terms before any commercial use.

## Collected by SATURN

| Source | Covers | Result |
|---|---|---|
| Steam | Games | Official API, no key. Working in the app. |
| NHTSA complaints | Cars and other vehicles (US) | Official API, no key. 783 complaints for one car model, with crash, fire and injury flags. |
| NHTSA recalls | Vehicles (US) | Official API. 18 recalls for the same car. |
| CPSC recalls | Consumer products (US) | Official API, no key. Searchable by title and product name. It returned an empty list for a hazard search, so match on product text instead. |
| openFDA enforcement | Food, drug and device recalls (US) | Official API, CC0. |
| Metacritic | Films, games, TV | Allowed for a general crawler. The page carries its first 50 user reviews as embedded data. Deeper pages come from a private API, which we do not call. |
| Walmart, Goodreads book pages | Products, books | Allowed, and reviews are embedded in the page. First page only. |
| Any page with structured review data | Shops and review sites | Read from JSON-LD or embedded page data. `robots.txt` is checked each time. |

## Brought in by the user

These sites bar automated collection, or refused our honest bot. SATURN does not get around that.

| Site | Why not collected |
|---|---|
| Amazon | Terms reportedly bar robots and data mining, and full reviews reportedly need a sign-in. |
| Flipkart | `robots.txt` disallows its review pages. |
| IMDb | `robots.txt` disallows everything we tested, and its [conditions](https://m.imdb.com/conditions) bar robots and screen scraping without written consent. |
| Trustpilot, Yelp, Reddit | `robots.txt` disallows general crawlers. |
| Letterboxd, Capterra, Product Hunt, Tripadvisor | Our request was refused (403). |
| Rotten Tomatoes | The page loads its audience reviews with a script, so the served page has none. |

For these, the person reading the page sends what is already on their screen, using the browser extension, a saved page, or a CSV/JSON file. There is no automatic paging. The sites' terms still apply to that person, and the app says so.

Amazon also has a public research dataset, [Amazon Reviews 2023](https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023). It suits testing. Its licence is not yet confirmed, so nothing from it ships with SATURN.

## Not used

| Source | Why |
|---|---|
| CFPB bank complaints | The API answered 403 from here. |
| openFDA side-effect reports | Unverified and not evidence of cause. See the first research note. |

## One useful discovery

Metacritic, Walmart and Goodreads look nothing alike, but all three embed their reviews as JSON inside the page. A single extractor that looks for lists of objects with text, a score, a date and an author reads all three without site-specific code, and keeps working when a site changes its styling.
