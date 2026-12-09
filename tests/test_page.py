from collections import Counter
from datetime import datetime, timedelta, timezone

import page

START = datetime(2026, 12, 9, 8, tzinfo=timezone.utc)


def series(a, b, a_won, maps, days_ago=1):
    """A finished series; maps: one True/False per map, True if team a won it."""
    return {"a": a, "b": b, "a_won": a_won, "date": START - timedelta(days=days_ago),
            "games": [{"a": 13, "b": 8} if x else {"a": 8, "b": 13} for x in maps]}


def test_strong_picks_count_both_sides_and_only_finished_matches():
    assert page.strong(0.8) and page.strong(0.2) and page.strong(0.205) and page.strong(0.795)
    assert not page.strong(0.79) and not page.strong(0.5)
    shown = [{"p": 0.85, "won": 1}, {"p": 0.1, "won": 0}, {"p": 0.9, "won": 0},  # right, right, wrong
             {"p": 0.6, "won": 1}, {"p": 0.95, "won": None}]  # not strong, not finished
    assert page.strong_score(shown) == {"right": 2, "of": 3}
    assert page.strong_score([]) == {"right": 0, "of": 0}


def test_each_bot_keeps_its_last_chance_before_the_start_for_the_left_team():
    m = {"id": 7, "date": START, "a_name": "X"}
    row = lambda made, bot, p, a="X": {"made": made, "match": "7", "bot": bot, "team_a": a, "p_a": p}
    rows = [row("2026-12-08T10:00:00+00:00", "Open", "0.55"), row("2026-12-08T10:00:00+00:00", "Solver", "0.46"),
            row("2026-12-09T07:00:00+00:00", "Open", "0.40", "Y"),  # teams listed the other way round
            row("2026-12-09T08:30:00+00:00", "Solver", "0.99"),  # after the start: does not count
            {"made": "2026-12-08T10:00:00+00:00", "match": "8", "bot": "Open", "team_a": "X", "p_a": "0.1"}]
    assert page.bot_chances(rows, m) == [["Open", 0.6], ["Solver", 0.46]]


def test_experience_form_and_head_to_head():
    maps = Counter({"p1": 100, "p2": 50})
    assert page.experience(maps, ["p1", "p2", "new"]) == 50
    assert page.experience(maps, []) is None
    done = [series("A", "B", 1, [True, True], days_ago=400),  # too old for head-to-head
            series("B", "A", 1, [True, False, True], days_ago=30),  # B beat A
            series("A", "C", 1, [True, True], days_ago=10),
            series("C", "A", 0, [False, True, False], days_ago=5)]  # A won 2 of 3 maps as team b
    assert page.form(done, "A") == [7, 10]
    assert page.form(done, "A", last=3) == [2, 3]  # only the newest series
    assert page.form(done, "B") == [2, 5]
    assert page.form(done, "nobody") == [0, 0]
    assert page.head_to_head(done, "A", "B", START) == [0, 1]
    assert page.head_to_head(done, "B", "A", START) == [1, 0]
    assert page.head_to_head(done, "A", "C", START) == [2, 0]
    assert page.head_to_head(done, "A", "C", START, days=7) == [1, 0]


def test_why_puts_the_facts_together():
    done = [series("A", "B", 1, [True, True])]
    m = {"id": 7, "date": START, "a": "A", "b": "B", "a_name": "X"}
    rows = [{"made": "2026-12-08T10:00:00+00:00", "match": "7", "bot": "Champion", "team_a": "X", "p_a": "0.7"}]
    got = page.why(done, m, rows, Counter({"a1": 20}), {"A": ["a1", "a2"]})
    assert got == {"bots": [["Champion", 0.7]], "maps": [10, None], "known": [2, 0], "form": [[2, 2], [0, 2]], "h2h": [1, 0]}
