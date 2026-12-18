import math
from datetime import datetime, timezone

import lineup
import page
import predict

KNOWN = {"tenz", "zekken", "sacy", "johnqt", "zellsis", "click", "klaus", "keznit", "leo", "leon"}


def test_grid_spellings_find_the_player_the_bot_knows():
    roster = ["click", "klaus", "keznit", "tenz", "sacy"]
    assert lineup.name_of("TenZ", roster, KNOWN) == "tenz"
    assert lineup.name_of("Clickk", roster, KNOWN) == "click"  # doubled letter
    assert lineup.name_of("Klaus1", roster, KNOWN) == "klaus"  # trailing number
    assert lineup.name_of("keznitdeuS", roster, KNOWN) == "keznit"  # longer in-game name, same start
    assert lineup.name_of("zellsiss", [], KNOWN) == "zellsis"  # not on the roster but only one known player has that name


def test_the_roster_spelling_wins_over_a_second_known_spelling_but_not_over_a_real_stand_in():
    known = KNOWN | {"laz", "lazz"}
    assert lineup.name_of("Lazz", ["ptc", "laz"], known) == "laz"  # Sharper Esport, 2026-12-11: same player, two spellings
    assert lineup.name_of("leon", ["leo"], KNOWN) == "leon"  # a known player whose name only starts like a roster name
    assert lineup.name_of("papii", ["papichulo"], KNOWN | {"papii"}) == "papichulo"  # Jade Lions, 2026-12-09
    assert lineup.name_of("n1a", ["nia"], KNOWN | {"n1a"}) == "nia"  # Fancy United: a digit for a letter


def test_a_stand_in_is_never_folded_into_a_regular_who_is_also_playing():
    five = ["keznit", "keznitdeus", "tenz", "sacy", "click"]
    assert lineup.names_of(five, ["keznit", "tenz", "sacy", "click", "klaus"], KNOWN) == five


def test_a_real_newcomer_stays_a_newcomer_and_short_names_do_not_match_by_start():
    assert lineup.name_of("brandnew", ["tenz"], KNOWN) == "brandnew"
    assert lineup.name_of("le", ["leo", "leon"], KNOWN) == "le"


def state(first="Sentinels", second="G2 Esports", n=5):
    team = lambda name, who: {"name": name, "players": [{"name": f"{who}{i}"} for i in range(n)]}
    return {"games": [{"sequenceNumber": 1, "teams": [team(first, "x"), team(second, "y")]}]}


def test_the_fives_come_out_in_the_order_of_the_match():
    assert lineup.from_state(state(), "Sentinels", "G2 Esports") == ([f"x{i}" for i in range(5)], [f"y{i}" for i in range(5)])
    assert lineup.from_state(state("G2", "Sentinels"), "Sentinels", "G2 Esports") == ([f"y{i}" for i in range(5)], [f"x{i}" for i in range(5)])


def test_no_fives_before_players_are_listed_or_when_the_teams_are_unknown():
    assert lineup.from_state(state(n=0), "Sentinels", "G2 Esports") is None
    assert lineup.from_state(state("Fnatic", "NAVI"), "Sentinels", "G2 Esports") is None
    assert lineup.from_state({"games": []}, "Sentinels", "G2 Esports") is None


def test_the_saved_chance_moves_by_the_difference_the_real_five_makes():
    assert math.isclose(lineup.shift(0.6, 0.55, 0.55), 0.6)
    assert lineup.shift(0.6, 0.55, 0.45) < 0.6 < lineup.shift(0.6, 0.55, 0.65)
    assert 0 < lineup.shift(0.99, 0.01, 0.999) < 1


MATCH = {"id": 7, "a": "ps1", "b": "ps2", "a_name": "Sentinels", "b_name": "G2 Esports", "top": True,
         "date": datetime(2026, 1, 20, tzinfo=timezone.utc)}


def fake(monkeypatch, guess):
    calls = []
    monkeypatch.setattr(lineup, "expected", lambda done, m, db: guess)
    monkeypatch.setattr(lineup.history, "without_grid", lambda done: done)

    def forecast(done, upcoming, db, fives=None):
        calls.append(fives)
        return {"guess": {"Champion": 0.5}, "real": {"Champion": 0.4}}
    monkeypatch.setattr(predict, "forecast", forecast)
    return calls


def test_same_five_as_expected_changes_nothing(monkeypatch):
    calls = fake(monkeypatch, ([f"x{i}" for i in range(5)], [f"y{i}" for i in range(5)]))
    assert lineup.update([], MATCH, None, state(), 0.62) == (0.62, None)
    assert calls == []  # no need to run the bot again


def test_a_stand_in_reruns_the_bot_and_says_who_came_in(monkeypatch):
    guess = (["x0", "x1", "x2", "x3", "regular"], [f"y{i}" for i in range(5)])
    calls = fake(monkeypatch, guess)
    p, row = lineup.update([], MATCH, None, state(), 0.62, now=datetime(2026, 1, 20, 18, tzinfo=timezone.utc))
    assert calls[0]["real"][0] == [f"x{i}" for i in range(5)]
    assert p < 0.62 and row["after"] == f"{p:.3f}" and row["before"] == "0.620"
    assert (row["in_a"], row["out_a"], row["in_b"], row["out_b"]) == ("x4", "regular", "", "")


def test_the_live_chance_starts_from_the_lineup_chance_for_either_team_order(monkeypatch, tmp_path):
    monkeypatch.setattr(lineup, "LOG", tmp_path / "lineups.csv")
    assert lineup.chance(MATCH, 0.62) == 0.62
    lineup.save({"made": "2026-01-20T18:00:00+00:00", "match": "7", "team_a": "G2 Esports", "team_b": "Sentinels",
                 "out_a": "", "in_a": "", "out_b": "regular", "in_b": "x4", "before": "0.380", "after": "0.450"})
    assert math.isclose(lineup.chance(MATCH, 0.62), 0.55)


def test_the_page_shows_the_real_lineups_from_the_side_of_team_a(monkeypatch, tmp_path):
    monkeypatch.setattr(lineup, "LOG", tmp_path / "lineups.csv")
    lineup.save({"made": "2026-01-20T18:00:00+00:00", "match": "7", "team_a": "G2 Esports", "team_b": "Sentinels",
                 "out_a": "", "in_a": "", "out_b": "regular", "in_b": "x4", "before": "0.380", "after": "0.450"})
    m = MATCH | {"type": "Final", "tournament": "VCT", "wins_needed": 2, "games": [], "a_won": None}
    monkeypatch.setattr(predict, "saved", lambda: [{"match": "7", "bot": "Champion", "made": "2026-01-19T10:00:00+00:00",
                                                    "team_a": "Sentinels", "p_a": "0.620"}])
    shown = page.matches([], [m])
    assert shown[0]["lineup"] == {"p": 0.55, "in": [["x4"], []], "out": [["regular"], []]}
