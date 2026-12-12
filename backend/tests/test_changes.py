from datetime import date, timedelta

import numpy as np
import pytest

from saturn.understand.changes import Day, daily, find, moved, report
from saturn.understand.score import score

START = date(2026, 1, 1)


def series(rng, shares, per_day=20) -> list[Day]:
    """One day per share. Counts vary from day to day, and some days are nearly empty."""
    totals = rng.poisson(per_day * rng.uniform(0.1, 2, len(shares)))
    return [
        Day(START + timedelta(n), int(rng.binomial(total, share)), int(total))
        for n, (share, total) in enumerate(zip(shares, totals, strict=True))
    ]


def test_a_planted_drop_is_dated_within_three_days():
    for seed in range(20):
        changes = find(series(np.random.default_rng(seed), [0.85] * 35 + [0.55] * 25))
        assert len(changes) == 1
        assert abs((changes[0].day - START).days - 35) <= 3
        assert changes[0].after < changes[0].before


@pytest.mark.parametrize("per_day", [3, 8, 60])
def test_noise_rarely_gives_a_change(per_day):
    alarms = 0
    for seed in range(200):
        rng = np.random.default_rng(seed)
        # Real days differ by more than chance alone, so the share itself wobbles.
        alarms += bool(find(series(rng, rng.beta(14, 6, 60), per_day)))
    assert alarms <= 6  # 1% is expected, and 6 in 200 has odds under 1 in 200


def test_a_fall_and_a_recovery_are_two_changes():
    changes = find(series(np.random.default_rng(1), [0.9] * 25 + [0.5] * 25 + [0.9] * 25, 40))
    assert [round((c.day - START).days, -1) for c in changes] in ([20, 50], [30, 50])
    assert changes[0].after == changes[1].before  # the same stretch, described once


def test_no_more_than_four_changes_are_reported():
    steps = [share for share in (0.97, 0.82, 0.67, 0.52, 0.37, 0.22, 0.07) for _ in range(15)]
    assert len(find(series(np.random.default_rng(2), steps, 80))) == 4


def test_one_terrible_day_is_not_a_lasting_change():
    days = series(np.random.default_rng(3), [0.8] * 40)
    days[20] = Day(days[20].day, 20, 900)
    assert find(days) == []


def test_a_small_but_certain_change_is_left_out():
    assert find(series(np.random.default_rng(4), [0.8] * 30 + [0.74] * 30, 5000)) == []


def test_a_day_with_one_review_does_not_move_the_date():
    days = [Day(START + timedelta(n), 45, 50) for n in range(20)]
    days += [Day(START + timedelta(n), 25, 50) for n in range(20, 40)]
    days[17] = Day(days[17].day, 0, 1)
    assert find(days)[0].day == days[20].day


def test_uncollected_days_are_not_counted_and_the_gap_is_shown():
    days = [Day(START + timedelta(n), 45, 50) for n in range(10)]
    days += [Day(START + timedelta(n), 20, 50) for n in range(90, 100)]
    (change,) = find(days)
    assert (change.last_before, change.day) == (days[9].day, days[10].day)


def test_the_same_reviews_give_the_same_answer_in_any_order():
    days = series(np.random.default_rng(5), [0.8] * 20 + [0.6] * 20)
    assert find(days) == find(days[::-1])


@pytest.mark.parametrize(
    "days", [[], [Day(START, 1, 2)], [Day(START + timedelta(n), 0, 0) for n in range(50)]]
)
def test_too_little_data_gives_no_change(days):
    assert find(days) == []


def test_themes_that_moved_are_listed_largest_first():
    rng = np.random.default_rng(6)
    positive = series(rng, [0.9] * 30 + [0.5] * 30, 60)
    mentions = {
        1: series(rng, [0.05] * 30 + [0.4] * 30, 60),
        2: series(rng, [0.3] * 30 + [0.15] * 30, 60),
        3: series(rng, [0.2] * 60, 60),
    }
    changes = report(positive, mentions)
    overall = next(c for c in changes if c.theme is None)
    assert [m.theme for m in overall.moves] == [1, 2]
    assert {c.theme for c in changes} == {None, 1, 2}


def test_many_quiet_themes_do_not_add_up_to_false_alarms():
    alarms = 0
    for seed in range(15):
        rng = np.random.default_rng(seed)
        alarms += len(report([], {n: series(rng, [0.2] * 40, 8) for n in range(24)}))
    assert alarms <= 1


def test_a_theme_absent_from_one_side_of_a_change_does_not_break_it():
    (change,) = find(series(np.random.default_rng(1), [0.9] * 30 + [0.4] * 30))
    assert moved({1: [Day(START, 1, 5)]}, change) == []


def test_daily_counts_skip_days_that_were_not_collected():
    day, other = START, START + timedelta(1)
    assert daily([(day, True), (day, False), (other, True)], covered={day}) == [Day(day, 1, 2)]


def test_score_range_matches_published_wilson_values():
    result = score(81, 263)  # Newcombe 1998, table I
    assert (round(result.low, 4), round(result.high, 4)) == (0.2553, 0.3662)
    assert score(0, 10).low == 0
    assert 0.2 < score(0, 10).high < 0.35  # nobody positive in ten is not proof of zero


def test_small_samples_are_called_too_small():
    assert not score(29, 29).enough
    assert score(30, 30).enough
    assert score(0, 0).share is None
