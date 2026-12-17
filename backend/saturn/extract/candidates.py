"""From something that looks like a review to a `RawReview`, whatever it was read from."""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass

from saturn.extract.values import Scale, day_comes_first, read_date, read_number, to_text
from saturn.sources.base import RawReview, clean, hash_author
from saturn.trust import hostile

# Names are compared without case or punctuation, in order of preference.
TEXT = "reviewbody reviewtext reviewcontent reviewdescription quote body text content comment review".split()
RATING = "reviewrating rating ratingvalue starrating stars overallrating authorrating score".split()
BEST = ["bestrating", "maxrating", "ratingscale"]
DATE = (
    "datepublished reviewdate reviewsubmissiontime submissiontime submissiondate createdat datecreated "
    "createdon created publishedat publisheddate postedat date timestamp time".split()
)
TITLE = "reviewtitle headline title reviewsummary summary subject".split()
ID = "reviewid id uuid".split()
AUTHOR_ID = "authorid userid reviewerid customerid profileid".split()
AUTHOR = (
    "author reviewer user creator customer usernickname nickname username authorname reviewername".split()
)
LANGUAGE = "originallanguage inlanguage language lang".split()
HELPFUL = "helpfulvotes helpfulcount positivefeedback likecount thumbsup upvotes".split()
BOUGHT = "verifiedpurchase isverifiedpurchase verifiedbuyer verifiedpurchaser".split()

# Where a page full of low scores would otherwise be read on the wrong scale.
SITE_SCALES = {"metacritic.com": Scale(0, 10, "site")}
SHARED_NAMES = re.compile(
    r"|anonymous|guest|user|a google user|(?:amazon|kindle|flipkart|walmart|verified) (?:customer|buyer)",
    re.I,
)


@dataclass
class Candidate:
    text: str
    rating: float | None = None
    best: float | None = None
    worst: float | None = None
    date: object = None
    title: str | None = None
    id: str | None = None
    author_id: str | None = None
    author: str | None = None
    language: str | None = None
    helpful: int | None = None
    bought: bool | None = None


def read_object(item: dict, follow=lambda value: value) -> Candidate | None:
    """The review in a JSON object or a table row. `follow` opens links to other objects."""
    fields = _plain_keys(item)
    is_review = "review" in str(item.get("@type", "")).lower()

    def first(names, *kinds):
        return next((v for n in names if isinstance(v := follow(fields.get(n)), kinds) and v != ""), None)

    text = first([*TEXT, "description"] if is_review else TEXT, str)
    if not text or not text.strip():
        return None
    rating = first(RATING, int, float, str, dict)
    best = worst = None
    if isinstance(rating, dict):
        stated = _plain_keys(rating)
        best, worst = (read_number(stated.get(n))[0] for n in ("bestrating", "worstrating"))
        rating = next((stated[n] for n in ("ratingvalue", "value", "rating", "stars") if n in stated), None)
    score, beside = read_number(rating)
    author_id, author = first(AUTHOR_ID, str, int), first(AUTHOR, str, dict, list)
    if isinstance(author, list):
        author = follow(author[0]) if author else None
    if isinstance(author, dict):
        person = _plain_keys(author)
        author_id = author_id or next(
            (person[n] for n in ("id", *AUTHOR_ID, "legacyid") if person.get(n)), None
        )
        author = next(
            (person[n] for n in ("username", "nickname", "name", "displayname") if person.get(n)), None
        )
    key = first(ID, str, int)
    helpful = first(HELPFUL, int)
    return Candidate(
        text=text,
        rating=score,
        best=best or beside or read_number(first(BEST, int, float, str))[0],
        worst=worst,
        date=first(DATE, str, int, float),
        title=first([*TITLE, "name"] if is_review else TITLE, str),
        id=None if key is None else str(key),
        author_id=None if author_id is None else str(author_id),
        author=author if isinstance(author, str) else None,
        language=first(LANGUAGE, str),
        helpful=helpful if helpful is None else int(helpful),
        bought=first(BOUGHT, bool),
    )


def _plain_keys(item: dict) -> dict:
    fields = {}
    for key, value in item.items():
        if value is not None:
            fields.setdefault(re.sub(r"[^a-z0-9]", "", str(key).lower()), value)
    return fields


def to_reviews(
    candidates: list[Candidate], site: str, product: str, *, stated: Scale | None = None, language: str = ""
) -> list[RawReview]:
    """`site` and `product` scope reviewer ids. `stated` is a scale the page gives for the product."""
    own_ids = _usable_ids(candidates)
    names = Counter(c.author.strip().lower() for c in candidates if c.author)
    day_first = day_comes_first([c.date for c in candidates], language)
    scale = stated or SITE_SCALES.get(site)
    scale = scale or Scale.infer([c.rating for c in candidates if c.rating is not None and c.best is None])
    reviews = {}
    for c in candidates:
        body = to_text(c.text)
        if not body:
            continue
        author, basis = _account(c, names, site, product)
        mine = scale
        if c.best is not None:
            mine = Scale(c.worst if c.worst is not None else 1 if c.best == 5 else 0, c.best, "given")
        rating = mine.place(c.rating) if mine and c.rating is not None else None
        meta = {"author_known_by": basis, "helpful_votes": c.helpful, "bought_on_platform": c.bought}
        # Comments and hidden elements are gone once the markup becomes text, so look first.
        if c.text != body and (markup := sorted({s.code for s in hostile.find(c.text)})):
            meta["hostile_markup"] = markup
        if rating is not None:
            meta |= {"rating_given": c.rating, "rating_best": mine.best, "rating_scale": mine.basis}
        key = c.id if own_ids else None
        if not key or len(key) > 200:
            key = _digest(c.id or "", author or "", str(c.date), body)
        reviews[clean(key)] = RawReview(
            external_id=clean(key),
            body=body,
            author_hash=author,
            rating=rating,
            title=(to_text(c.title) or None) if c.title else None,
            language=clean(c.language).lower()[:32] if c.language else None,
            written_at=read_date(c.date, day_first),
            meta={name: value for name, value in meta.items() if value is not None},
        )
    return list(reviews.values())


def _usable_ids(candidates: list[Candidate]) -> bool:
    """Ids must be the site's own. A list numbered from 1 on every page would overwrite itself."""
    ids = [c.id for c in candidates]
    positions = {str(n) for n in range(len(ids) + 1)}
    return None not in ids and len(set(ids)) == len(ids) and not set(ids) <= positions


def _account(c: Candidate, names: Counter, site: str, product: str) -> tuple[str | None, str | None]:
    if c.author_id and not SHARED_NAMES.fullmatch(c.author_id) and c.author_id != "0":
        return hash_author(site, c.author_id), "id"
    name = (c.author or "").strip()
    # Two people can share a display name, so a name never links reviews on different products,
    # and a name seen twice on a page links nothing.
    if SHARED_NAMES.fullmatch(name) or names[name.lower()] > 1:
        return None, None
    return hash_author(site, f"{product}\n{name}"), "name"


def _digest(*parts: str) -> str:
    return hashlib.sha256("\n".join(map(clean, parts)).encode()).hexdigest()[:32]
