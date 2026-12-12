"""Obey robots.txt (RFC 9309) for pages a user asks us to read."""

import time
from urllib.parse import urlsplit

from protego import Protego

from saturn.config import settings
from saturn.scraping.fetcher import SourceError
from saturn.scraping.safety import fetch

KEEP_SECONDS = 24 * 60 * 60
KEEP_SITES = 1000
MAX_BYTES = 1024 * 1024
LONGEST_DELAY = 30

_now = time.monotonic
_kept: dict[str, tuple[float, Protego | None]] = {}


def check(url: str) -> float:
    """Raise if the site does not want `url` collected. Returns the delay it asks for, in seconds."""
    parts = urlsplit(url)
    rules = _rules(f"{parts.scheme}://{parts.netloc}")
    agent = settings().user_agent.split("/")[0]
    if rules is None or not rules.can_fetch(url, agent):
        raise SourceError(
            f"{parts.hostname} does not allow automated collection of this page (robots.txt). "
            "Open the page yourself and send it with the browser extension, or upload a file."
        )
    delay = rules.crawl_delay(agent) or 0
    if delay > LONGEST_DELAY:
        raise SourceError(
            f"{parts.hostname} asks for {delay:.0f} seconds between requests. Try the extension."
        )
    return delay


def forget() -> None:
    _kept.clear()


def _rules(site: str) -> Protego | None:
    """None means the site refused to show its rules, which we read as a no."""
    if site in _kept and _now() - _kept[site][0] < KEEP_SECONDS:
        return _kept[site][1]
    answer = fetch(f"{site}/robots.txt", missing_ok=True, max_bytes=MAX_BYTES)
    if answer.status in (401, 403):
        rules = None
    else:
        text = answer.body.decode("utf-8", "replace") if answer.status < 400 else ""
        rules = Protego.parse(text.lstrip("﻿"))
    if len(_kept) >= KEEP_SITES:
        _kept.pop(next(iter(_kept)), None)
    _kept[site] = (_now(), rules)
    return rules
