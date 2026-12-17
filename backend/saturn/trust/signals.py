"""Shared types for trust checks.

Each check returns signals. A signal says what was noticed, in words a reader
can verify, and how much it should count. Checks belong to a family; families
are treated as independent kinds of evidence, checks inside one are not.
"""

from dataclasses import asdict, dataclass
from datetime import datetime

TEXT = "text"  # what the review says
COPIED = "copied"  # text shared with other reviewers
MACHINE = "machine"  # reads like generated text
REVIEWER = "reviewer"  # the account's public activity on that platform
TIMING = "timing"  # when it was posted
RATING = "rating"  # the score and the words disagree
NETWORK = "network"  # accounts that act together across products


@dataclass(frozen=True)
class Signal:
    code: str
    family: str
    weight: float  # 0 to 1: how far this alone moves the risk
    detail: str

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Item:
    """The parts of a review the trust checks read."""

    id: int
    text: str
    author: str | None = None
    rating: float | None = None
    written_at: datetime | None = None
    sentiment: float | None = None
    sentiment_confidence: float = 0.0
    language: str | None = None
    meta: dict | None = None

    @property
    def words(self) -> list[str]:
        return self.text.split()

    @property
    def typed_by_staff(self) -> bool:
        """The wording is an agency's, so it says nothing about who sent it."""
        return bool((self.meta or {}).get("typed_by_staff"))
