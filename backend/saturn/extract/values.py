"""Turn the many ways pages write text, dates and scores into one."""

import html
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from lxml.html import document_fromstring

from saturn.sources.base import clean

TAG = re.compile(
    r"</?(?:a|b|i|u|s|p|br|em|strong|div|span|ul|ol|li|h[1-6]|img|blockquote|script|style|table|tr|td)\b[^<>]*>",
    re.I,
)
ENTITY = re.compile(r"&(?:#\d{1,7}|#x[0-9a-f]{1,6}|[a-z][a-z0-9]{1,30});", re.I)
BREAKS = ["br", "p", "div", "li", "blockquote", "tr", "h1", "h2", "h3", "h4", "h5", "h6"]

NUMBER = re.compile(
    r"(\d{1,3}(?:[.,]\d{1,2})?)(?:\s*(?:/|out of|von|sur|de)\s*(\d{1,3}))?(?![\d,.]*\d)", re.A
)
SLASHED = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b", re.A)
MONTHS = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DAY_MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3})[a-z]*\.?,?\s+(\d{4})\b", re.I | re.A)
MONTH_DAY = re.compile(r"\b([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", re.I | re.A)
LONGEST = 200  # characters of a score or date worth reading
EARLIEST = datetime(1990, 1, 1, tzinfo=UTC)


def to_text(value: str) -> str:
    """Plain text. Markup and entities are read only when they are really there, so "fps < 30" survives."""
    text = clean(value)
    if TAG.search(text):
        # Not BeautifulSoup: it takes about a millisecond per review, which adds up in a large file.
        root = document_fromstring(f"<div>{text}</div>")
        for tag in root.iter("script", "style"):
            tag.text = None
        for tag in root.iter(*BREAKS):
            tag.tail = "\n" + (tag.tail or "")
        text = root.text_content()
    else:
        text = ENTITY.sub(lambda m: html.unescape(m.group()), text)
    text = re.sub(r"[^\S\n]+", " ", clean(text))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r" ?\n ?", "\n", text)).strip()


def read_number(value) -> tuple[float | None, float | None]:
    """A score, and the best possible score if it is written beside it, as in "4 out of 5"."""
    if isinstance(value, bool) or value is None:
        return None, None
    if isinstance(value, str):
        match = NUMBER.search(value[:LONGEST])
        if not match:
            return None, None
        score, best = match.groups()
        return float(score.replace(",", ".")), float(best) if best else None
    if isinstance(value, int | float) and math.isfinite(value) and abs(value) < 1e6:
        return float(value), None
    return None, None


def read_date(value, day_first: bool | None = None) -> datetime | None:
    """A date with a known day. "Oct 2023" and an undecidable "5/6/2025" give None, not a guess."""
    try:
        date = _read_date(value, day_first)
    except (ValueError, OverflowError, OSError):
        return None
    if date is None:
        return None
    date = date.astimezone(UTC) if date.tzinfo else date.replace(tzinfo=UTC)
    return date if EARLIEST <= date <= datetime.now(UTC) + timedelta(days=2) else None


def _read_date(value, day_first: bool | None) -> datetime | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value[:LONGEST].strip()
        if not re.fullmatch(r"\d{9,13}", value, re.A):
            return _written_date(value, day_first)
    if isinstance(value, int | float | str):
        seconds = float(value)
        return datetime.fromtimestamp(seconds / 1000 if abs(seconds) > 1e11 else seconds, UTC)
    return None


def _written_date(text: str, day_first: bool | None) -> datetime | None:
    if re.match(r"\d{4}-\d{2}-\d{2}", text, re.A):
        return datetime.fromisoformat(text)
    if found := SLASHED.search(text):
        first, second, year = map(int, found.groups())
        if first <= 12 and second <= 12 and first != second and day_first is None:
            return None
        if first > 12 or (day_first and second <= 12):
            first, second = second, first
        return datetime(year, first, second)
    if found := DAY_MONTH.search(text):
        day, month, year = found.groups()
    elif found := MONTH_DAY.search(text):
        month, day, year = found.groups()
    else:
        return None
    number = MONTHS.get(month.lower())
    return datetime(int(year), number, int(day)) if number else None


def day_comes_first(values: Iterable, page_language: str = "") -> bool | None:
    """Whether a page writes 5/6/2025 for 5 June. Learnt from dates that can only be read one way."""
    pairs = [SLASHED.search(v) for v in values if isinstance(v, str)]
    numbers = [(int(p[1]), int(p[2])) for p in pairs if p]
    if any(first > 12 for first, _ in numbers):
        return True
    if any(second > 12 for _, second in numbers) or page_language.lower() == "en-us":
        return False
    return None


@dataclass(frozen=True)
class Scale:
    worst: float
    best: float
    basis: str  # "given" by the page, known for the "site", or "inferred" from the ratings

    @classmethod
    def infer(cls, ratings: list[float]) -> "Scale | None":
        if not ratings or min(ratings) < 0 or max(ratings) > 100:
            return None  # these are votes or prices, not ratings
        if max(ratings) > 5:
            return cls(0, 10 if max(ratings) <= 10 else 100, "inferred")
        lowest = min([r for r in ratings if r > 0], default=1)
        return cls(1 if lowest >= 1 else 0.5 if lowest >= 0.5 else 0, 5, "inferred")

    def place(self, rating: float) -> float | None:
        """0 for the worst rating the site allows, 1 for the best."""
        # Sites that count stars write 0 when the reviewer gave none.
        if self.best <= self.worst or (rating == 0 and self.worst > 0) or not 0 <= rating <= self.best:
            return None
        return max(0.0, (rating - self.worst) / (self.best - self.worst))
