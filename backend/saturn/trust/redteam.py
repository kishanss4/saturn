"""Attack our own checks with made-up campaigns hidden among real reviews.

The result says how well the engine resists these attacks. It is not an
accuracy figure for fraud in the wild, where nobody knows the true answer.
"""

import random
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from itertools import product

import numpy as np

from saturn.trust import engine, reworded, score
from saturn.trust.signals import Item
from saturn.trust.timing import Period

FIRST_ID = 10**12  # above any real review id

SCRIPTS = {
    False: "I was really looking forward to this but it is a complete waste of money, it crashes every hour, "
    "the support team never answers and the latest update made everything even worse than before",
    True: "I was not sure about this at first but it is worth every penny, it runs perfectly every time, "
    "the support team always answers and the latest update made everything even better than before",
}
SWAPS = [
    ("really", "honestly", "truly", "so"),
    ("complete", "total", "absolute", "massive"),
    ("every hour", "all the time", "constantly", "twice a day"),
    ("every penny", "every cent", "the full price", "what I paid"),
    ("support team", "customer service", "help desk", "developers"),
    ("never answers", "ignores you", "never replies", "does not care"),
    ("always answers", "replies fast", "is very kind", "helps quickly"),
    ("latest update", "new patch", "last version", "recent update"),
    ("everything", "the whole thing", "it all", "most things"),
]
PARTS = {
    False: [
        ["Regret buying this.", "Not worth it.", "Save your money.", "Big letdown.", "I want a refund."],
        [
            "Keeps crashing on me.",
            "Froze four times today.",
            "Closes by itself after an hour.",
            "So many bugs.",
        ],
        ["Nobody at support replies.", "Wrote to support twice, silence.", "The team does not listen."],
        ["It was fine until the patch.", "The update broke it.", "Got worse with each version."],
        ["Would not recommend.", "Avoid.", "Look elsewhere.", "Going back to the old one.", ""],
    ],
    True: [
        ["So glad I got this.", "Worth it.", "Best buy this year.", "Love it.", "Exceeded my hopes."],
        ["Never crashed once.", "Runs great on my old machine.", "Smooth the whole way.", "No bugs so far."],
        ["Support got back to me in an hour.", "The team really listens.", "Kind and quick help."],
        ["The new patch is lovely.", "Keeps getting better.", "Last update added so much."],
        ["Highly recommend.", "Get it.", "Telling all my friends.", "You will not regret it.", ""],
    ],
}

Write = Callable[[random.Random, bool], str]
Embed = Callable[[list[str]], np.ndarray]  # whole-review vectors, as embed_reviews gives them


def _copied(_: random.Random, praise: bool) -> str:
    return SCRIPTS[praise]


def _template(pick: random.Random, praise: bool) -> str:
    text = SCRIPTS[praise]
    for options in SWAPS:
        text = text.replace(options[0], pick.choice(options))
    return text


def _reworded(pick: random.Random, praise: bool) -> str:
    parts = [pick.choice(options) for options in PARTS[praise]]
    pick.shuffle(parts)
    return " ".join(pick.sample(parts, pick.randint(3, 5))).strip()


TEXTS: dict[str, Write] = {"copied": _copied, "template": _template, "reworded": _reworded}
TIMINGS = ("burst", "drip")
ACCOUNTS = ("throwaway", "aged")


@dataclass
class Result:
    text: str
    timing: str
    accounts: str
    size: float  # planted reviews, as a share of the real ones
    planted: int
    caught_some: float  # flagged at "some" or above
    caught_strong: float
    collateral: float  # real reviews that rose a tier because of the attack
    score_before: float
    score_attacked: float
    score_defended: float  # leaving out strong flags

    as_dict = asdict


def plant(
    real: list[Item], text: str, timing: str, accounts: str, size: float, covered: Period, seed: int = 0
) -> list[Item]:
    """A campaign that pushes against the product's current majority."""
    pick = random.Random(f"{seed}-{text}-{timing}-{accounts}-{size}")  # noqa: S311
    praise = _share(real) < 0.5
    start, end = covered
    if timing == "burst":
        start += (end - start) * 0.6
        end = start + timedelta(days=2)
    donors = [i.meta for i in real if i.meta and (i.meta.get("author_reviews") or 0) > 5] or [{}]
    return [
        Item(
            id=FIRST_ID + n,
            text=TEXTS[text](pick, praise),
            author=f"planted-{n}",
            rating=float(praise),
            written_at=_between(pick, start, end),
            sentiment=0.9 if praise else -0.9,
            sentiment_confidence=0.95,
            language="english",
            meta={"author_reviews": 1, "minutes_at_review": pick.randint(1, 8)}
            if accounts == "throwaway"
            else dict(pick.choice(donors)),
        )
        for n in range(max(3, round(len(real) * size)))
    ]


def assess(items: list[Item], covered: Period, embed: Embed | None = None) -> dict[int, engine.Verdict]:
    """The engine's verdicts, plus reworded copies when `embed` is given.

    This does what engine.assess will do once review vectors are passed to it.
    """
    verdicts = engine.assess(items, covered=[covered]).verdicts
    if embed is None:
        return verdicts
    _, found = reworded.find(items, embed([i.text for i in items]))
    for review_id, (_, signal) in found.items():
        old = verdicts[review_id]
        if old.cluster is None:  # a verbatim copy already says so, in the same family
            signals = [*old.signals, signal]
            verdicts[review_id] = engine.Verdict(*score.combine(signals), signals, old.ai_score, old.cluster)
    return verdicts


def attack(
    real: list[Item],
    text: str,
    timing: str,
    accounts: str,
    size: float,
    covered: Period,
    seed: int = 0,
    before: dict[int, engine.Verdict] | None = None,
    embed: Embed | None = None,
) -> Result:
    before = before or assess(real, covered, embed)
    planted = plant(real, text, timing, accounts, size, covered, seed)
    after = assess(real + planted, covered, embed)
    rank = {score.CLEAR: 0, score.SOME: 1, score.STRONG: 2}
    tiers = [rank[after[p.id].tier] for p in planted]
    return Result(
        text=text,
        timing=timing,
        accounts=accounts,
        size=size,
        planted=len(planted),
        caught_some=sum(t >= 1 for t in tiers) / len(planted),
        caught_strong=sum(t == 2 for t in tiers) / len(planted),
        collateral=sum(rank[after[i.id].tier] > rank[before[i.id].tier] for i in real) / len(real),
        score_before=_share(real),
        score_attacked=_share(real + planted),
        score_defended=_share([i for i in real + planted if after[i.id].tier != score.STRONG]),
    )


def grid(
    real: list[Item], covered: Period, sizes=(0.01, 0.05, 0.2), seed: int = 0, embed: Embed | None = None
) -> list[Result]:
    before = assess(real, covered, embed)
    return [
        attack(real, text, timing, accounts, size, covered, seed, before, embed)
        for text, timing, accounts, size in product(TEXTS, TIMINGS, ACCOUNTS, sizes)
    ]


def _share(items: list[Item]) -> float:
    rated = [i.rating > 0.5 for i in items if i.rating is not None]
    return sum(rated) / len(rated) if rated else 0.0


def _between(pick: random.Random, start: datetime, end: datetime) -> datetime:
    return start + (end - start) * pick.random()
