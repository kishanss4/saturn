"""Any public page that carries its reviews as data, and pages the user sends from their browser."""

import json
import re
import time
from collections.abc import Iterator
from dataclasses import asdict
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from saturn.extract import embedded, markup
from saturn.extract.candidates import to_reviews
from saturn.extract.values import Scale, read_number, to_text
from saturn.scraping import robots
from saturn.scraping.fetcher import Fetcher, SourceError
from saturn.scraping.safety import fetch
from saturn.sources.base import Found, Page, RawReview, clean

NOTHING = "No reviews were found in the page."
# Their terms bar automated collection whatever robots.txt says. See docs/research/02-sources.md.
SENT_BY_USER = re.compile(r"(?:^|\.)(?:amazon\.[a-z.]{2,6}|flipkart\.com|imdb\.com)$")
# Parts of a link that pick a view of the product, not the product.
VIEW = re.compile(
    r"page|page_?num(?:ber)?|sort.*|filter.*|offset|ref_?|utm_.*|gclid|fbclid|tag|session.*|sid|th|psc", re.I
)
WORDS_AROUND_NAME = re.compile(
    r"^(?:customer |user |audience )?reviews (?:for|of):? |"
    r"\s*[|:-]?\s*(?:customer|user|audience|ratings (?:&|and)) reviews\b.*$|\s+reviews:.*$| \| [^|]*$",
    re.I,
)
MAX_LINK = 255  # the size of subjects.external_id


def extract_capture(
    html: str | bytes, url: str, encoding: str | None = None
) -> tuple[Found, list[RawReview]]:
    """The product and the reviews in a page. The page itself is dropped: it may name its sender."""
    if isinstance(html, str):
        html = clean(html)
    soup = BeautifulSoup(html, "lxml", from_encoding=encoding)
    data = embedded.blobs(soup)
    link = _product_link(soup, url)
    host = urlsplit(link).hostname or ""
    candidates = markup.read(soup, host) or embedded.find(data)
    facts = _product_facts(data[0])
    reviews = to_reviews(
        candidates,
        site=_site(link),
        product=link,
        stated=facts.get("scale"),
        language=str(soup.html.get("lang", "")) if soup.html else "",
    )
    if not reviews:
        raise SourceError(NOTHING)
    image = urljoin(link, _head(soup, "og:image") or "")
    return (
        Found(
            external_id=link,
            name=markup.product_name(soup, host) or facts.get("name") or _page_name(soup) or _site(link),
            url=tidy(url),
            image_url=image if image.startswith("https://") and image != link else None,
        ),
        reviews,
    )


class WebPage:
    name = "web"
    label = "Web page"
    kind = "reviews"
    continuous = False

    def __init__(self, sleep=time.sleep):
        self._sleep = sleep

    def match(self, query: str) -> str | None:
        query = query.strip()
        if not re.fullmatch(r"https?://[^\s/]\S*", query, re.I):
            return None
        try:
            return tidy(query)
        except ValueError:
            return None

    def lookup(self, fetcher: Fetcher, external_id: str) -> Found:
        if len(external_id) > MAX_LINK:
            raise SourceError("That link is too long. Try the product's plain address.")
        found, _ = self._read(external_id)
        found.external_id = found.url = external_id
        return found

    def search(self, fetcher: Fetcher, query: str) -> list[Found]:
        return []

    def pages(self, fetcher: Fetcher, external_id: str, limit: int) -> Iterator[Page]:
        _, reviews = self._read(external_id)
        reviews = reviews[:limit]
        # Only what was extracted is kept, with reviewer ids already hashed.
        raw = json.dumps([asdict(r) for r in reviews], ensure_ascii=False, default=str)
        note = f"Only the {len(reviews)} reviews on the linked page were read. The site may have more."
        yield Page(url=external_id, raw=raw, reviews=reviews, note=note)

    def _read(self, url: str, tries: int = 2) -> tuple[Found, list[RawReview]]:
        for attempt in range(tries):
            page = fetch(url, before=_may_collect)
            if page.type and "html" not in page.type.lower():
                raise SourceError("That link is not a web page.")
            charset = re.search(r"charset=[\"']?([\w-]+)", page.type, re.I)
            try:
                return extract_capture(page.body, page.url, charset and charset[1])
            except SourceError:
                # A page can come back half empty, so one empty read proves nothing.
                if attempt + 1 == tries:
                    raise
                self._sleep(2)
        raise AssertionError("unreachable")


class Sent:
    """Reviews the user sent us. There is nothing to fetch, so it is only a name for the site to show."""

    kind = "reviews"
    continuous = False

    def __init__(self, name: str, label: str):
        self.name, self.label = name, label

    def match(self, query: str) -> str | None:
        return None

    def lookup(self, fetcher: Fetcher, external_id: str) -> Found:
        raise SourceError("This product was sent by you. Send the page or file again to update it.")

    def search(self, fetcher: Fetcher, query: str) -> list[Found]:
        return []

    def pages(self, fetcher: Fetcher, external_id: str, limit: int) -> Iterator[Page]:
        raise SourceError("This product was sent by you. Send the page or file again to update it.")


def tidy(url: str) -> str:
    """The link without its fragment, tracking and page number, so each product has one link."""
    parts = urlsplit(clean(url))
    kept = sorted((k, v) for k, v in parse_qsl(parts.query) if not VIEW.fullmatch(k))
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", urlencode(kept), ""))


def _may_collect(url: str) -> float:
    host = urlsplit(url).hostname or ""
    if SENT_BY_USER.search(host):
        raise SourceError(
            f"{host} does not allow automated collection. "
            "Open the page yourself and send it with the browser extension, or upload a file."
        )
    return robots.check(url)


def _site(url: str) -> str:
    return re.sub(r"^(?:www|m)\.", "", urlsplit(url).hostname or "")


def _product_link(soup: BeautifulSoup, url: str) -> str:
    try:
        if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
            raise ValueError
        link = tidy(url)
    except ValueError as error:
        raise SourceError("The page has no web address.") from error
    if known := markup.product_link(url):
        return known
    tag = soup.find("link", rel="canonical", href=True)
    try:
        canonical = tidy(urljoin(link, tag["href"])) if tag else link
    except ValueError:
        return link
    same_site = canonical.startswith(("http://", "https://")) and _site(canonical) == _site(link)
    best = canonical if same_site and urlsplit(canonical).path != "/" else link
    if len(best) > MAX_LINK:
        best = best.split("?")[0][:MAX_LINK]
    return best


def _product_facts(linked: list) -> dict:
    """Name and rating scale from the page's JSON-LD, when it describes what is being rated."""
    for item in embedded.walk(linked):
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        total = item.get("aggregateRating")
        if not total and not item.get("review"):
            continue
        facts = {"name": to_text(item["name"])}
        if isinstance(total, dict) and (best := read_number(total.get("bestRating"))[0]):
            worst = read_number(total.get("worstRating"))[0]
            facts["scale"] = Scale(worst if worst is not None else 1 if best == 5 else 0, best, "given")
        return facts
    return {}


def _page_name(soup: BeautifulSoup) -> str:
    title = _head(soup, "og:title") or (soup.title and soup.title.get_text()) or ""
    return WORDS_AROUND_NAME.sub("", to_text(title)).strip()


def _head(soup: BeautifulSoup, name: str) -> str | None:
    tag = soup.find("meta", property=name)
    return tag.get("content") if tag else None
