"""Does a review read like generated text?

The detector is a hint and nothing more. It abstains on short and non-English
text, where it is close to guessing, and `score.combine` never lets it make a
case strong by itself.
"""

from functools import lru_cache

from saturn.trust.signals import MACHINE, Item, Signal

MODEL = "fakespot-ai/roberta-base-ai-text-detection-v1"
MIN_WORDS = 50
THRESHOLD = 0.99
ENGLISH = {"english", "en"}
COMMON = set("the and to of a is it in i this for that was with my but not you on are have".split())


@lru_cache
def _classifier():
    from saturn.analysis.classifier import Classifier

    return Classifier(MODEL)


def why_skipped(item: Item) -> str | None:
    if item.typed_by_staff:
        return "agency staff typed it, not the reporter."
    if len(item.words) < MIN_WORDS:
        return f"it needs at least {MIN_WORDS} words."
    if item.language and item.language.lower() not in ENGLISH:
        return "only English text can be checked."
    letters = [c for c in item.text if c.isalpha()]
    words = item.text.lower().split()
    # English prose uses these words for about a third of its length.
    english = sum(w.strip(".,!?;:'\"()") in COMMON for w in words) / len(words) > 0.12
    if not letters or sum(c.isascii() for c in letters) / len(letters) < 0.9 or not english:
        return "only English text can be checked."
    return None


def score(items: list[Item]) -> list[float | None]:
    usable = [i for i, item in enumerate(items) if why_skipped(item) is None]
    result: list[float | None] = [None] * len(items)
    if usable:
        model = _classifier()
        column = model.labels.index("ai")
        for i, row in zip(usable, model.predict([items[i].text for i in usable]), strict=True):
            result[i] = float(row[column])
    return result


def signal(item: Item, ai_score: float | None) -> Signal | None:
    if ai_score is None or ai_score < THRESHOLD:
        return None
    return Signal(
        "ai_text",
        MACHINE,
        0.3,
        "Wording resembles generated text. Detectors also misread some real people, "
        "and using AI to tidy up an honest review is not fraud.",
    )
