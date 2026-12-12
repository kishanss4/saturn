import random
from datetime import UTC, datetime, timedelta

import pytest

from saturn.trust import ai_text, copies, engine, reviewer, score, text, timing
from saturn.trust.signals import COPIED, MACHINE, REVIEWER, TEXT, Item, Signal

START = datetime(2026, 1, 1, tzinfo=UTC)
MONTH = [(START, START + timedelta(days=30))]
PITCH = "This product completely changed my daily routine and I would recommend it to everyone I know"


def codes(item: Item) -> set[str]:
    return {signal.code for signal in text.check(item)}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Use my code SAVE20 at checkout", "promotion"),
        ("Free skins for everyone, check my profile", "promotion"),
        ("Refund problems? WhatsApp +1 555 0100", "contact"),
        ("More at https://example.com/deal", "link"),
        ("I received this for free in exchange for an honest review", "incentive"),
        ("⣿⣿⣿⡿⠛⠛⠛⠿⣿⣿" * 6, "filler"),
        ("buy " * 25, "filler"),
    ],
)
def test_spam_text_is_noticed(body, expected):
    assert expected in codes(Item(1, body))


@pytest.mark.parametrize(
    "body",
    [
        "good",
        "Worst purchase ever. Broke in 2 days, support ignored me!!!",
        "10/10 would recommend, the battery lasts about 12 hours.",
        "这个产品非常好，我很喜欢它的设计和质量，强烈推荐给大家，物流也很快，包装完好，客服态度也很好，下次还会再来购买的。",
        "बहुत अच्छा उत्पाद है, मुझे यह पसंद आया और मैं इसे सभी को सुझाऊंगा, गुणवत्ता शानदार है।",
        "I got free shipping and it arrived early. The free demo convinced me to buy.",
    ],
)
def test_ordinary_reviews_raise_nothing(body):
    assert codes(Item(1, body)) == set()


def test_mismatch_needs_a_confident_reading():
    body = "this game ruined my life and I hate every single minute of it"
    sure = Item(1, body, rating=1.0, sentiment=-0.95, sentiment_confidence=0.97)
    unsure = Item(1, body, rating=1.0, sentiment=-0.95, sentiment_confidence=0.6)
    assert "rating_mismatch" in codes(sure)
    assert "rating_mismatch" not in codes(unsure)


def test_copies_by_different_accounts_form_one_cluster():
    items = [Item(n, PITCH + ("!" * n), author=f"a{n}", written_at=START) for n in range(5)]
    items.append(Item(9, "The battery died after a month and nobody answered my emails about it", author="z"))
    clusters, signals = copies.find(items)
    assert [sorted(c.reviews) for c in clusters] == [[0, 1, 2, 3, 4]]
    assert clusters[0].authors == 5
    assert 9 not in signals


def test_one_person_repeating_themselves_is_not_a_group():
    assert copies.find([Item(n, PITCH, author="same") for n in range(5)]) == ([], {})


def test_copies_without_account_names_are_never_strong():
    """The source may be showing one person's report five times."""
    items = [Item(n, PITCH, written_at=START + timedelta(days=n)) for n in range(5)]
    clusters, signals = copies.find(items)
    assert clusters[0].authors is None
    assert "does not say whether different people" in signals[0][1].detail
    assert {v.tier for v in engine.assess(items).verdicts.values()} == {"some"}


def test_a_lone_review_without_an_account_name_is_not_a_copy():
    other = "The battery died after a month and nobody answered my emails about it"
    assert copies.find([Item(1, PITCH), Item(2, other)]) == ([], {})


def test_reports_typed_by_agency_staff_are_not_copies():
    form = (
        "The contact owns a 2022 Tesla Model 3. The contact stated while driving {} MPH, the vehicle "
        "experienced phantom braking. The vehicle was not diagnosed nor repaired by a mechanic or dealer."
        " The manufacturer was not made aware of the failure. The failure mileage was approximately {}."
    )
    own = [Item(n, form.format(60 + n, 900 * n), meta={"typed_by_staff": True}) for n in range(1, 9)]
    assert copies.find(own) == ([], {})
    assert "staff" in ai_text.why_skipped(own[0])


def test_short_common_phrases_are_not_copies():
    assert copies.find([Item(n, "Great game, love it", author=f"a{n}") for n in range(50)]) == ([], {})


def test_rapid_posting():
    burst = [Item(n, "x", author="a", written_at=START + timedelta(minutes=n)) for n in range(4)]
    slow = [Item(10 + n, "x", author="b", written_at=START + timedelta(hours=n)) for n in range(4)]
    assert set(reviewer.rapid_posting(burst + slow)) == {0, 1, 2, 3}


def steady(days: int, per_day: int, positive: float) -> list[Item]:
    pick = random.Random(0)
    return [
        Item(d * 1000 + n, "x", rating=float(pick.random() < positive), written_at=START + timedelta(days=d))
        for d in range(days)
        for n in range(per_day)
    ]


def test_review_bomb_is_found_and_named():
    items = steady(30, 5, 0.9)
    bomb = START + timedelta(days=20)
    items += [Item(90_000 + n, "x", rating=0.0, written_at=bomb) for n in range(60)]
    surges, signals = timing.find(items, MONTH)
    assert [(s.day, s.direction) for s in surges] == [(bomb.date(), "negative")]
    flagged = [i for i in items if i.id in signals]
    assert len(flagged) >= 60 and all(i.rating == 0.0 for i in flagged)


def test_busy_day_with_the_usual_mix_accuses_nobody():
    items = steady(30, 5, 0.9)
    busy = START + timedelta(days=20)
    items += [Item(90_000 + n, "x", rating=float(n % 10 != 0), written_at=busy) for n in range(60)]
    surges, signals = timing.find(items, MONTH)
    assert [s.direction for s in surges] == ["mixed"]
    assert signals == {}


def test_steady_reviews_have_no_surge():
    assert timing.find(steady(30, 40, 0.8), MONTH) == ([], {})


def signal(family: str, weight: float) -> Signal:
    return Signal("s", family, weight, "")


def test_machine_text_alone_is_never_strong():
    assert score.combine([signal(MACHINE, 0.99)])[1] == score.SOME


def test_machine_text_does_not_corroborate_a_single_other_family():
    assert score.combine([signal(MACHINE, 0.9), signal(REVIEWER, 0.5)])[1] == score.SOME


def test_two_independent_families_can_be_strong():
    assert score.combine([signal(TEXT, 0.6), signal(REVIEWER, 0.3)]) == (72, score.STRONG)


def test_signals_in_one_family_do_not_add_up():
    assert score.combine([signal(TEXT, 0.5), signal(TEXT, 0.5), signal(TEXT, 0.5)]) == (50, score.SOME)


def test_wide_copying_is_strong_alone():
    assert score.combine([signal(COPIED, 0.75)]) == (75, score.STRONG)


def test_nothing_found():
    assert score.combine([]) == (0, score.CLEAR)
