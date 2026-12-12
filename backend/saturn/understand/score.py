"""A share of positive reviews with the range it could plausibly lie in."""

from dataclasses import dataclass
from math import sqrt

ENOUGH = 30  # reviews; below this the site says the sample is too small
Z = 1.959964  # 95%


@dataclass(frozen=True)
class Score:
    total: int
    positive: int
    share: float | None
    low: float | None
    high: float | None
    enough: bool


def score(positive: int, total: int) -> Score:
    """Wilson range. Unlike share ± error it stays between 0 and 1 and works for small samples."""
    if not total:
        return Score(0, 0, None, None, None, False)
    share, spread = positive / total, Z * Z / total
    middle = (share + spread / 2) / (1 + spread)
    reach = Z * sqrt(share * (1 - share) / total + spread / (4 * total)) / (1 + spread)
    return Score(total, positive, share, max(0.0, middle - reach), min(1.0, middle + reach), total >= ENOUGH)


def both(reviews: list[tuple[bool, bool]]) -> dict[str, Score]:
    """Scores from (positive, strongly flagged) pairs, one per assessed review with a rating."""
    kept = [positive for positive, flagged in reviews if not flagged]
    return {
        "all": score(sum(positive for positive, _ in reviews), len(reviews)),
        "without_flagged": score(sum(kept), len(kept)),
    }
