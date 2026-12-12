import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from saturn.extract.embedded import find
from saturn.extract.files import read_file
from saturn.extract.values import Scale, read_date, to_text
from saturn.scraping.fetcher import SourceError
from saturn.sources.webpage import extract_capture

PAGES = Path(__file__).parent / "pages"
INVENTED = ["quiet_lantern", "MapleHarbor7", "tofu.pilot", "Orrin Vale", "Bexley R", "nine_kites"]


def saved(name: str) -> str:
    return (PAGES / name).read_text(encoding="utf8")


def page(*blobs, kind="application/json", head="") -> str:
    scripts = "".join(f'<script type="{kind}">{json.dumps(b)}</script>' for b in blobs)
    return f"<html><head>{head}</head><body>{scripts}</body></html>"


def reviews_of(html: str, url="https://shop.test/item/1"):
    return extract_capture(html, url)[1]


# Saved pages


@pytest.mark.parametrize(
    ("file", "url", "name", "ratings"),
    [
        (
            "metacritic_movie.html",
            "https://www.metacritic.com/movie/dune-part-two/user-reviews/",
            "Dune: Part Two",
            [0.5, 0.9, 0.8, 0.0],
        ),
        (
            "metacritic_game.html",
            "https://www.metacritic.com/game/elden-ring/user-reviews/?platform=pc",
            "Elden Ring PC",
            [0.5, 0.9, 0.9, 0.0],
        ),
        (
            "walmart.html",
            "https://www.walmart.com/reviews/product/5689919121",
            "Apple AirPods Pro 2 In-Ear Headphones with USB-C Charging Case, White",
            [1.0, 1.0, 1.0, 1.0],
        ),
        (
            "goodreads.html",
            "https://www.goodreads.com/book/show/44767458-dune",
            "Dune (Dune, #1)",
            None,
        ),
    ],
)
def test_saved_pages_are_read_without_site_rules(file, url, name, ratings):
    found, reviews = extract_capture(saved(file), url)
    assert found.name == name
    assert len(reviews) >= 4
    assert all(r.body and r.external_id and r.author_hash and r.written_at for r in reviews)
    if ratings:
        assert [r.rating for r in reviews] == ratings
    kept = json.dumps([(r.external_id, r.body, r.author_hash, r.title, r.meta) for r in reviews])
    assert not [n for n in INVENTED if n in kept]


def test_metacritic_details():
    first = reviews_of(saved("metacritic_movie.html"), "https://www.metacritic.com/movie/dune-part-two/")[0]
    assert first.external_id == "0cec4e48-a689-40de-86d7-8328ef01b182"
    assert first.body.startswith("Good film, bad Dune.")
    assert first.written_at == datetime(2026, 12, 7, tzinfo=UTC)


def test_walmart_details():
    first = reviews_of(saved("walmart.html"), "https://www.walmart.com/reviews/product/5689919121")[0]
    assert (first.external_id, first.title) == ("386200357", "Air Pods Pro Soft Foam Earbuds")
    assert first.written_at == datetime(2025, 5, 21, tzinfo=UTC)
    assert first.language == "english"


def test_goodreads_follows_links_and_reads_markup():
    reviews = reviews_of(saved("goodreads.html"), "https://www.goodreads.com/book/show/44767458-dune")
    assert len({r.author_hash for r in reviews}) == len(reviews)
    assert all("<" not in r.body for r in reviews)
    assert any(r.written_at.year == 2011 for r in reviews)  # createdAt, not updatedAt
    assert [r.rating for r in reviews].count(None) == 1  # 0 stars there means "not rated"


# Choosing and reading


def test_json_ld_reviews_use_the_scale_they_state():
    html = page(
        {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "Product",
                    "name": "Kettle",
                    "aggregateRating": {"ratingValue": 3, "reviewCount": 2},
                    "review": [
                        {
                            "@type": "Review",
                            "name": "Fine",
                            "reviewBody": "Boils &amp; pours",
                            "author": {"@type": "Person", "name": "Orrin Vale"},
                            "datePublished": "2026-01-02",
                            "reviewRating": {"ratingValue": "4", "bestRating": "4", "worstRating": "0"},
                        },
                        {
                            "@type": "Review",
                            "description": "Leaks",
                            "author": [{"name": "Bexley R"}],
                            "reviewRating": {"ratingValue": 1, "bestRating": 5, "worstRating": 1},
                        },
                    ],
                }
            ],
        },
        kind="application/ld+json",
    )
    found, (good, bad) = extract_capture(html, "https://shop.test/kettle")
    assert found.name == "Kettle"
    assert (good.body, good.title, good.rating, bad.rating) == ("Boils & pours", "Fine", 1.0, 0.0)
    assert good.meta["rating_scale"] == "given"


