"""Accounts acting together across products."""

import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from saturn.trust import campaigns, score
from saturn.trust.campaigns import Post
from saturn.trust.signals import COPIED, NETWORK, Signal

START = datetime(2026, 1, 1, tzinfo=UTC)
RING = [f"ring-{n}" for n in range(8)]


def world(seed: int, accounts: int = 2000, products: int = 50, days: int = 90) -> list[Post]:
    """Random accounts: a few products each, popular products far more often, at random times."""
    rng = np.random.default_rng(seed)
    popularity = 1 / (np.arange(products) + 3)
    posts = []
    for account in range(accounts):
        count = min(1 + rng.poisson(1.5), products)
        for product in rng.choice(products, count, replace=False, p=popularity / popularity.sum()):
            when = START + timedelta(days=days * rng.random())
            posts.append(Post(len(posts), f"account-{account}", int(product), when))
    return posts


def ring(posts: list[Post], members: list[str], products: list[int], seed: int = 0) -> list[Post]:
    """Each member reviews each product within 40 hours of the others."""
    rng = np.random.default_rng(seed)
    planted = []
    for product in products:
        start = START + timedelta(days=80 * rng.random())
        for member in members:
            planted.append(
                Post(10**9 + len(planted), member, product, start + timedelta(hours=40 * rng.random()))
            )
    return posts + planted


def test_a_planted_ring_is_found_among_2000_random_accounts():
    """An honest account that happened to review two of the ring's products in the same days may join."""
    posts = ring(world(seed=1), RING, [12, 17, 23, 31, 40])
    found, signals = campaigns.find(posts)
    assert len(found) == 1
    assert 8 <= found[0].accounts <= 9
    assert sorted(found[0].products) == [12, 17, 23, 31, 40]
    assert {p.review_id for p in posts if p.author in RING} <= set(signals)
    assert len(signals) <= 40 + 5


def test_random_accounts_rarely_form_a_group():
    assert sum(len(campaigns.find(world(seed=100 + n))[0]) for n in range(20)) <= 1


def test_three_accounts_are_not_a_campaign():
    posts = ring(world(seed=2), RING[:3], [12, 17, 23, 31, 40])
    assert not [review_id for review_id in campaigns.find(posts)[1] if review_id >= 10**9]


def test_accounts_without_names_are_left_out():
    posts = [Post(p.review_id, None, p.product, p.written_at) for p in ring([], RING, [1, 2, 3, 4, 5])]
    assert campaigns.find(posts) == ([], {})


def pair(times_a, times_b, others=0):
    """Accounts a and b on products 1 and 2; `others` more accounts reviewed each product."""
    posts = [
        Post(n, "a", product, time) for n, (product, time) in enumerate(zip((1, 2), times_a, strict=True))
    ]
    posts += [
        Post(10 + n, "b", product, time)
        for n, (product, time) in enumerate(zip((1, 2), times_b, strict=True))
    ]
    posts += [Post(100 + n, f"o{n}", 1 + n % 2, START + timedelta(days=200)) for n in range(2 * others)]
    return posts


def test_shared_products_count_only_when_posted_within_48_hours():
    close = [START, START + timedelta(days=30)]
    weights = campaigns.pair_weights(pair(close, [t + timedelta(hours=47) for t in close]))
    assert weights[("a", "b")] == pytest.approx(2 / math.log(4))

    one_late = [close[0] + timedelta(hours=47), close[1] + timedelta(hours=49)]
    assert campaigns.pair_weights(pair(close, one_late))[("a", "b")] == pytest.approx(1 / math.log(4))


def test_popular_products_count_for_less():
    close = [START, START + timedelta(days=30)]
    weights = campaigns.pair_weights(pair(close, close, others=98))
    assert weights[("a", "b")] == pytest.approx(2 / math.log(102))


def test_reworded_copies_count_even_weeks_apart():
    posts = pair([START, START], [START + timedelta(days=20)] * 2)
    assert campaigns.pair_weights(posts)[("a", "b")] == 0
    copied = {0: "x", 10: "x", 1: "y", 11: "y"}
    assert campaigns.pair_weights(posts, copied)[("a", "b")] == pytest.approx(2 / math.log(4))


def test_one_shared_product_is_not_a_pair():
    posts = [Post(1, "a", 1, START), Post(2, "b", 1, START), Post(3, "a", 2, START), Post(4, "b", 3, START)]
    assert campaigns.pair_weights(posts) == {}


def test_only_the_reviews_that_link_the_ring_are_flagged():
    posts = ring(world(seed=3), RING, [12, 17, 23, 31, 40])
    posts.append(Post(5 * 10**9, RING[0], 2, START + timedelta(days=60)))  # alone, on another product
    _, signals = campaigns.find(posts)
    assert 5 * 10**9 not in signals
    assert len(signals) == 40


def test_a_ring_alone_is_not_strong_but_with_rewording_it_is():
    posts = ring(world(seed=4), RING, [12, 17, 23, 31, 40])
    _, signals = campaigns.find(posts)
    signal = next(iter(signals.values()))[1]
    assert signal.family == NETWORK
    assert score.combine([signal])[1] == score.SOME
    assert score.combine([signal, Signal("reworded", COPIED, 0.45, "")])[1] == score.STRONG
