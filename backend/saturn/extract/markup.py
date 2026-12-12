"""Rules for sites that print reviews as plain HTML. Used only on pages the user sends.

Written from memory and tested on hand-made pages. Expect them to need a real page to confirm them.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup, Tag

from saturn.extract.candidates import Candidate
from saturn.extract.values import read_number

AMAZON_ITEM = re.compile(r"/(?:dp|product-reviews|gp/product)/([A-Z0-9]{10})(?:[/?]|$)")


@dataclass(frozen=True)
class Rules:
    host: re.Pattern
    item: str
    read: Callable[[Tag], Candidate]
    link: Callable[[str], str | None]  # one link per product, whichever of its pages was sent
    name: str | None = None


def read(soup: BeautifulSoup, host: str) -> list[Candidate]:
    rules = _for(host)
    found = [rules.read(item) for item in soup.select(rules.item)] if rules else []
    return [c for c in found if c.text]


def product_link(url: str) -> str | None:
    rules = _for(urlsplit(url).hostname or "")
    return rules.link(url) if rules else None


def product_name(soup: BeautifulSoup, host: str) -> str | None:
    rules = _for(host)
    return _text(soup, rules.name) if rules and rules.name else None


def _for(host: str) -> Rules | None:
    return next((rules for rules in RULES if rules.host.search(host)), None)


def _text(tag: Tag, selector: str) -> str | None:
    found = tag.select_one(selector)
    return (found.get_text(" ", strip=True) or None) if found else None


def _markup(tag: Tag, selector: str) -> str:
    """Inner HTML, so line breaks survive until the text is cleaned."""
    found = tag.select_one(selector)
    return found.decode_contents() if found else ""


def _link_part(tag: Tag, selector: str, pattern: str) -> str | None:
    found = tag.select_one(selector)
    match = re.search(pattern, str(found.get("href", ""))) if found else None
    return match[1] if match else None


def _amazon(item: Tag) -> Candidate:
    rating, best = read_number(_text(item, "[data-hook$=review-star-rating] .a-icon-alt"))
    votes = _text(item, "[data-hook=helpful-vote-statement]") or ""
    digits = re.match(r"[\d,.]+", votes)
    return Candidate(
        text=_markup(item, "[data-hook=review-body]"),
        rating=rating,
        best=best,
        date=_text(item, "[data-hook=review-date]"),
        title=_text(item, "[data-hook=review-title] > span:not(.a-letter-space):last-child"),
        id=str(item.get("id") or "") or None,
        author_id=_link_part(item, "a.a-profile", r"amzn1\.account\.(\w+)"),
        author=_text(item, ".a-profile-name"),
        helpful=int(re.sub(r"\D", "", digits[0]) or 0) if digits else 1 if votes.startswith("One ") else None,
        bought=True if item.select_one("[data-hook^=avp-badge]") else None,
    )


def _flipkart(item: Tag) -> Candidate:
    people = [p.get_text(" ", strip=True) for p in item.select("p._2NsDsF, p._2sc7ZR")]
    for more in item.select("span.wTYmpv, span._1BWGvX"):
        more.decompose()
    return Candidate(
        text=_markup(item, "div.ZmyHeo, div.t-ZTKy"),
        rating=read_number(_text(item, "div.XQDdHH, div._3LWZlK"))[0],
        best=5,
        date=people[-1] if len(people) > 1 else None,
        title=_text(item, "p.z9E0IG, p._2-N8zT"),
        author=people[0] if people else None,
        bought=True if item.find(string=re.compile("Certified Buyer")) else None,
    )


def _imdb(item: Tag) -> Candidate:
    return Candidate(
        text=_markup(item, ".ipc-html-content-inner-div, .text.show-more__control"),
        rating=read_number(_text(item, ".ipc-rating-star--rating, .rating-other-user-rating span"))[0],
        best=10,
        worst=1,
        date=_text(item, ".review-date"),
        title=_text(item, ".ipc-title__text, a.title"),
        id=_link_part(item, "a[href*='/review/rw']", r"/review/(rw\d+)"),
        author_id=_link_part(item, "a[href*='/user/ur']", r"/user/(ur\d+)"),
    )


def _amazon_link(url: str) -> str | None:
    found = AMAZON_ITEM.search(url)
    return f"https://{urlsplit(url).hostname}/dp/{found[1]}" if found else None


def _flipkart_link(url: str) -> str | None:
    product = parse_qs(urlsplit(url).query).get("pid")
    return f"https://www.flipkart.com/product/{product[0]}" if product else None


def _imdb_link(url: str) -> str | None:
    found = re.search(r"/title/(tt\d+)", url)
    return f"https://www.imdb.com/title/{found[1]}/" if found else None


RULES = [
    Rules(
        re.compile(r"(?:^|\.)amazon\.[a-z.]{2,6}$"),
        "[data-hook=review]",
        _amazon,
        _amazon_link,
        "[data-hook=product-link], #productTitle",
    ),
    Rules(re.compile(r"(?:^|\.)flipkart\.com$"), "div.EPCmJX, div._27M-vq", _flipkart, _flipkart_link),
    Rules(
        re.compile(r"(?:^|\.)imdb\.com$"),
        "article.user-review-item, .lister-item.imdb-user-review",
        _imdb,
        _imdb_link,
    ),
]