def test_single_json_ld_review_and_one_script_per_review():
    one = {"@type": "Product", "review": {"reviewBody": "Only one", "reviewRating": {"ratingValue": 5}}}
    assert [r.body for r in reviews_of(page(one, kind="application/ld+json"))] == ["Only one"]
    many = [
        {"@type": "Review", "reviewBody": f"Text {n}", "reviewRating": {"ratingValue": 4}} for n in range(3)
    ]
    assert len(reviews_of(page(*many, kind="application/ld+json"))) == 3


def test_rated_reviews_win_over_a_longer_list_of_comments():
    html = page(
        {
            "comments": [{"text": f"comment {n}", "date": "2026-01-01"} for n in range(9)],
            "reviews": [{"text": f"review {n}", "score": n} for n in range(1, 4)],
        }
    )
    assert [r.body for r in reviews_of(html)] == ["review 1", "review 2", "review 3"]


def test_graphql_edges_are_opened():
    html = page({"edges": [{"node": {"id": f"r-{n}", "body": f"review {n}", "stars": 5}} for n in range(3)]})
    assert [r.external_id for r in reviews_of(html)] == ["r-0", "r-1", "r-2"]


def test_looping_nuxt_data_ends():
    blob = [{"a": 1, "list": 2}, {"back": 0}, [3], {"quote": 4, "score": 5, "self": 3}, "Round we go", 7]
    html = f'<script id="__NUXT_DATA__" type="application/json">{json.dumps(blob)}</script>'
    assert [r.body for r in reviews_of(html)] == ["Round we go"]


def test_very_deep_or_broken_json_is_skipped():
    deep = "[" * 200_000 + "]" * 200_000
    html = page({"reviews": [{"text": "fine", "rating": 4}]}) + "".join(
        f'<script type="application/json">{t}</script>' for t in (deep, "{oops", "")
    )
    assert [r.body for r in reviews_of(html)] == ["fine"]


@pytest.mark.parametrize("html", ["", "<html></html>", page({"items": [{"title": "x", "price": 3}]})])
def test_no_reviews_is_an_error(html):
    with pytest.raises(SourceError, match="No reviews were found"):
        extract_capture(html, "https://shop.test/item")


def test_scores_that_are_votes_are_not_ratings():
    html = page(
        {"c": [{"text": "a", "score": 4211, "date": "2026-01-01"}, {"text": "b", "score": 3, "date": 0}]}
    )
    assert [r.rating for r in reviews_of(html)] == [None, None]


@pytest.mark.parametrize(
    ("ratings", "scale"),
    [
        ([1, 3, 5], Scale(1, 5, "inferred")),
        ([0.5, 4], Scale(0.5, 5, "inferred")),
        ([2, 8], Scale(0, 10, "inferred")),
        ([40, 90], Scale(0, 100, "inferred")),
        ([101], None),
        ([-1, 4], None),
    ],
)
def test_inferred_scale(ratings, scale):
    assert Scale.infer(ratings) == scale


def test_a_bombed_game_is_not_read_on_a_five_point_scale():
    html = page({"reviews": [{"quote": f"bad {n}", "score": n} for n in (0, 4)]})
    assert [r.rating for r in reviews_of(html, "https://www.metacritic.com/game/x/user-reviews/")] == [
        0.0,
        0.4,
    ]


# Accounts


def test_accounts_known_by_name_only_are_not_linked_across_products():
    html = page({"r": [{"text": "a", "rating": 5, "author": "Orrin Vale"}]})
    one, two = (reviews_of(html, f"https://shop.test/item/{n}")[0].author_hash for n in (1, 2))
    assert one and two and one != two


def test_account_ids_are_linked_across_products():
    html = page({"r": [{"text": "a", "rating": 5, "author": {"id": 77, "name": "Orrin Vale"}}]})
    one, two = (reviews_of(html, f"https://shop.test/item/{n}")[0].author_hash for n in (1, 2))
    assert one == two


