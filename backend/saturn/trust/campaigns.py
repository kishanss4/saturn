"""Accounts that act together across products.

Accounts that keep reviewing the same products within two days of each other,
or in the same words, are rarer than chance allows. Fans of the same popular
games overlap by chance, so a shared product counts for less the more
reviewers it has, and shuffled data sets the bar. This sees only the products
SATURN has collected.
"""

import math
from collections import defaultdict
from collections.abc import Hashable
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from saturn.trust.signals import NETWORK, Signal

HOURS = 48  # posted this close together on a product
SHARED = 2  # products a pair must both have reviewed
SMALLEST = 4  # accounts in a group
PERCENTILE = 99.9  # of pair weights in shuffled data: the bar a real pair must pass
NULL_PAIRS, FEWEST, MOST = 20_000, 5, 1000  # shuffle until this many pairs, within these counts
WEIGHT = 0.45  # needs a second kind of evidence to become strong


@dataclass(frozen=True)
class Post:
    review_id: int
    author: str | None
    product: int
    written_at: datetime | None


@dataclass
class Campaign:
    number: int
    accounts: int
    products: list[int]
    reviews: list[int]  # the reviews that link the accounts
    since: datetime | None
    until: datetime | None
    wording: list[list[int]]  # reviews among them that are copies of each other

    def as_dict(self) -> dict:
        return {
            **self.__dict__,
            "since": self.since and self.since.isoformat(),
            "until": self.until and self.until.isoformat(),
        }


@dataclass
class _Slots:
    """One entry per account and product: the earliest post, and every review id."""

    names: list[str]
    products: list[int]
    account: np.ndarray
    product: np.ndarray
    hours: np.ndarray  # NaN when the date is unknown
    copy: np.ndarray  # -1 when not a copy of anything
    reviews: list[list[int]]
    times: list[datetime | None]

    @property
    def value(self) -> np.ndarray:
        """What sharing each product is worth: less, the more accounts reviewed it."""
        reviewers = np.bincount(self.product, minlength=len(self.products))
        return 1 / np.log(2 + reviewers)


def find(
    posts: list[Post], copies: dict[int, Hashable] | None = None, seed: int = 0
) -> tuple[list[Campaign], dict[int, tuple[int, Signal]]]:
    """Groups of accounts, and for each review that links them its group number and signal.

    `posts` may span every collected product. `copies` maps a review id to a key
    shared by reviews of the same product that are verbatim or reworded copies.
    """
    slots = _slots(posts, copies or {})
    if slots is None:
        return [], {}
    first, second, weights = _pairs(slots.account, slots.product, slots.hours, slots.copy, slots.value)
    if not len(weights):
        return [], {}
    keep = weights > bar(posts, copies, seed, slots)
    groups = _groups(first[keep], second[keep], len(slots.names))

    found, signals = [], {}
    for members in sorted(groups, key=lambda m: (-len(m), min(m))):
        linked = _linking(members, slots)
        reviews = sorted(r for n in linked for r in slots.reviews[n])
        times = [slots.times[n] for n in linked if slots.times[n]]
        wording = defaultdict(list)
        for n in linked:
            if slots.copy[n] >= 0:
                wording[int(slots.copy[n])].extend(slots.reviews[n])
        campaign = Campaign(
            number=len(found) + 1,
            accounts=len(members),
            products=sorted({slots.products[slots.product[n]] for n in linked}),
            reviews=reviews,
            since=min(times, default=None),
            until=max(times, default=None),
            wording=[sorted(r) for r in wording.values() if len(r) > 1],
        )
        found.append(campaign)
        how = "within 48 hours of each other, or in the same words" if campaign.wording else "within 48 hours"
        for own in _by_account(linked, slots).values():
            signal = Signal(
                "ring",
                NETWORK,
                WEIGHT,
                f"One of {campaign.accounts} accounts that reviewed the same products {how}. "
                f"This account did so on {len(own)} of the group's {len(campaign.products)} products. "
                "SATURN sees only the products it has collected.",
            )
            signals.update({r: (campaign.number, signal) for n in own for r in slots.reviews[n]})
    return found, signals


