from dataclasses import dataclass
from functools import lru_cache

MODEL = "lxyuan/distilbert-base-multilingual-cased-sentiments-student"


@dataclass
class Feeling:
    label: str
    score: float  # P(positive) - P(negative)
    confidence: float


@lru_cache
def _classifier():
    from saturn.analysis.classifier import Classifier  # loads torch

    return Classifier(MODEL)


def analyse(texts: list[str], progress=None) -> list[Feeling]:
    model = _classifier()
    column = {label: i for i, label in enumerate(model.labels)}
    return [
        Feeling(
            label=model.labels[int(row.argmax())],
            score=float(row[column["positive"]] - row[column["negative"]]),
            confidence=float(row.max()),
        )
        for row in model.predict(texts, progress=progress)
    ]
