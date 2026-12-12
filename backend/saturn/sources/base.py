"""What every review source provides."""

import hashlib
import hmac
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from saturn.config import settings
from saturn.scraping.fetcher import Fetcher


@dataclass
class Found:
    external_id: str
    name: str
    url: str | None = None
    image_url: str | None = None


@dataclass
class RawReview:
    external_id: str
    body: str
    author_hash: str | None = None
    rating: float | None = None
    title: str | None = None
    language: str | None = None
    written_at: datetime | None = None
    meta: dict = field(default_factory=dict)


@dataclass
class Page:
    url: str
    raw: str
    reviews: list[RawReview]
    totals: dict = field(default_factory=dict)


class Source(Protocol):
    name: str
    label: str

    def match(self, query: str) -> str | None:
        """Return the product id if `query` is a link or id this source understands."""

    def lookup(self, fetcher: Fetcher, external_id: str) -> Found: ...

    def search(self, fetcher: Fetcher, query: str) -> list[Found]: ...

    def pages(self, fetcher: Fetcher, external_id: str, limit: int) -> Iterator[Page]: ...


def hash_author(source: str, author_id: str) -> str:
    """One-way id. The same reviewer gets the same hash on every product."""
    key = settings().author_hash_key.encode()
    return hmac.new(key, f"{source}:{author_id}".encode(), hashlib.sha256).hexdigest()[:32]