def pair_weights(
    posts: list[Post], copies: dict[int, Hashable] | None = None
) -> dict[tuple[str, str], float]:
    """The weight of every pair of accounts sharing two or more products."""
    slots = _slots(posts, copies or {})
    if slots is None:
        return {}
    first, second, weights = _pairs(slots.account, slots.product, slots.hours, slots.copy, slots.value)
    return {
        tuple(sorted((slots.names[a], slots.names[b]))): float(w)
        for a, b, w in zip(first.tolist(), second.tolist(), weights, strict=True)
    }


def bar(posts: list[Post], copies: dict[int, Hashable] | None = None, seed: int = 0, slots=None) -> float:
    """The pair weight that only 0.1% of pairs reach when accounts are shuffled across reviews.

    Shuffling keeps how many reviews each account wrote, and each review's
    product, date and wording, but breaks any coordination between accounts.
    """
    if slots is None:
        slots = _slots(posts, copies or {})
    if slots is None:
        return math.inf
    pick = np.random.default_rng(seed)
    pooled, total, value = [], 0, slots.value
    for shuffle in range(MOST):
        account = slots.account[pick.permutation(len(slots.account))]
        # An account dealt the same product twice keeps it once.
        _, kept = np.unique(account * len(slots.products) + slots.product, return_index=True)
        *_, weights = _pairs(account[kept], slots.product[kept], slots.hours[kept], slots.copy[kept], value)
        pooled.append(weights)
        total += len(weights)
        if shuffle + 1 >= FEWEST and total >= NULL_PAIRS:
            break
    pooled = np.concatenate(pooled)
    return float(np.percentile(pooled, PERCENTILE, method="higher")) if len(pooled) else math.inf


def _slots(posts: list[Post], copies: dict[int, Hashable]) -> _Slots | None:
    by_slot: dict[tuple[str, int], list[Post]] = defaultdict(list)
    for post in posts:
        if post.author:  # without a name, nothing says which reviews came from one account
            by_slot[(post.author, post.product)].append(post)
    if not by_slot:
        return None
    names = sorted({author for author, _ in by_slot})
    products = sorted({product for _, product in by_slot})
    name_index = {n: i for i, n in enumerate(names)}
    product_index = {p: i for i, p in enumerate(products)}
    keys: dict[Hashable, int] = {}
    account, product, hours, copy, reviews, times = [], [], [], [], [], []
    for (author, item), group in sorted(by_slot.items()):
        dated = [p.written_at for p in group if p.written_at]
        earliest = min(dated, default=None)
        shared = next((copies[p.review_id] for p in group if p.review_id in copies), None)
        account.append(name_index[author])
        product.append(product_index[item])
        hours.append(earliest.timestamp() / 3600 if earliest else math.nan)
        copy.append(-1 if shared is None else keys.setdefault((item, shared), len(keys)))
        reviews.append(sorted(p.review_id for p in group))
        times.append(earliest)
    return _Slots(
        names, products, np.array(account), np.array(product), np.array(hours), np.array(copy), reviews, times
    )


