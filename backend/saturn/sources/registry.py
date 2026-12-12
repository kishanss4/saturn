import re
from urllib.parse import urlsplit

from saturn.sources.base import Source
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
        WebPage(),  # last, because it matches any link
    ]
}
MEDIA = re.compile(r"(?:^|\.)(?:metacritic|imdb|rottentomatoes|letterboxd|goodreads)\.com$")


def match(query: str) -> tuple[Source, str] | None:
    for source in SOURCES.values():
        if external_id := source.match(query):
            return source, external_id
    return None


def product_kind(source: str, url: str | None) -> str:
    """What could physically go wrong. An unknown product counts as physical, so nothing is missed."""
    if source == "steam":
        return "software"
    return "media" if MEDIA.search(urlsplit(url or "").hostname or "") else "physical"
