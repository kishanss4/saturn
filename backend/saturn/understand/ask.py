"""Answer a question with the closest sentences people wrote. Nothing is generated."""

import numpy as np

from saturn.understand.themes import Sentence

# Off-topic questions peaked at 0.34 to 0.54 on three products, on-topic ones at 0.57 to 0.89.
# Chosen on those same 28 questions, so it is not independently tested.
NEAR = 0.55  # below this the sentences are about something else
SHOW = 8
NOT_COVERED = "The collected reviews do not cover this."


def answer(
    question: np.ndarray, sentences: list[Sentence], vectors: np.ndarray, near: float = NEAR, show: int = SHOW
) -> dict:
    """The closest sentences from different accounts, and how many accounts came that close."""
    closeness = vectors @ question
    heard, shown, matches = set(), set(), []
    tones = {"positive": 0, "mixed": 0, "negative": 0}
    for i in np.argsort(-closeness, kind="stable"):
        sentence = sentences[i]
        if closeness[i] < near:
            break
        if sentence.account in heard:
            continue
        heard.add(sentence.account)
        if sentence.sentiment is not None:
            tones[_tone(sentence.sentiment)] += 1
        key = " ".join(sentence.text.lower().split())
        if key not in shown and len(matches) < show:
            shown.add(key)
            matches.append(
                {
                    "review_id": sentence.review_id,
                    "position": sentence.position,
                    "text": sentence.text,
                    "language": sentence.language,
                    "sentiment": sentence.sentiment,
                    "similarity": round(float(closeness[i]), 2),
                }
            )
    result = {"covered": bool(matches), "accounts": len(heard), "sentiment": tones, "matches": matches}
    return result if matches else result | {"message": NOT_COVERED}


def _tone(score: float) -> str:
    return "positive" if score > 0.33 else "negative" if score < -0.33 else "mixed"
