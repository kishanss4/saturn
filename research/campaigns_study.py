"""Accounts acting together across products: made-up worlds first, then the real database.

    python research/campaigns_study.py          both
    python research/campaigns_study.py real     the real database only

Made-up worlds: 2,000 accounts on 50 products, popular products far more often,
random times over 90 days, with and without a planted ring. The real run reads
every named review in the local database (read-only) and prints every pair of
accounts sharing two or more products, the bar from shuffled data, and every
group found.
"""

import sys
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from sqlalchemy import select

from saturn.db.models import Review, Subject
from saturn.db.session import open_session
from saturn.trust import campaigns, copies, reworded
from saturn.trust.campaigns import Post
from saturn.trust.signals import Item

sys.path.insert(0, str(Path(__file__).parent))
from vectors import vectors  # noqa: E402

START = datetime(2026, 1, 1, tzinfo=UTC)


def world(seed: int, accounts: int = 2000, products: int = 50, days: int = 90) -> list[Post]:
    rng = np.random.default_rng(seed)
    popularity = 1 / (np.arange(products) + 3)
    posts = []
    for account in range(accounts):
        for product in rng.choice(
            products, min(1 + rng.poisson(1.5), products), replace=False, p=popularity / popularity.sum()
        ):
            posts.append(
                Post(
                    len(posts),
                    f"account-{account}",
                    int(product),
                    START + timedelta(days=days * rng.random()),
                )
            )
    return posts


def ring(posts: list[Post], size: int, products: list[int], seed: int, hours: float = 40) -> list[Post]:
    rng = np.random.default_rng(seed)
    planted = []
    for product in products:
        start = START + timedelta(days=80 * rng.random())
        for member in range(size):
            when = start + timedelta(hours=hours * rng.random())
            planted.append(Post(10**9 + len(planted), f"ring-{member}", product, when))
    return posts + planted


def synthetic() -> None:
    false = [len(campaigns.find(world(seed=1000 + n))[0]) for n in range(200)]
    print(f"200 random worlds, no ring: {sum(false)} groups in all, in {sum(f > 0 for f in false)} worlds")

    cases = [
        ("8 accounts, 5 mid-popular products", 8, [12, 17, 23, 31, 40], 40),
        ("8 accounts, the 5 most popular products", 8, [0, 1, 2, 3, 4], 40),
        ("4 accounts, 5 mid-popular products", 4, [12, 17, 23, 31, 40], 40),
        ("8 accounts, 3 mid-popular products", 8, [12, 23, 40], 40),
        ("8 accounts, 2 mid-popular products", 8, [12, 40], 40),
        ("8 accounts, 5 products, spread over 5 days", 8, [12, 17, 23, 31, 40], 120),
    ]
    for name, size, products, hours in cases:
        found = extra = false_groups = 0
        for n in range(100):
            result, _ = campaigns.find(ring(world(seed=n), size, products, seed=n, hours=hours))
            members = [c for c in result if any(r >= 10**9 for r in c.reviews)]
            if members and len({r for r in members[0].reviews if r >= 10**9}) == size * len(products):
                found += 1
                extra += members[0].accounts - size
            false_groups += len(result) - len(members)
        print(
            f"{name}: ring found whole in {found} of 100; outsiders pulled in {extra}; "
            f"other groups {false_groups}"
        )


def real() -> None:
    with open_session() as session:
        names = {s.id: s.name for s in session.scalars(select(Subject))}
        rows = session.execute(
            select(
                Review.id, Review.author_hash, Review.subject_id, Review.written_at, Review.body, Review.meta
            )
            .where(Review.author_hash.is_not(None))
            .order_by(Review.id)
        ).all()
    posts = [Post(r.id, r.author_hash, r.subject_id, r.written_at) for r in rows]
    by_product = defaultdict(list)
    for r in rows:
        by_product[r.subject_id].append(
            Item(r.id, r.body, r.author_hash, written_at=r.written_at, meta=r.meta)
        )
    shared = {}
    for items in by_product.values():
        _, verbatim = copies.find(items)
        _, rewritten = reworded.find(items, vectors([i.text for i in items]))
        shared.update({review_id: ("copied", number) for review_id, (number, _) in verbatim.items()})
        shared.update({review_id: ("reworded", number) for review_id, (number, _) in rewritten.items()})

    accounts = defaultdict(set)
    for post in posts:
        accounts[post.author].add(post.product)
    several = {a for a, p in accounts.items() if len(p) >= 2}
    weights = campaigns.pair_weights(posts, shared)
    bar = campaigns.bar(posts, shared)
    print(
        f"\nReal database: {len(posts)} named reviews, {len(accounts)} accounts, "
        f"{len(several)} with 2 or more products, {len(weights)} pairs sharing 2 or more products"
    )
    print(f"Bar from shuffled data (99.9th percentile of pair weights): {bar:.3f}")
    when = {(p.author, p.product): p for p in posts}
    for (a, b), weight in sorted(weights.items(), key=lambda kv: -kv[1]):
        common = sorted(accounts[a] & accounts[b])
        gaps = []
        for product in common:
            x, y = when[(a, product)], when[(b, product)]
            hours = abs((x.written_at - y.written_at).total_seconds()) / 3600
            same = " same words" if shared.get(x.review_id, 1) == shared.get(y.review_id, 2) else ""
            gaps.append(f"{names[product][:20]} {hours:.0f}h apart{same}")
        print(f"  {weight:.3f} {'ABOVE' if weight > bar else 'below'}  {a[:8]} {b[:8]}: {'; '.join(gaps)}")
    found, signals = campaigns.find(posts, shared)
    print(f"Groups found: {len(found)}")
    for campaign in found:
        print(f"  {campaign.as_dict()}")


if __name__ == "__main__":
    if sys.argv[1:] != ["real"]:
        synthetic()
    real()
