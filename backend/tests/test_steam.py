import copy
import json

import httpx
import pytest
import respx

from saturn.scraping.fetcher import Fetcher, SourceError
from saturn.sources import registry
from saturn.sources.steam import REVIEWS, Steam, parse

REVIEW = {
    "recommendationid": "243601651",
    "author": {
        "steamid": "76561190000000001",
        "num_reviews": 4,
        "playtime_forever": 638,
        "playtime_at_review": 600,
    },
    "language": "english",
    "review": " Great puzzles. ",
    "timestamp_created": 1797038439,
    "timestamp_updated": 1797038439,
    "voted_up": True,
    "votes_up": 3,
    "steam_purchase": True,
    "received_for_free": False,
    "refunded": False,
}


def reply(ids: list[str], cursor: str = "next") -> dict:
    reviews = []
    for number in ids:
        review = copy.deepcopy(REVIEW)
        review["recommendationid"] = number
        reviews.append(review)
    return {"response": {"query_summary": {"num_reviews": len(ids)}, "reviews": reviews, "cursor": cursor}}


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("620", "620"),
        ("https://store.steampowered.com/app/620/Portal_2/", "620"),
        ("https://steamcommunity.com/app/620?x=1", "620"),
        ("portal 2", None),
        ("https://evil.example/app/620", None),
        ("https://store.steampowered.com.evil.example/app/620", None),
        ("²³", None),
    ],
)
def test_match(query, expected):
    found = registry.match(query)
    assert (found[1] if found else None) == expected


def test_parse_and_no_steam_id_survives():
    page = parse(reply(["1"]), "u")
    review = page.reviews[0]
    assert (review.body, review.rating, review.meta["minutes_at_review"]) == ("Great puzzles.", 1.0, 600)
    assert "76561190000000001" not in page.raw + json.dumps(review.meta) + review.author_hash


def test_unexpected_format_is_an_error_not_zero_reviews():
    with pytest.raises(SourceError):
        parse({"response": {}}, "u")


@respx.mock
def test_paging_stops_at_limit_and_on_repeated_cursor():
    route = respx.get(REVIEWS).mock(
        side_effect=[
            httpx.Response(200, json=reply(["1", "2"], "a")),
            httpx.Response(200, json=reply(["3"], "a")),
            httpx.Response(200, json=reply(["4"], "a")),
        ]
    )
    with Fetcher(min_interval=0) as fetcher:
        pages = list(Steam().pages(fetcher, "620", 100))
    assert [r.external_id for p in pages for r in p.reviews] == ["1", "2", "3"]
    assert route.call_count == 2


@respx.mock
def test_fetcher_retries_then_gives_up():
    respx.get("https://x.test/").mock(return_value=httpx.Response(503))
    waits = []
    with Fetcher(min_interval=0, sleep=waits.append) as fetcher, pytest.raises(SourceError, match="503"):
        fetcher.get("https://x.test/")
    assert len(waits) == 3


@respx.mock
def test_fetcher_does_not_retry_a_refusal():
    route = respx.get("https://x.test/").mock(return_value=httpx.Response(403))
    with Fetcher(min_interval=0) as fetcher, pytest.raises(SourceError, match="refused"):
        fetcher.get("https://x.test/")
    assert route.call_count == 1
