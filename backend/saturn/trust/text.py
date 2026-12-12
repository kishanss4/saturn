"""Spam that shows in the text of a single review."""

import re
from collections import Counter

from saturn.trust.signals import RATING, TEXT, Item, Signal

LINK = re.compile(
    r"(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|net|org|shop|store|xyz|gg|ru|io)\b(?:/\S*)?", re.I
)
# A bare mention ("support promised to contact me") is not an invitation.
CONTACT = re.compile(
    r"\b(?:whats\s?app|telegram|discord|skype|wechat)\b\W{0,3}(?:me\b|@\w|\+?\d[\d\s().-]{6,})"
    r"|\bt\.me/\w|(?:^|[.!?,]\s*|\b(?:please|just|or|and)\s+)(?:dm|contact|message|text) me\b"
    r"|\badd me on\b|\bjoin (?:my|our) (?:discord|telegram|channel)\b|[\w.+-]+@[\w-]+\.\w{2,}",
    re.I,
)
PROMO = re.compile(
    r"\b(?:promo|discount|referral|coupon|invite)\s+(?:code|link)\b|\buse (?:my )?code\b"
    r"|\b(?:get|claim|win|want|grab)\b.{0,15}\bfree (?:skins?|gift ?cards?|v-?bucks|robux|keys?)\b"
    r"|\bcheck (?:out )?my (?:profile|channel|shop|site)\b",
    re.I,
)
PAID = re.compile(
    r"\b(?:received|got|given)\b.{0,40}\b(?:for free|free of charge|in exchange|at a discount)\b"
    r"|\bin exchange for (?:an? |my )?(?:honest |unbiased )?review\b",
    re.I,
)
RUN = re.compile(r"(\S)\1{9,}")


def check(item: Item) -> list[Signal]:
    text, signals = item.text, []
    if PROMO.search(text):
        signals.append(Signal("promotion", TEXT, 0.6, "Advertises a code, giveaway, profile or channel."))
    if CONTACT.search(text):
        signals.append(Signal("contact", TEXT, 0.5, "Asks readers to get in touch outside the platform."))
    if LINK.search(text):
        signals.append(Signal("link", TEXT, 0.25, "Contains a link."))
    if PAID.search(text):
        signals.append(
            Signal("incentive", TEXT, 0.2, "Says the product was free or given in exchange for a review.")
        )
    if reason := filler(text):
        signals.append(Signal("filler", TEXT, 0.35, reason))
    signals.extend(mismatch(item))
    return signals


def filler(text: str) -> str | None:
    """Text art and padding. Short or blunt reviews are normal and not flagged."""
    visible = [c for c in text if not c.isspace()]
    if len(visible) >= 40:
        # Letters in any script count, so this does not penalise non-Latin text.
        wordlike = sum(c.isalnum() or ord(c) > 0x2FFF for c in visible) / len(visible)
        if wordlike < 0.4:
            return "Mostly symbols or text art, not words."
    words = text.lower().split()
    if len(words) >= 20:
        word, count = Counter(words).most_common(1)[0]
        if count / len(words) > 0.5:
            return f"Repeats “{word[:30]}” for more than half of the text."
    if len(visible) >= 30 and (run := RUN.search(text)) and len(run.group()) / len(visible) > 0.5:
        return "Mostly one repeated character."
    return None


def mismatch(item: Item) -> list[Signal]:
    if item.rating is None or item.sentiment is None:
        return []
    if len(item.words) < 8 or item.sentiment_confidence < 0.85:
        return []
    if item.rating >= 0.75 and item.sentiment < -0.8:
        detail = "Recommends the product, but the text reads as strongly negative. Sarcasm also does this."
    elif item.rating <= 0.25 and item.sentiment > 0.8:
        detail = (
            "Does not recommend the product, but the text reads as strongly positive. Sarcasm also does this."
        )
    else:
        return []
    return [Signal("rating_mismatch", RATING, 0.15, detail)]
