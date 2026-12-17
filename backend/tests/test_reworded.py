"""Reworded copies. Fixed vectors stand in for the text model, so no weights are needed."""

import numpy as np
import pytest

from saturn.trust import reworded, score
from saturn.trust.signals import COPIED, REVIEWER, TEXT, Item, Signal

SIZE = 384
LONG = "The levels kept surprising me and the music fits every scene, so I played it twice in one week"
SHORT = "Loved the music and the levels, played it twice"


def toward(base: int, own: int, similarity: float) -> np.ndarray:
    """Any two vectors with the same base and different `own` have this similarity."""
    vector = np.zeros(SIZE, np.float32)
    vector[base], vector[own] = np.sqrt(similarity), np.sqrt(1 - similarity)
    return vector


def turned(angle: float) -> np.ndarray:
    vector = np.zeros(SIZE, np.float32)
    vector[0], vector[1] = np.cos(angle), np.sin(angle)
    return vector


def test_reviews_by_different_accounts_saying_the_same_form_one_group():
    items = [Item(n, LONG, author=f"a{n}") for n in range(4)] + [Item(9, LONG, author="z")]
    vectors = np.stack([toward(0, n + 1, 0.97) for n in range(4)] + [toward(5, 6, 0.97)])
    groups, signals = reworded.find(items, vectors)
    assert [sorted(g.reviews) for g in groups] == [[0, 1, 2, 3]]
    assert groups[0].authors == 4
    assert set(signals) == {0, 1, 2, 3}
    assert {number for number, _ in signals.values()} == {groups[0].number}


def test_reviews_that_say_different_things_stay_apart():
    items = [Item(n, LONG, author=f"a{n}") for n in range(5)]
    vectors = np.stack([toward(0, n + 1, 0.5) for n in range(5)])
    assert reworded.find(items, vectors) == ([], {})


def test_the_threshold_decides():
    items = [Item(1, LONG, author="a"), Item(2, LONG, author="b")]
    above = np.stack([toward(0, 1, reworded.SIMILAR + 0.002), toward(0, 2, reworded.SIMILAR + 0.002)])
    below = np.stack([toward(0, 1, reworded.SIMILAR - 0.002), toward(0, 2, reworded.SIMILAR - 0.002)])
    assert [g.reviews for g in reworded.find(items, above)[0]] == [[1, 2]]
    assert reworded.find(items, below) == ([], {})


def test_one_account_rewording_itself_is_not_a_group():
    items = [Item(n, LONG, author="same") for n in range(4)]
    vectors = np.stack([toward(0, n + 1, 0.99) for n in range(4)])
    assert reworded.find(items, vectors) == ([], {})


def test_reviews_without_account_names_are_not_grouped():
    """Nothing says they came from different people."""
    items = [Item(n, LONG) for n in range(4)]
    vectors = np.stack([toward(0, n + 1, 0.99) for n in range(4)])
    assert reworded.find(items, vectors) == ([], {})


def test_short_reviews_are_left_out():
    """Fifteen words or more: short praise is said the same way by thousands."""
    items = [Item(n, SHORT, author=f"a{n}") for n in range(4)]
    vectors = np.stack([toward(0, n + 1, 0.99) for n in range(4)])
    assert reworded.find(items, vectors) == ([], {})


def test_staff_typed_reports_and_ticked_templates_are_left_out():
    form = "☑ Great ☐ Good ☐ Bad ☐ Awful. ☑ Story ☐ Graphics ☐ Sound. ☐ Short ☑ Long ☐ Endless. Words to fill"
    items = [Item(n, LONG, author=f"a{n}", meta={"typed_by_staff": True}) for n in range(3)]
    items += [Item(n + 3, form, author=f"b{n}") for n in range(3)]
    vectors = np.stack([toward(0, n + 1, 0.99) for n in range(6)])
    assert reworded.find(items, vectors) == ([], {})


def test_a_chain_of_close_pairs_is_one_group():
    """As with verbatim copies: A is close to B and B to C, though A and C are further apart."""
    step = np.arccos(reworded.SIMILAR + 0.01)
    items = [Item(n, LONG, author=f"a{n}") for n in range(3)]
    vectors = np.stack([turned(0), turned(step), turned(2 * step)])
    assert float(vectors[0] @ vectors[2]) < reworded.SIMILAR
    assert [sorted(g.reviews) for g in reworded.find(items, vectors)[0]] == [[0, 1, 2]]


def test_vectors_must_match_the_reviews():
    with pytest.raises(ValueError, match="one vector per review"):
        reworded.find([Item(1, LONG, author="a")], np.zeros((2, SIZE), np.float32))


@pytest.mark.parametrize("accounts", [2, 3, 5, 20])
def test_rewording_alone_is_never_strong(accounts):
    items = [Item(n, LONG, author=f"a{n}") for n in range(accounts)]
    vectors = np.stack([toward(0, n + 1, 0.99) for n in range(accounts)])
    _, signals = reworded.find(items, vectors)
    signal = signals[0][1]
    assert signal.family == COPIED
    assert score.combine([signal])[1] == score.SOME


@pytest.mark.parametrize("other", [Signal("barely_used", REVIEWER, 0.3, ""), Signal("link", TEXT, 0.3, "")])
def test_rewording_with_a_second_kind_of_evidence_is_strong(other):
    items = [Item(n, LONG, author=f"a{n}") for n in range(3)]
    vectors = np.stack([toward(0, n + 1, 0.99) for n in range(3)])
    signal = reworded.find(items, vectors)[1][0][1]
    assert score.combine([signal, other])[1] == score.STRONG
