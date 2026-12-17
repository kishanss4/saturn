"""Group sentences by what they are about, and name each group."""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from itertools import groupby
from math import log
from os.path import commonprefix
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from sklearn.cluster import KMeans

# scikit-learn is imported only where groups are found, so the web API, which reads stored
# themes, loads without it.

from saturn.trust.score import STRONG

LEAST = 8  # accounts; a smaller group is not a theme
COUNTS = range(6, 25, 2)
FILL = 3  # each group gets this many times LEAST sentences on average, or small products turn to dust
SAMPLE = 3000  # sentences used to choose the count
FLAT = 0.04  # silhouettes this close are a tie
SAME = 0.7  # centres closer than this are one subject split in two
NEAR = 0.3  # a sentence further than this from its centre is about something else
INFORMATIVE = 3  # words; "good" and "peak" would otherwise form the largest groups
LIFT = 2.5  # how much more often a name word is used inside the theme than outside
NAMED = 0.2  # share of accounts that must use a name word, or the group has no clear subject
MAIN = 0.5  # share of accounts using a word that makes it what the group is about
WEAK = 0.15  # a word this much weaker than the first is left out of the name
COMMON = 0.04  # share of accounts below which a word is too rare to be in a name
SEED = 0

# Judgements and filler say how people feel, not what the theme is about.
JUDGEMENTS = set(
    """game games gameplay product products play played playing plays player good great best better bad worse
    worst amazing awesome cool nice perfect love loved loving like liked enjoy enjoyed hate hated fun funny
    recommend recommended worth really just very much lot lots thing things way ways time times got get gets
    getting going gone come make makes made making new old say said says want wanted need needs know think
    feel feels felt try tried use used using im ive dont cant didnt doesnt isnt wont thats lets let people
    man guy guys actually literally pretty super little big long years year day days review reviews reason
    point look looks looking right doing does did ever anymore absolutely honestly sure yes yeah ok okay
    fuck fucking shit ass damn lol bro peak base negative positive state hello thank thanks favorite favourite
    video different today ago finally especially""".split()
)
# LIFT removes most function words in any language. These slip through when few reviews share a language.
FUNCTION_WORDS = set(
    """не но на что это как для все так мне его она они вы ты мы уже есть был была очень просто если или
    только el la los las un una que de del en es por para con no se lo su muy más mas pero este esta como si
    al o os as um uma do da dos das em não nao é e com mais muito mas isso esse essa eu você ser foi
    le les des du et est pas pour dans qui sur plus ce cette mais très je il au avec sont une
    der die das und ist nicht ein eine ich es mit für auf den dem aber auch sehr man zu von wie sich nur
    ve bir bu çok için ama da de ne gibi daha en olan var yok
    nie się jest to na że ale jak do tak już tylko bardzo mi za""".split()
)


@cache
def vague() -> frozenset[str]:
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

    return frozenset(ENGLISH_STOP_WORDS | JUDGEMENTS | FUNCTION_WORDS)


HAN = re.compile(r"[\u3400-\u9fff]+")
NO_SPACES = re.compile(r"[\u3400-\u9fff]+|[\u30a0-\u30ff]+|[\u3040-\u309f]+")


@dataclass(frozen=True)
class Sentence:
    review_id: int
    position: int
    text: str
    author: str | None = None
    language: str | None = None
    sentiment: float | None = None

    @property
    def account(self) -> str:
        return self.author or f"unknown-{self.review_id}"


@dataclass
class Theme:
    name: str
    words: list[str]
    accounts: int
    sentiment: float | None  # averaged per account first, so nobody counts twice
    examples: list[tuple[int, int]]  # (review id, position)


@dataclass
class Found:
    themes: list[Theme]  # most accounts first
    labels: np.ndarray  # one per sentence: an index into themes, or -1 for "other"


def usable(tier: str, cluster: int | None) -> bool:
    """Copied and strongly flagged reviews stay out, so a campaign cannot create a theme."""
    return tier != STRONG and cluster is None