def test_shared_names_are_not_treated_as_one_account():
    rows = [
        {"text": f"t{n}", "rating": 5, "author": name}
        for n, name in enumerate(["Sam", "Sam", "Amazon Customer"])
    ]
    assert [r.author_hash for r in reviews_of(page({"r": rows}))] == [None, None, None]


def test_numbered_ids_do_not_collide_between_pages():
    """A list numbered 1, 2, 3 on every page would overwrite page one with page two."""
    first, second = (
        {
            r.external_id
            for r in reviews_of(page({"r": [{"id": n, "text": f"{p} {n}", "rating": 5} for n in (1, 2)]}))
        }
        for p in "ab"
    )
    assert not first & second


def test_repeated_capture_gives_the_same_ids_and_paging_gives_the_same_product():
    html = page({"r": [{"text": "a", "rating": 5}]})
    one = extract_capture(html, "https://shop.test/item?id=9&page=1&utm_source=x#top")
    two = extract_capture(html, "https://shop.test/item?page=2&id=9")
    assert one[0].external_id == two[0].external_id == "https://shop.test/item?id=9"
    assert one[1][0].external_id == two[1][0].external_id


def test_canonical_link_is_used_only_for_the_same_site():
    html = page({"r": [{"text": "a", "rating": 5}]}, head='<link rel="canonical" href="{}">')
    same = extract_capture(html.replace("{}", "/product/9"), "https://shop.test/x?session=1")
    other = extract_capture(html.replace("{}", "https://evil.test/9"), "https://shop.test/x")
    assert (same[0].external_id, other[0].external_id) == (
        "https://shop.test/product/9",
        "https://shop.test/x",
    )


# Values


@pytest.mark.parametrize(
    ("given", "text"),
    [
        ("To convince <b>YOU</b> now.<br><br>Really", "To convince YOU now.\n\nReally"),
        ("<p>One</p><p>Two</p><script>alert(1)</script>", "One\nTwo"),
        ("fps < 30 and I <3 it > all", "fps < 30 and I <3 it > all"),
        ("Tom &amp; Jerry&#39;s", "Tom & Jerry's"),
        ("bad\x00 \ud83d half", "bad half"),
    ],
)
def test_to_text(given, text):
    assert to_text(given) == text


@pytest.mark.parametrize(
    ("value", "day_first", "expected"),
    [
        ("2026-12-07", None, "2026-12-07"),
        ("2026-12-07T23:30:00-05:00", None, "2026-12-08"),
        (1300860593000, None, "2011-03-23"),
        ("1300860593", None, "2011-03-23"),
        ("5/21/2025", None, "2025-05-21"),
        ("21/5/2025", None, "2025-05-21"),
        ("5/6/2025", False, "2025-05-06"),
        ("5/6/2025", True, "2025-06-05"),
        ("5/6/2025", None, None),
        ("Reviewed in India on 21 May 2025", None, "2025-05-21"),
        ("Reviewed in the United States on May 3, 2025", None, "2025-05-03"),
        ("Oct, 2023", None, None),
        ("3 months ago", None, None),
        ("31/31/2025", None, None),
        ("2099-01-01", None, None),
        (0, None, None),
        (True, None, None),
        (float("inf"), None, None),
        ("９９９９９９９９９９９９９９９９９９", None, None),
    ],
)
def test_read_date(value, day_first, expected):
    read = read_date(value, day_first)
    assert (read and read.date().isoformat()) == expected
    assert read is None or read.tzinfo


def test_day_order_is_learnt_from_the_other_reviews():
    rows = [{"text": "a", "rating": 5, "date": "5/6/2025"}, {"text": "b", "rating": 5, "date": "25/6/2025"}]
    assert [r.written_at.month for r in reviews_of(page({"r": rows}))] == [6, 6]


def test_a_huge_score_or_date_does_not_stall():
    html = page({"r": [{"text": "a", "rating": "9" * 2_000_000, "date": "1 " * 1_000_000}]})
    started = time.monotonic()
    assert [(r.rating, r.written_at) for r in reviews_of(html)] == [(None, None)]
    assert time.monotonic() - started < 10


def test_find_reports_nothing_on_plain_data():
    assert find([{"a": [1, 2, "three"]}, None, 4]) == []


# Markup rules. The pages are hand-made, so these prove the rules run, not that the sites look like this.


