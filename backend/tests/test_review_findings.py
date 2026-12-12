"""One test per defect found in docs/agents/01-backend-review.md."""

from datetime import UTC, datetime, timedelta

import pytest

from saturn.trust import ai_text, copies, score, text, timing
from saturn.trust.signals import COPIED, MACHINE, REVIEWER, TEXT, Item, Signal

START = datetime(2026, 1, 1, tzinfo=UTC)


def tier(signals: list[Signal]) -> str:
    return score.combine(signals)[1]


def many(body: str, count: int) -> list[Item]:
    return [Item(n, body, author=f"a{n}") for n in range(count)]


def test_a_stock_phrase_is_never_strong_alone():
    _, signals = copies.find(many("One of the best games I have ever played", 30))
    assert tier([signals[0][1]]) != score.STRONG


def test_a_long_copied_text_is_strong_alone():
    body = (
        "I bought this for my brother and he has not put it down since, the battery easily lasts the whole "
        "day, the screen is bright and the camera takes wonderful pictures even at night"
    )
    _, signals = copies.find(many(body, 3))
    assert tier([signals[0][1]]) == score.STRONG


def test_checklists_with_different_answers_are_not_copies():
    def sheet(good: int) -> str:
        options = ["Terrible graphics", "Average graphics", "Lovely graphics", "Better than reality graphics"]
        return "\n".join(f"{'☑' if n == good else '☐'} {option}" for n, option in enumerate(options))

    items = [Item(n, sheet(n % 4), author=f"a{n}") for n in range(8)]
    assert copies.find(items) == ([], {})


def test_machine_text_cannot_push_two_weak_families_over_the_line():
    weak = [Signal("link", TEXT, 0.25, ""), Signal("barely_used", REVIEWER, 0.3, "")]
    assert tier(weak) == score.SOME
    assert tier([*weak, Signal("ai_text", MACHINE, 0.3, "")]) == score.SOME


def test_machine_text_does_not_lower_a_strong_case():
    strong = [Signal("copied_text", COPIED, 0.75, "")]
    assert tier([*strong, Signal("ai_text", MACHINE, 0.3, "")]) == score.STRONG


@pytest.mark.parametrize(
    "body",
    [
        "Support promised to contact me and never did",
        "The telegram missions are great fun",
        "Devs give free skins every season, which is generous",
        "They fixed it and emailed me the same day.",
        "I saw this on reddit.com and bought it",
    ],
)
def test_ordinary_sentences_are_not_adverts(body):
    assert not {s.code for s in text.check(Item(1, body))} & {"promotion", "contact"}


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ("Buy cheap keys at cheapkeys.com", "link"),
        ("contact me on telegram: @fastboost", "contact"),
        ("telegram @fastboost for cheap rank", "contact"),
        ("Write to seller@example.com for a deal", "contact"),
        ("Get free skins here, claim your free skins now", "promotion"),
    ],
)
def test_adverts_are_noticed(body, code):
    assert code in {s.code for s in text.check(Item(1, body))}


def daily(days: range, per_day: int, rating: float = 1.0, first_id: int = 0) -> list[Item]:
    return [
        Item(first_id + d * 1000 + n, "x", rating=rating, written_at=START + timedelta(days=d, hours=3))
        for d in days
        for n in range(per_day)
    ]


def test_days_nobody_collected_are_not_quiet_days():
    items = daily(range(0, 8), 40) + daily(range(90, 98), 40)
    covered = [
        (START, START + timedelta(days=8)),
        (START + timedelta(days=90), START + timedelta(days=98)),
    ]
    assert timing.find(items, covered) == ([], {})


def test_a_long_review_bomb_stays_negative():
    items = daily(range(0, 30), 2) + daily(range(30, 42), 200, rating=0.0, first_id=1_000_000)
    surges, signals = timing.find(items, [(START, START + timedelta(days=42))])
    assert len(surges) == 12
    assert {s.direction for s in surges} == {"negative"}
    assert len(signals) == 12 * 200


def test_steady_busy_product_has_no_surge():
    items = daily(range(0, 30), 40)
    assert timing.find(items, [(START, START + timedelta(days=30))]) == ([], {})


def test_pasted_spanish_is_not_judged_as_english():
    body = "Este producto es muy bueno y lo uso todos los dias para trabajar en casa con mi familia " * 4
    assert ai_text.why_skipped(Item(1, body)) == "only English text can be checked."
