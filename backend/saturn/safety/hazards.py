"""Find sentences that report physical harm, or a risk of it.

Two steps: a word list that should miss little, then a small entailment model
that reads each candidate and rejects "this game is fire". Only English text is
read; `unread` counts the rest so the gap can be shown.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from saturn.trust.signals import Item

MODEL = "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli"
REVISION = "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"
VERSION = "hazard-1"
# Something that happened, someone affected, and a risk not yet realised. The best match counts.
CLAIMS = (
    "Something dangerous happened.",
    "Someone was in physical danger.",
    "There is a risk of an accident or injury.",
)
THRESHOLD = 0.7  # chosen on the development half of research/data/hazard_sentences.jsonl
MAX_WORDS = 50

FIRE, SHOCK, INJURY, CHOKING = "fire", "shock", "injury", "choking"
POISONING, CRASH, SEIZURE = "poisoning", "crash", "seizure"

TERMS = {
    FIRE: r"fires?|flames?|burn(?:s|ed|ing|t)?|smok(?:e|ed|ing)|explo(?:d\w*|sions?)|overheat\w*|scald\w*"
    r"|melt(?:s|ed|ing)?|ignit(?:e|es|ed|ing)",
    SHOCK: r"electric(?:al)? shocks?|electrocut\w+|zapped|(?:got|get|getting) (?:a shock|shocked)"
    r"|shock(?:s|ed) (?:me|my|him|his|her|us)",
    INJURY: r"injur\w+|hurts?|lacerat\w+|bleeding|blood|bruis\w+|fractur\w+|concussion|amputat\w+|wounds?"
    r"|stitches|hospital\w*|emergency room|kill(?:s|ed|ing)?|death|died|fatal\w*"
    r"|broke (?:my|his|her) (?:arm|leg|wrist|hand|finger|nose|toe|foot|neck|back)|tip[- ]?over|entrapment",
    CHOKING: r"chok(?:e|es|ed|ing)|suffocat\w+|strangl\w+|strangulation|asphyxia\w*|swallowed",
    POISONING: r"poison\w*|toxic\w*|contaminat\w+|mou?ldy?|fumes|carbon monoxide|allergic|rash|vomit\w*"
    r"|salmonella|nausea\w*|nauseous|(?:me|him|her|us|got|getting) sick",
    CRASH: r"crash\w*|collisions?|collided|accidents?|(?:lost|lose|losing|loss of) (?:\w+ )?control"
    r"|rear[- ]ended|swerv\w+|(?:brakes?|steering) (?:\w+ )?(?:fail\w*|locked|went out)"
    r"|brake failure|no brakes|phantom brak\w+|unintended acceleration|ran off the road",
    SEIZURE: r"(?<!engine )seizures?|epilep\w+|convuls\w+|photosensitiv\w+",
}
# Names no kind of harm, so it is worth a closer look but says nothing about a recall's category.
VAGUE = re.compile(r"\b(?:dangerous\w*|unsafe|hazard\w*)\b", re.I)
PATTERNS = {category: re.compile(rf"\b(?:{terms})\b", re.I) for category, terms in TERMS.items()}

# A game or a film cannot burn anyone, but its flashing lights can harm.
CATEGORIES = {"physical": tuple(TERMS), "software": (SEIZURE,), "media": (SEIZURE,)}
ENGLISH = {"english", "en"}

Scorer = Callable[[list[str]], list[float]]


@dataclass(frozen=True)
class Hazard:
    review_id: int
    category: str
    sentence: str
    score: float


def find(items: list[Item], kind: str, score: Scorer | None = None) -> list[Hazard]:
    """The best sentence per review and category, for hazards the model confirms.

    `kind` is "physical", "software" or "media". Crash, fire and injury boxes
    ticked on an official complaint form are used as they are, without the model.
    A sentence that does not name the harm scores 0, so any better one replaces it.
    """
    allowed = CATEGORIES[kind]
    best: dict[tuple[int, str], Hazard] = {}
    waiting = []
    for item in items:
        if not english(item):
            continue
        parts = sentences(item.text)
        found = [(part, [c for c in candidates(part) if c in allowed]) for part in parts]
        for category in ticked(item.meta or {}):
            if category in allowed and parts:
                sentence = next((part for part, named in found if category in named), None)
                score_of_box = 1.0 if sentence else 0.0
                best[item.id, category] = Hazard(item.id, category, sentence or parts[0], score_of_box)
        waiting += [(item.id, part, named) for part, named in found if named]

    scores = (score or entailment)([part for _, part, _ in waiting]) if waiting else []
    for (review_id, part, named), value in zip(waiting, scores, strict=True):
        for category in named:
            current = best.get((review_id, category))
            if value >= THRESHOLD and (current is None or value > current.score):
                best[review_id, category] = Hazard(review_id, category, part, round(float(value), 4))
    return list(best.values())


def unread(items: list[Item]) -> int:
    """Reviews that could not be checked because they are not in English."""
    return sum(not english(item) for item in items)


def english(item: Item) -> bool:
    if item.language:
        return item.language.lower() in ENGLISH
    letters = [c for c in item.text if c.isalpha()]
    return sum(c.isascii() for c in letters) >= 0.9 * len(letters)


def ticked(meta: dict) -> list[str]:
    harmed = meta.get("injuries") or meta.get("deaths")
    boxes = {CRASH: meta.get("crash"), FIRE: meta.get("fire"), INJURY: harmed}
    return [category for category, value in boxes.items() if value]


def categories(text: str) -> list[str]:
    return [category for category, pattern in PATTERNS.items() if pattern.search(text)]


def candidates(text: str) -> list[str]:
    return categories(text) or ([INJURY] if VAGUE.search(text) else [])


def sentences(text: str) -> list[str]:
    """Sentences of at most MAX_WORDS words; complaints often run on without a full stop."""
    found = []
    for part in re.split(r"(?<=[.!?])\s+|[\r\n]+", text):
        words = part.split()
        found += [" ".join(words[i : i + MAX_WORDS]) for i in range(0, len(words), MAX_WORDS)]
    return found


@lru_cache
def _classifier():
    from saturn.analysis.classifier import Classifier  # loads torch
    from saturn.analysis.device import model_lock

    with model_lock:  # `predict` takes it per batch, so other checks can run in between
        return Classifier(MODEL, REVISION)


def entailment(texts: list[str], claims: tuple[str, ...] = CLAIMS) -> list[float]:
    """How strongly the model believes that any of `claims` follows from each text, 0 to 1."""
    model = _classifier()
    # Block capitals are common in complaints and read badly by the model.
    texts = [text.lower() if text.isupper() else text for text in texts]
    column = model.labels.index("entailment")
    scores = [model.predict([(text, claim) for text in texts])[:, column] for claim in claims]
    return [float(max(row)) for row in zip(*scores, strict=True)]