def _pairs(
    account: np.ndarray, product: np.ndarray, hours: np.ndarray, copy: np.ndarray, value: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pairs of accounts that share SHARED or more products, and their weights.

    A shared product adds its value when the two posted it within HOURS of
    each other, or as copies of each other.
    """
    size = int(account.max()) + 1
    several = np.bincount(account, minlength=size)[account] >= SHARED
    account, product, hours, copy = account[several], product[several], hours[several], copy[several]
    empty = np.zeros(0, np.int64)
    if not len(account):
        return empty, empty, np.zeros(0)
    incidence = coo_matrix((np.ones(len(account)), (account, product)), shape=(size, len(value))).tocsr()
    shared = (incidence @ incidence.T).tocoo()
    candidate = (shared.row < shared.col) & (shared.data >= SHARED)
    first, second = shared.row[candidate].astype(np.int64), shared.col[candidate].astype(np.int64)

    keys, worth = [], []
    order = np.lexsort((hours, product))
    account, product, hours, copy = account[order], product[order], hours[order], copy[order]
    for block in np.split(np.arange(len(order)), np.flatnonzero(np.diff(product)) + 1):
        close = _close(account[block], hours[block], size)
        pairs = np.unique(np.concatenate([close, _same(account[block], copy[block], size)]))
        keys.append(pairs)
        worth.append(np.full(len(pairs), value[product[block[0]]]))
    keys, worth = np.concatenate(keys), np.concatenate(worth)
    if not len(keys):
        return first, second, np.zeros(len(first))
    linked, where = np.unique(keys, return_inverse=True)
    total = np.bincount(where, weights=worth, minlength=len(linked))

    wanted = first * size + second
    found = np.minimum(np.searchsorted(linked, wanted), len(linked) - 1)
    return first, second, np.where(linked[found] == wanted, total[found], 0.0)


def _close(account: np.ndarray, hours: np.ndarray, size: int) -> np.ndarray:
    """Pairs posted within HOURS on one product, as first * size + second. Hours are sorted, NaN last."""
    dated = ~np.isnan(hours)
    account, hours = account[dated], hours[dated]
    ends = np.searchsorted(hours, hours + HOURS, side="right")
    counts = ends - np.arange(len(hours)) - 1
    left = np.repeat(np.arange(len(hours)), counts)
    right = np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts) + left + 1
    return _encode(account[left], account[right], size)


def _same(account: np.ndarray, copy: np.ndarray, size: int) -> np.ndarray:
    """Pairs whose reviews of one product are copies of each other."""
    by_key = defaultdict(list)
    for a, key in zip(account.tolist(), copy.tolist(), strict=True):
        if key >= 0:
            by_key[key].append(a)
    pairs = [pair for members in by_key.values() for pair in combinations(members, 2)]
    if not pairs:
        return np.zeros(0, np.int64)
    left, right = np.array(pairs).T
    return _encode(left, right, size)


def _encode(left: np.ndarray, right: np.ndarray, size: int) -> np.ndarray:
    """A pair of accounts as one number, the lower index first."""
    low, high = np.minimum(left, right).astype(np.int64), np.maximum(left, right).astype(np.int64)
    different = low != high
    return low[different] * size + high[different]


def _by_account(linked: list[int], slots: _Slots) -> dict[int, list[int]]:
    mine = defaultdict(list)
    for n in linked:
        mine[int(slots.account[n])].append(n)
    return mine


def _groups(first: np.ndarray, second: np.ndarray, size: int) -> list[list[int]]:
    """Connected accounts, each linked to at least two others in the group.

    Dropping accounts with a single link removes the chains and stars that
    chance alone produces; a ring of accounts links each to several others.
    """
    alive = np.ones(size, bool)
    while True:
        both = alive[first] & alive[second]
        links = np.bincount(first[both], minlength=size) + np.bincount(second[both], minlength=size)
        still = alive & (links >= 2)
        if (still == alive).all():
            break
        alive = still
    both = alive[first] & alive[second]
    graph = coo_matrix((np.ones(both.sum()), (first[both], second[both])), shape=(size, size))
    _, labels = connected_components(graph, directed=False)
    members = defaultdict(list)
    for node in np.flatnonzero(alive).tolist():
        members[labels[node]].append(node)
    return [m for m in members.values() if len(m) >= SMALLEST]


def _linking(members: list[int], slots: _Slots) -> list[int]:
    """The members' slots on products where another member posted close by, or in the same words."""
    mine = defaultdict(dict)
    for n in np.flatnonzero(np.isin(slots.account, members)).tolist():
        mine[int(slots.account[n])][int(slots.product[n])] = n
    linked = set()
    for a, b in combinations(members, 2):
        for product in mine[a].keys() & mine[b].keys():
            m, n = mine[a][product], mine[b][product]
            close = abs(slots.hours[m] - slots.hours[n]) <= HOURS
            if close or slots.copy[m] >= 0 and slots.copy[m] == slots.copy[n]:
                linked.update((m, n))
    return sorted(linked)
