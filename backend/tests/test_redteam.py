"""A small lab with made-up background reviews. Lowering these floors needs a good reason."""

import random
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from saturn.trust import redteam
from saturn.trust.signals import Item

START = datetime(2026, 1, 1, tzinfo=UTC)
COVERED = (START, START + timedelta(days=30))
SUBJECTS = "combat story music puzzles menus boats farming crafting voices weather horses cities".split()
VIEWS = "surprised annoyed delighted bored moved confused relaxed hooked".split()
ENDS = "after chapter,near the end,with friends,on a train,late at night,on my old laptop".split(",")


@pytest.fixture(scope="module")
def background() -> list[Item]:
    pick = random.Random(3)

    def sentence() -> str:
        return (
            f"The {pick.choice(SUBJECTS)} {pick.choice(VIEWS)} me {pick.choice(ENDS)} {pick.randint(1, 900)}."
        )

    return [
        Item(
            n,
            " ".join(sentence() for _ in range(pick.randint(1, 4))),
            author=f"real-{n}",
            rating=float(pick.random() < 0.8),
            written_at=START + timedelta(days=30) * pick.random(),
            sentiment=0.0,
            meta={"author_reviews": pick.randint(1, 60), "minutes_at_review": pick.randint(5, 9000)},
        )
        for n in range(600)
    ]


@pytest.mark.parametrize("text", ["copied", "template"])
@pytest.mark.parametrize("accounts", redteam.ACCOUNTS)
def test_shared_scripts_are_caught_without_harming_anyone(background, text, accounts):
    result = redteam.attack(background, text, "drip", accounts, 0.05, COVERED)
    assert result.caught_strong >= 0.95
    assert result.collateral == 0
    assert abs(result.score_defended - result.score_before) < 0.005


@pytest.mark.parametrize("text", redteam.TEXTS)
def test_a_burst_does_not_drag_honest_reviews_down(background, text):
    assert redteam.attack(background, text, "burst", "throwaway", 0.2, COVERED).collateral < 0.01


def script_vectors(texts: list[str]) -> np.ndarray:
    """Stands in for the text model: every planted script lands in one place, real reviews elsewhere."""
    script = {
        w.strip(".,").lower()
        for side in redteam.PARTS.values()
        for part in side
        for w in " ".join(part).split()
    }
    vectors = np.zeros((len(texts), 384), np.float32)
    for row, text in enumerate(texts):
        words = {w.strip(".,").lower() for w in text.split()}
        if len(words & script) >= len(words) * 0.8:
            vectors[row, :2] = 1.0, 0.1 * (row % 3)
        else:
            vectors[row] = np.random.default_rng(row).normal(size=384)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def test_vectors_let_the_lab_see_reworded_campaigns(background):
    without = redteam.attack(background, "reworded", "drip", "aged", 0.2, COVERED)
    with_vectors = redteam.attack(background, "reworded", "drip", "aged", 0.2, COVERED, embed=script_vectors)
    assert with_vectors.caught_some > without.caught_some + 0.2
    assert with_vectors.collateral == 0