def test_amazon_rules():
    found, (good, bad) = extract_capture(
        saved("amazon.html"),
        "https://www.amazon.in/product-reviews/B0TESTKTL1/ref=x?pageNumber=2&sortBy=recent",
    )
    assert (found.name, found.external_id) == ("Steel Kettle 1.5 L", "https://www.amazon.in/dp/B0TESTKTL1")
    assert (good.external_id, good.title, good.rating) == ("R1TESTAAAAAAA", "Boils fast", 0.75)
    assert good.body == "Boils a litre in three minutes.\nLid is stiff."
    assert good.written_at == datetime(2025, 5, 21, tzinfo=UTC)
    assert good.meta["bought_on_platform"] and good.meta["helpful_votes"] == 1204
    assert (bad.rating, bad.body, bad.meta["helpful_votes"]) == (0.0, "Water on the counter after a week.", 1)
    assert good.author_hash and bad.author_hash and good.author_hash != bad.author_hash
    assert "Realname" not in json.dumps([found.__dict__, good.meta, bad.meta])


def test_flipkart_rules():
    found, (good, bad) = extract_capture(
        saved("flipkart.html"),
        "https://www.flipkart.com/steel-kettle/product-reviews/itmtest1?pid=KTLTEST&page=3",
    )
    assert found.url == "https://www.flipkart.com/steel-kettle/product-reviews/itmtest1?pid=KTLTEST"
    assert (found.name, found.external_id) == ("Steel Kettle", "https://www.flipkart.com/product/KTLTEST")
    assert (good.title, good.body, good.rating) == ("Worth every rupee", "Good kettle, quick delivery.", 1.0)
    assert (good.written_at.date().isoformat(), bad.written_at) == ("2025-05-21", None)
    assert good.author_hash and bad.author_hash is None


def test_imdb_rules():
    found, (rated, unrated) = extract_capture(
        saved("imdb.html"), "https://www.imdb.com/title/tt0000001/reviews/?ref_=x"
    )
    assert (found.name, found.external_id) == (
        "The Long Ferry (2024)",
        "https://www.imdb.com/title/tt0000001/",
    )
    assert (rated.external_id, rated.title, rated.body) == (
        "rw1000001",
        "Slow but lovely",
        "A quiet film.\n\nThe sound is superb.",
    )
    assert (round(rated.rating, 3), unrated.rating) == (0.778, None)  # 8 on a scale from 1 to 10


# Files


def test_csv_with_everyday_headings():
    data = (
        "Review Text;Stars;Review Date;User Name;Email\n"
        "Great;5;21/05/2025;Orrin;o@mail.test\n"
        "Bad;1;02/06/2025;Bex;b@mail.test\n"
    )
    found, reviews = read_file("my reviews.csv", data.encode("utf-8-sig"))
    assert found.name == "my reviews"
    assert [(r.body, r.rating) for r in reviews] == [("Great", 1.0), ("Bad", 0.0)]
    assert reviews[1].written_at == datetime(2025, 6, 2, tzinfo=UTC)
    assert not any(s in repr(reviews) for s in ("Orrin", "mail.test"))


def test_csv_with_only_text_and_old_windows_encoding():
    _, reviews = read_file("a.csv", 'review\n"Très bon, merci"\n\n"Line one\nline two"\n'.encode("cp1252"))
    assert [r.body for r in reviews] == ["Très bon, merci", "Line one\nline two"]


@pytest.mark.parametrize(
    "data",
    [
        '[{"text": "one", "rating": 5}, {"text": "two", "rating": 1}]',
        '{"product": {"reviews": [{"text": "one", "rating": 5}, {"text": "two", "rating": 1}]}}',
        '{"text": "one", "rating": 5}\n{"text": "two", "rating": 1}\n',
        '[{"text": "one"}, {"text": "two"}]',
    ],
)
def test_json_shapes(data):
    assert [r.body for r in read_file("a.json", data.encode())[1]] == ["one", "two"]


def test_same_file_is_the_same_product_and_another_file_is_not():
    one, again, other = (read_file("reviews.csv", f"text\n{t}\n".encode())[0].external_id for t in "aab")
    assert one == again != other


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("a.csv", b"", "empty"),
        ("a.csv", b"price,size\n3,4\n", "price, size"),
        ("a.csv", b"text,stars\n", "No reviews"),
        ("a.json", b"{oops", "not valid JSON"),
        ("a.json", b'{"a": 1}', "No reviews"),
        ("a.xlsx", b"PK\x03\x04", "CSV or JSON"),
    ],
)
def test_bad_files_say_why(name, data, message):
    with pytest.raises(SourceError, match=message):
        read_file(name, data)
