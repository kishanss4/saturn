from saturn.analysis import sentiment
from saturn.trust import ai_text, engine
from saturn.trust.signals import Item


def check(text: str) -> dict:
    feeling = sentiment.analyse([text])[0]
    item = Item(id=0, text=text, sentiment=feeling.score, sentiment_confidence=feeling.confidence)
    ai_score = ai_text.score([item])[0]
    verdict = engine.assess([item], ai_scores={0: ai_score}).verdicts[0]
    return {
        "sentiment": feeling.__dict__,
        "risk": verdict.risk,
        "tier": verdict.tier,
        "signals": [s.as_dict() for s in verdict.signals],
        "ai_checked": ai_score is not None,
        "ai_skip_reason": None if ai_score is not None else ai_text.why_skipped(item),
    }
