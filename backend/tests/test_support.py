from datetime import UTC, date, datetime, timedelta

from saturn.safety.hazards import Hazard
from saturn.safety.records import EXACT, POSSIBLE, Record
from saturn.safety.support import Fact, levels

START = datetime(2026, 1, 1, tzinfo=UTC)


def report(
    number: int, day: float | None = 0, author: str | None = "own", sentence=None, category="fire", **fact
):
    """One hazard and the facts about its review; every account and sentence differs unless given."""
    author = f"account-{number}" if author == "own" else author
    written_at = None if day is None else START + timedelta(days=day)
    return (
        Hazard(number, category, sentence or f"Unit {number} caught fire.", 0.9),
        Fact(number, author=author, written_at=written_at, **fact),
    )


def level(*reports, records=()) -> str:
    return group(*reports, records=records).level


def group(*reports, records=()):
    hazards, facts = zip(*reports, strict=True)
    [found] = levels(list(hazards), list(facts), list(records))
    return found


def recall(categories=("fire",), match=EXACT):
    return Record("NHTSA", "26V1", date(2026, 1, 1), "Recall", "", list(categories), "https://x.test", match)


def test_three_accounts_over_seven_days_is_repeated():
    assert level(report(1, 0), report(2, 3), report(3, 7)) == "repeated"


def test_two_accounts_are_single():
    assert level(report(1, 0), report(2, 30)) == "single"


def test_just_under_seven_days_is_single():
    assert level(report(1, 0), report(2, 3), report(3, 6.99)) == "single"


def test_one_account_repeating_itself_counts_once():
    assert level(report(1, 0, "a"), report(2, 5, "a"), report(3, 9, "a"), report(4, 9, "b")) == "single"


def test_one_patient_account_cannot_stretch_a_burst():
    assert level(report(1, 0, "a"), report(2, 0, "b"), report(3, 0, "c"), report(4, 30, "a")) == "single"


def test_one_planted_hazard_stays_single_but_visible():
    found = group(report(1))
    assert (found.level, found.review_ids) == ("single", [1])


def test_copied_planted_hazard_stays_single():
    assert level(*(report(n, n * 3, cluster=1) for n in range(6))) == "single"


def test_short_copies_below_the_copy_check_stay_single():
    copies = [report(n, n * 3, sentence="It caught fire" + "!" * n) for n in range(6)]
    assert level(*copies) == "single"


def test_strongly_flagged_reviews_do_not_count():
    assert level(report(1, 0), report(2, 5), report(3, 9, tier="strong")) == "single"
    assert level(report(1, 0), report(2, 5), report(3, 9, tier="some")) == "repeated"


def test_planting_copies_does_not_silence_real_reports():
    real = [report(1, 0), report(2, 5), report(3, 9)]
    assert level(*real, report(4, 1, cluster=1), report(5, 1, cluster=1)) == "repeated"


def test_undated_reports_do_not_count_towards_repeated():
    assert level(report(1, 0), report(2, 9), report(3, None)) == "single"


def test_sources_without_accounts_count_reports_and_say_so():
    found = group(*(report(n, n * 5, author=None) for n in range(3)))
    assert (found.level, found.independent, found.counted) == ("repeated", 3, "reports")
    assert group(report(1)).counted == "accounts"


def test_exact_recall_for_the_same_category_is_official():
    found = group(report(1), records=[recall()])
    assert (found.level, found.record_ids) == ("official", ["26V1"])


def test_recall_for_another_category_changes_nothing():
    assert level(report(1), records=[recall(["choking"])]) == "single"


def test_possible_match_is_shown_but_does_not_escalate():
    found = group(report(1), records=[recall(match=POSSIBLE)])
    assert (found.level, found.possible_record_ids) == ("single", ["26V1"])


def test_groups_are_ordered_by_support_then_size():
    reports = [report(1, category="shock"), *(report(n, n * 5, category="crash") for n in range(2, 6))]
    hazards, facts = zip(*reports, strict=True)
    assert [g.category for g in levels(list(hazards), list(facts), [])] == ["crash", "shock"]