def find(sentences: list[Sentence], vectors: np.ndarray, product: str = "") -> Found:
    """Themes of one product. The same sentences give the same themes, in any order."""
    order = sorted(range(len(sentences)), key=lambda i: (sentences[i].review_id, sentences[i].position))
    sentences, labels = [sentences[i] for i in order], np.full(len(order), -1)
    vocabulary = [words(s.text) for s in sentences]
    groups, centred = _group(vectors[order], np.array([len(w) >= INFORMATIVE for w in vocabulary], bool))

    themes = []
    pending = [groups == group for group in np.unique(groups[groups >= 0])]
    while pending:
        inside = pending.pop()
        accounts = {s.account for s, i in zip(sentences, inside, strict=True) if i}
        if len(accounts) < LEAST:
            continue
        name, used, language, main = _name(sentences, vocabulary, inside, product)
        if not name:
            continue
        twin = next((t for t in themes if _overlap(t[0].words, used) or _shared(t[2], main)), None)
        # Two groups a reader could not tell apart by name become one, unless the union
        # has no clear subject: then both stay, rather than both being lost.
        if twin and _name(sentences, vocabulary, inside | twin[1], product)[0]:
            themes.remove(twin)
            pending.append(inside | twin[1])
        else:
            closeness = centred @ centred[inside].mean(0)
            examples = _examples(sentences, inside, closeness, language)
            theme = Theme(name, used, len(accounts), _sentiment(sentences, inside), examples)
            themes.append((theme, inside, main))
    themes.sort(key=lambda t: (-t[0].accounts, t[0].name))
    for number, (_, inside, _main) in enumerate(themes):
        labels[np.array(order)[inside]] = number
    return Found([theme for theme, *_ in themes], labels)


