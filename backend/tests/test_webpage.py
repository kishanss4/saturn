import json
from pathlib import Path

import httpx
import pytest
import respx

from saturn.scraping import robots, safety
from saturn.scraping.fetcher import SourceError
from saturn.sources.webpage import Sent, WebPage

PUBLIC = "93.184.215.14"
PAGES = Path(__file__).parent / "pages"
LINK = "https://shop.test/item"
HTML = (PAGES / "walmart.html").read_text(encoding="utf8")


@pytest.fixture(autouse=True)
def site(monkeypatch):
    monkeypatch.setattr(safety, "_sleep", lambda _: None)
    monkeypatch.setattr(safety, "_resolve", lambda host, port: [PUBLIC])
    robots.forget()
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"https://{PUBLIC}/robots.txt", name="robots").mock(return_value=httpx.Response(404))
        mock.get(f"https://{PUBLIC}/item", name="item").mock(return_value=html(HTML))
        yield mock


def html(text):
    return httpx.Response(200, html=text)


def web():
    return WebPage(sleep=lambda _: None)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("https://Shop.test", "https://shop.test/"),
        (" https://shop.test/Item?b=2&utm_source=x&a=1&page=3#top ", "https://shop.test/Item?a=1&b=2"),
        ("portal 2", None),
        ("2022 Tesla Model 3", None),
        ("ftp://shop.test/", None),
        ("https://", None),
        ("https://[bad/", None),
        ("javascript:alert(1)//https://shop.test/", None),
    ],
)
def test_match(query, expected):
    assert web().match(query) == expected


def test_page_becomes_reviews_and_no_reviewer_name_is_kept():
    found = web().lookup(None, LINK)
    (page,) = web().pages(None, LINK, 3)
    assert (found.external_id, found.url) == (LINK, LINK)
    assert found.name.startswith("Apple AirPods Pro 2")
    assert len(page.reviews) == len(json.loads(page.raw)) == 3
    assert "3 reviews" in page.note
    assert not any(name in page.raw for name in ("quiet_lantern", "MapleHarbor7", "0000abc0"))


def test_robots_refusal_stops_before_the_page(site):
    site["robots"].mock(return_value=httpx.Response(200, text="User-agent: *\nDisallow: /item"))
    with pytest.raises(SourceError, match="browser extension"):
        web().lookup(None, LINK)
    assert not site["item"].called


@pytest.mark.parametrize(
    "link",
    [
        "https://www.amazon.in/dp/B0TEST",
        "https://amazon.co.uk/x",
        "https://www.flipkart.com/a",
        "https://m.imdb.com/title/tt1/",
    ],
)
def test_sites_whose_terms_bar_it_are_never_requested(link, site):
    with pytest.raises(SourceError, match="browser extension"):
        web().lookup(None, link)
    assert not site.calls


def test_a_redirect_to_such_a_site_is_refused_too(site):
    site["item"].mock(return_value=httpx.Response(302, headers={"Location": "https://www.amazon.com/dp/B0"}))
    with pytest.raises(SourceError, match="amazon.com"):
        web().lookup(None, LINK)


def test_lookalike_hosts_are_ordinary_sites():
    assert web().lookup(None, "https://notamazon.com/item").name
    assert web().lookup(None, "https://amazon.com.shop.test/item").name


def test_empty_page_is_read_again_then_reported(site):
    site["item"].mock(side_effect=[html("<html></html>"), html(HTML)])
    assert web().lookup(None, LINK)
    site["item"].mock(side_effect=None, return_value=html("<html></html>"))
    with pytest.raises(SourceError, match="No reviews were found"):
        list(web().pages(None, LINK, 10))


def test_a_file_that_is_not_a_page_is_refused(site):
    site["item"].mock(
        return_value=httpx.Response(200, content=b"%PDF", headers={"Content-Type": "application/pdf"})
    )
    with pytest.raises(SourceError, match="not a web page"):
        web().lookup(None, LINK)


def test_page_in_another_encoding(site):
    text = '<script type="application/json">[{"text": "Très bon café", "rating": 5}]</script>'
    site["item"].mock(
        return_value=httpx.Response(
            200, content=text.encode("latin-1"), headers={"Content-Type": "text/html; charset=ISO-8859-1"}
        )
    )
    (page,) = web().pages(None, LINK, 10)
    assert page.reviews[0].body == "Très bon café"


def test_link_too_long_to_store():
    with pytest.raises(SourceError, match="too long"):
        web().lookup(None, LINK + "?a=" + "x" * 300)


def test_sent_products_are_never_fetched(site):
    sent = Sent("capture", "Captured page")
    assert sent.match(LINK) is None and sent.search(None, "x") == []
    with pytest.raises(SourceError, match="again"):
        list(sent.pages(None, LINK, 10))
