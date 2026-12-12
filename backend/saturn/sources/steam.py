"""Steam, through Valve's keyless IUserReviewsService API."""

import json
import re
import time
from collections.abc import Iterator
from datetime import UTC, datetime

from saturn.scraping.fetcher import Fetcher, SourceError
from saturn.sources.base import Found, Page, RawReview, clean, hash_author

REVIEWS = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
DETAILS = "https://store.steampowered.com/api/appdetails"
SEARCH = "https://store.steampowered.com/api/storesearch/"
STORE_LINK = re.compile(r"^https?://(?:store\.steampowered|steamcommunity)\.com/app/(\d{1,10})(?:/|\?|#|$)")

RECENT = 1  # EUserReviewsAppReviewsFilter_Recent: the only order that pages to the end
ALL_PURCHASES = 1
PAGE_SIZE = 100
EMPTY_RETRIES = 3
STEAM_ID = re.compile(r"7656119\d{10}")
AUTHOR_FIELDS = ("num_reviews", "playtime_forever", "playtime_at_review")


class Steam:
    name = "steam"
    label = "Steam"
    continuous = True
    kind = "reviews"

    def __init__(self, sleep=time.sleep):
        self._sleep = sleep

    def match(self, query: str) -> str | None:
        query = query.strip()
        if query.isascii() and query.isdigit() and len(query) <= 10:
            return query
        found = STORE_LINK.match(query)
        return found.group(1) if found else None

    def lookup(self, fetcher: Fetcher, external_id: str) -> Found:
        payload = fetcher.get(DETAILS, {"appids": external_id, "filters": "basic"}).json()
        entry = (payload or {}).get(external_id) or {}
        if not entry.get("success"):
            raise SourceError(f"Steam has no public store page for app {external_id}.")
        data = entry["data"]
        return Found(
            external_id=external_id,
            name=data["name"],
            url=f"https://store.steampowered.com/app/{external_id}/",
            image_url=data.get("header_image"),
        )

    def search(self, fetcher: Fetcher, query: str) -> list[Found]:
        payload = fetcher.get(SEARCH, {"term": query, "cc": "us", "l": "en"}).json()
        return [
            Found(
                external_id=str(item["id"]),
                name=item["name"],
                url=f"https://store.steampowered.com/app/{item['id']}/",
                image_url=item.get("tiny_image"),
            )
            for item in payload.get("items", [])
            if item.get("type") == "app"
        ]

    def pages(self, fetcher: Fetcher, external_id: str, limit: int) -> Iterator[Page]:
        cursor, seen, remaining, empty, available = "*", set(), limit, 0, limit
        while remaining > 0:
            request = {
                "appid": int(external_id),
                "filter": RECENT,
                "languages": ["all"],
                "purchase_type": ALL_PURCHASES,
                # Off-topic periods are Valve's name for review bombs. We want to see them.
                "filter_offtopic_activity": False,
                "num_per_page": min(PAGE_SIZE, remaining),
                "cursor": cursor,
            }
            response = fetcher.get(REVIEWS, {"input_json": json.dumps(request)})
            page = parse(response.json(), url=f"{REVIEWS}?appid={external_id}&cursor={cursor}")
            available = min(available, sum(page.totals.values()) or available)
            if not page.reviews:
                collected = limit - remaining
                if collected >= available * 0.95:
                    return
                # Steam sometimes answers with nothing although more reviews exist.
                empty += 1
                if empty <= EMPTY_RETRIES:
                    self._sleep(2.0**empty)
                    continue
                if not collected:
                    raise SourceError(
                        "Steam says this product has reviews but did not send any. Try again later."
                    )
                page.note = f"Steam stopped after {collected:,} of {available:,} reviews."
                yield page
                return
            empty = 0
            yield page
            remaining -= len(page.reviews)
            seen.add(cursor)
            cursor = json.loads(page.raw).get("cursor") or ""
            if not cursor or cursor in seen:
                return


def parse(payload: dict, url: str) -> Page:
    body = payload.get("response")
    if not isinstance(body, dict) or "query_summary" not in body:
        raise SourceError("Steam returned a reply in an unexpected format.")
    reviews = []
    for item in body.get("reviews", []):
        steam_id = item.get("author", {}).get("steamid")
        author = {name: item.get("author", {}).get(name) for name in AUTHOR_FIELDS}
        author_hash = author["hash"] = hash_author("steam", steam_id) if steam_id else None
        item["author"] = author
        item["review"] = STEAM_ID.sub("[Steam ID removed]", clean(item.get("review", "")))
        reviews.append(
            RawReview(
                external_id=str(item["recommendationid"]),
                body=item["review"].strip(),
                author_hash=author_hash,
                rating=1.0 if item["voted_up"] else 0.0,
                language=item.get("language"),
                written_at=datetime.fromtimestamp(item["timestamp_created"], UTC),
                meta={
                    "author_reviews": author.get("num_reviews"),
                    "minutes_at_review": author.get("playtime_at_review"),
                    "minutes_total": author.get("playtime_forever"),
                    "bought_on_platform": item.get("steam_purchase"),
                    "received_free": item.get("received_for_free"),
                    "refunded": item.get("refunded"),
                    "helpful_votes": item.get("votes_up"),
                },
            )
        )
    summary = body["query_summary"]
    totals = {}
    if summary.get("total_reviews"):
        totals = {"positive": summary["total_positive"], "negative": summary["total_negative"]}
    # `body` now holds hashes in place of Steam ids, so it is safe to archive.
    return Page(url=url, raw=json.dumps(body, ensure_ascii=False), reviews=reviews, totals=totals)