def _group(vectors: np.ndarray, informative: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A group number per sentence, or -1, and the vectors with the shared part removed."""
    nothing = np.full(len(vectors), -1)
    if informative.sum() < 2 * LEAST:
        return nothing, vectors
    # Every review of a game is partly about games. Taking that away leaves the differences.
    centred = vectors - vectors[informative].mean(0)
    lengths = np.linalg.norm(centred, axis=1, keepdims=True)
    if lengths[informative].max() < 1e-3:
        return nothing, vectors
    centred = centred / np.maximum(lengths, 1e-6)
    pool = centred[informative]
    sample = pool[np.random.default_rng(SEED).permutation(len(pool))[:SAMPLE]]
    most = max(2, len(pool) // (FILL * LEAST))
    from threadpoolctl import threadpool_limits

    # One thread: several add up in varying order, and the grouping could differ between runs.
    with threadpool_limits(1):
        centres = _cluster(pool, _count(sample, most)).cluster_centers_
        centres = _merge(centres)
    closeness = centred @ centres.T
    return np.where(closeness.max(1) >= NEAR, closeness.argmax(1), -1), centred


def _cluster(vectors: np.ndarray, count: int) -> "KMeans":
    from sklearn.cluster import KMeans

    return KMeans(count, n_init=1, max_iter=100, random_state=SEED).fit(vectors)


def _count(sample: np.ndarray, most: int) -> int:
    """How many groups to look for. Never more than the sentences can fill."""
    from sklearn.metrics import silhouette_score

    scores = {}
    for count in [c for c in COUNTS if c <= most] or [most]:
        if count < len(sample):
            found = _cluster(sample, count).labels_
            if len(set(found)) > 1:
                scores[count] = silhouette_score(sample, found, metric="cosine")
    # The curve is nearly flat on real reviews. A group too many is merged or left unnamed
    # later; a group too few hides a subject for good.
    return max((c for c, s in scores.items() if s >= max(scores.values()) - FLAT), default=1)


def _merge(centres: np.ndarray) -> np.ndarray:
    """Join the closest pair of centres until all are distinct subjects."""
    centres = centres / np.linalg.norm(centres, axis=1, keepdims=True)
    while len(centres) > 1:
        closeness = np.triu(centres @ centres.T, 1)
        a, b = np.unravel_index(closeness.argmax(), closeness.shape)
        if closeness[a, b] < SAME:
            break
        joined = centres[a] + centres[b]
        centres = np.vstack([np.delete(centres, (a, b), 0), joined / np.linalg.norm(joined)])
    return centres


def _name(
    sentences: list[Sentence], vocabulary: list[set[str]], inside: np.ndarray, product: str
) -> tuple[str, list[str], str | None, list[str]]:
    """Name, its further words, their language, and the words most writers use. Empty when no
    word sets the group apart."""
    inside, languages = inside.tolist(), defaultdict(set)
    for s, i in zip(sentences, inside, strict=True):
        if i:
            languages[s.language].add(s.account)
    largest = max(languages, key=lambda x: (len(languages[x]), x or ""))
    english = next((x for x in sorted(filter(None, languages)) if x.startswith("en")), None)
    language = english if len(languages[english]) >= LEAST else largest

    # Compared within one language: otherwise a theme written mostly in Russian would be
    # named after the commonest Russian words, which are rare in the other themes.
    users, everyone = (defaultdict(set), defaultdict(set)), (set(), set())
    for s, used, i in zip(sentences, vocabulary, inside, strict=True):
        if s.language == language:
            everyone[i].add(s.account)
            for word in used:
                users[i][word].add(s.account)
    scored = []
    for word, who in users[True].items():
        rate = (len(who) + 0.5) / (len(everyone[True]) + 1)
        lift = rate / ((len(users[False][word]) + 0.5) / (len(everyone[False]) + 1))
        if lift >= LIFT and len(who) >= max(3, COMMON * len(everyone[True])):
            if word not in vague() and "'" not in word and not _of_product(word, product):
                scored.append((len(who) * log(lift), word))

    strength_floor = WEAK * max(scored, default=(0, ""))[0]
    # The words most of the group uses lead. When one subject is split between two groups,
    # each group's own phrasing has a higher lift than the shared subject word, but naming
    # the groups after their phrasing would hide that both are about the same thing.
    chosen = []
    for _, word in sorted(scored, key=lambda x: (-len(users[True][x[1]]), -x[0], x[1])):
        twin = next((c for c in chosen if _alike(word, c)), None)
        if twin is None:
            chosen.append(word)
        elif HAN.match(word) and twin not in word and word not in twin:
            joined = twin + word[1:] if twin[-1] == word[0] else word + twin[1:]
            if len(joined) < 4 and len(users[True][word]) > 0.7 * len(users[True][twin]):
                chosen[chosen.index(twin)] = joined
        elif twin in word and len(users[True][word]) > 0.7 * len(users[True].get(twin, ())):
            chosen[chosen.index(twin)] = word  # "anti-cheat" says more than "cheat"
    chosen = [c for c in chosen if not any(c != other and c in other for other in chosen)][:8]
    strength = {word: score for score, word in scored}
    title = [w for w in chosen[:3] if strength.get(w, strength_floor) >= strength_floor]
    naming = {
        s.account
        for s, i in zip(sentences, inside, strict=True)
        if i and s.language == language and any(word in s.text.lower() for word in title)
    }
    if len(naming) < NAMED * len(everyone[True]):
        return "", [], language, []
    name = ", ".join(title)
    main = [w for w in chosen if len(users[True].get(w, ())) >= MAIN * len(everyone[True])]
    return name[:1].upper() + name[1:], chosen, language, main


def _of_product(word: str, product: str) -> bool:
    """Part of the product's own name or its initials, such as GTA."""
    initials = "".join(part[0] for part in product.lower().split())
    return len(word) > 1 and initials.startswith(word) or any(_alike(word, part) for part in words(product))


def _shared(a: list[str], b: list[str]) -> bool:
    """Both groups have a word in common that most of their writers use: one subject."""
    return any(_alike(x, y) for x in a for y in b)


def _overlap(a: list[str], b: list[str]) -> bool:
    shared = sum(any(_alike(x, y) for y in b[:3]) for x in a[:3])
    return _alike(a[0], b[0]) or shared >= 2


def _alike(a: str, b: str) -> bool:
    """Forms of one word: bug and bugs, crashes and crashing, and overlapping Chinese pairs."""
    if HAN.match(a) and HAN.match(b):
        return a in b or b in a or a[-1] == b[0] or b[-1] == a[0]
    return a in b or b in a or len(commonprefix([a, b])) >= min(5, max(4, min(len(a), len(b)) - 1))


def _examples(sentences, inside, closeness, language) -> list[tuple[int, int]]:
    """Three central sentences, each a different text by a different account."""
    # Ones a reader of the name can read come first, then ones long enough to say something.
    order = sorted(
        np.flatnonzero(inside),
        key=lambda i: (
            sentences[i].language != language,
            not 30 <= len(sentences[i].text) <= 200,
            -closeness[i],
        ),
    )
    picked, texts, accounts = [], set(), set()
    for i in order:
        s = sentences[i]
        if s.text.lower() not in texts and s.account not in accounts:
            picked.append((s.review_id, s.position))
            texts.add(s.text.lower())
            accounts.add(s.account)
        if len(picked) == 3:
            break
    return picked


def _sentiment(sentences, inside) -> float | None:
    scores = defaultdict(list)
    for s, i in zip(sentences, inside, strict=True):
        if i and s.sentiment is not None:
            scores[s.account].append(s.sentiment)
    return float(np.mean([np.mean(v) for v in scores.values()])) if scores else None


def words(text: str) -> set[str]:
    """Words in any script. Chinese has no spaces, so pairs of characters stand in for words."""
    text = text.lower().replace("’", "'")
    found = set()
    for part, run in groupby(text, lambda c: c in "'-ー" or unicodedata.category(c)[0] in "LM"):
        run = "".join(run).strip("'-")
        if not part or len(run) < 2:
            continue
        pieces = NO_SPACES.findall(run)
        if not pieces:
            found.add(run)
        for piece in pieces:
            if HAN.match(piece):
                found.update(piece[i : i + 2] for i in range(len(piece) - 1))
            elif piece[0] >= "\u30a0":
                found.add(piece)
    return found
