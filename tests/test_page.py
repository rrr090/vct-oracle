import json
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


def test_teams_get_a_tag_and_a_logo_downloaded_once(tmp_path):
    info = {"Alpha": {"id": 1, "acronym": "ALP", "image_url": "light", "dark_mode_image_url": "dark"},
            "Beta": {"id": 2, "acronym": "BET", "image_url": "beta"}, "Gamma": {"id": 3, "acronym": None, "image_url": None}}
    asked = []

    def fetch(url, path):
        asked.append(url)
        if url == "beta":
            return False  # the download failed
        path.write_bytes(b"png")
        return True

    got = page.teams(info, {"Alpha", "Beta", "Gamma", "Delta"}, tmp_path / "logos", fetch)
    assert got == {"Alpha": {"tag": "ALP", "logo": "logos/1.png"}, "Beta": {"tag": "BET"}, "Gamma": {"tag": ""}, "Delta": {"tag": ""}}
    assert sorted(asked) == ["beta", "dark"]  # the dark-page version when there is one
    asked.clear()
    assert page.teams(info, {"Alpha"}, tmp_path / "logos", fetch)["Alpha"]["logo"] == "logos/1.png" and asked == []  # kept


def test_profiles_give_each_team_its_five_rank_and_last_results():
    day = datetime(2026, 12, 1, tzinfo=timezone.utc)
    games = lambda *s: [{"a": x, "b": y} for x, y in s]
    done = [{"date": day + timedelta(days=i), "tournament": "Cup", "a": a, "b": b, "a_name": a.upper(), "b_name": b.upper(),
             "a_won": w, "games": g} for i, (a, b, w, g) in enumerate([("x", "y", 1, games((13, 5), (13, 9))),
                                                                       ("z", "x", 1, games((13, 2), (5, 13), (13, 11))),
                                                                       ("y", "z", 0, [])])]
    ranked = [{"team": "X", "p": 0.7, "five": ["a1", "a2"], "new": ["a2"]}]
    got = page.profiles(done, {"X", "Y", "Q"}, {"y": ["b1"], "x": ["old"]}, ranked)
    assert got["X"]["rank"] == 1 and got["X"]["five"] == ["a1", "a2"] and got["X"]["new"] == ["a2"]  # the ranking's five
    assert [r[2:] for r in got["X"]["recent"]] == [["Z", 0, 1, 2], ["Y", 1, 2, 0]]  # newest first, from X's side
    assert got["Y"]["five"] == ["b1"] and "rank" not in got["Y"] and got["Y"]["recent"][0][2:] == ["Z", 0, 0, 0]
    assert got["Q"] == {"recent": [], "five": []}
    assert page.maps_won({"games": games((13, 5), (3, 13), (13, 11))}) == [2, 1] and page.maps_won({"games": []}) is None


def test_versus_gives_each_team_its_chance_against_every_other_in_order():
    chance = {("a", "b"): 0.7, ("a", "c"): 0.6, ("b", "c"): 0.45}  # only one way round, as the ranking plays each pair once
    got = page.versus(["c", "a", "b"], chance)
    assert got == {"c": [None, 0.4, 0.55], "a": [0.6, None, 0.7], "b": [0.45, 0.3, None]}


def test_rank_moves_compare_with_the_newest_ranking_a_week_old_or_else_the_oldest():
    history = {"2026-12-01": ["A", "B", "C"], "2026-12-02": ["B", "A", "C"], "2026-12-09": ["C", "B", "A"]}
    moves, since = page.rank_moves(["A", "C", "D", "B"], history, "2026-12-10")
    assert since == "2026-12-02" and moves == {"A": 1, "C": 1, "D": None, "B": -3}  # D is new; positive means up
    assert page.rank_moves(["A", "B"], {"2026-12-08": ["B", "A"]}, "2026-12-10") == ({"A": 1, "B": -1}, "2026-12-08")  # only a newer one
    assert page.rank_moves(["A"], {"2026-12-10": ["A"]}, "2026-12-10") == ({}, None)  # nothing from an earlier day


def test_replay_lists_each_real_round_with_team_a_first_even_when_grid_spells_a_name_differently():
    seg = lambda n, a, b: {"sequenceNumber": n, "teams": [a, b]}
    side = lambda i, s, won, kills, how="", first=False, plant=False: {"id": i, "side": s, "won": won, "kills": kills, "winType": how,
                                                                       "firstKill": first, "objectives": [{"type": "plantBomb"}] if plant else []}
    state = {"games": [{"sequenceNumber": 1, "map": {"name": "corrode"}, "teams": [
        {"id": "1", "name": "MnM", "score": 1, "players": [{"name": "x", "kills": 3, "deaths": 2}]},
        {"id": "2", "name": "Sharper Esports", "score": 1, "players": [{"name": "y", "kills": 2, "deaths": 3}]}],
        "segments": [seg(2, side("1", "attacker", True, 4, "bombExploded", True, True), side("2", "defender", False, 2)),
                     seg(1, side("2", "attacker", False, 1), side("1", "defender", True, 5, "opponentEliminated"))]}]}
    out = page.replay(state, "Sharper Esport", "M&M")  # team A is Sharper, matched by its name; M&M is MnM at GRID
    assert out[0]["map"] == "Corrode" and out[0]["game"] == 1 and out[0]["score"] == [1, 1]
    assert out[0]["players"] == [[["y", 2, 3]], [["x", 3, 2]]]
    # [winner, A attacked, how, planted, kills A, kills B, first kill by A], in round order
    assert out[0]["rounds"] == [[1, 1, 0, 0, 1, 5, 0], [1, 0, 1, 1, 2, 4, 0]]
    assert page.replay(state, "Someone", "Else") is None


def test_tracks_keep_the_moving_part_of_rounds_recorded_from_the_start():
    names = [f"p{i}" for i in range(10)]
    snap = lambda s, rnd, x, dead=(): (f"2026-12-11T08:00:{s:02d}+00:00", rnd, json.dumps(
        [["T", "attacker", n, x, 0.0, n not in dead, 100, "Jett", 1] for n in reversed(names)]))  # GRID's order doesn't matter
    rows = [snap(0, 1, 0), snap(5, 1, 10), snap(10, 1, 2000), snap(15, 1, 4000), snap(20, 1, 5000, ["p3"])]
    out = page.tracks(rows + [snap(30, 2, 0, names[:4]), snap(35, 2, 1, names[:4]), snap(40, 2, 2, names[:4]), snap(45, 2, 3, names[:4])], names)
    assert list(out) == [0]  # round 2 was already half over
    s = out[0]["s"]
    assert [m[0] for m in s] == [0, 5, 10, 15] and out[0]["plant"] is None  # seconds, from just before they moved
    assert s[0][1] == [10, 0, 1, 1, 100, ""] and s[-1][4] == [5000, 0, 0, 1, 100, ""]  # p3 is dead at the end


def test_a_replay_says_who_killed_planted_and_defused_when_grid_knows():
    man = lambda n, k, d, gun="", did=(): {"name": n, "kills": k, "deaths": d, "weaponKills": [{"weaponName": gun, "count": k}] if gun else [],
                                           "objectives": [{"type": x} for x in did]}
    team = lambda i, n, p, agent: {"id": i, "name": n, "score": 1, "players": [{"name": p, "kills": 1, "deaths": 1, "character": {"name": agent}}]}
    seg = {"sequenceNumber": 1, "teams": [{"id": "1", "side": "attacker", "won": False, "kills": 0, "objectives": [{"type": "plantBomb"}], "players": [man("x", 0, 1, did=["plantBomb"])]},
                                          {"id": "2", "side": "defender", "won": True, "kills": 1, "winType": "bombDefused", "players": [man("y", 1, 0, "vandal", ["beginDefuseBomb", "defuseBomb"])]}]}
    got = page.replay({"games": [{"sequenceNumber": 1, "map": {"name": "bind"}, "teams": [team("1", "One", "x", "kay/o"), team("2", "Two", "y", "jett")], "segments": [seg]}]}, "One", "Two")
    assert got[0]["agents"] == [["kayo"], ["jett"]]
    assert got[0]["rounds"] == [[1, 1, 2, 1, 0, 1, 0, [[[0, 1, ""]], [[1, 0, "vandal"]]], 0, 0]]


def test_a_team_colour_comes_from_the_logo_unless_it_is_grey(tmp_path):
    from PIL import Image
    blue = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
    blue.paste((20, 40, 120, 255), (20, 20, 70, 70))
    blue.paste((255, 255, 255, 255), (30, 30, 60, 40))
    blue.save(tmp_path / "blue.png")
    r, g, b = (int(page.logo_color(tmp_path / "blue.png")[i:i + 2], 16) for i in (1, 3, 5))
    assert b > 190 and b > r and b > g  # blue, and bright enough to read on a dark page
    Image.new("RGBA", (96, 96), (240, 240, 240, 255)).save(tmp_path / "grey.png")
    assert page.logo_color(tmp_path / "grey.png") is None
    (tmp_path / "bad.png").write_bytes(b"not a picture")
    assert page.logo_color(tmp_path / "bad.png") is None
    info = {"Sen": {"id": 1, "acronym": "SEN"}}
    assert page.teams(info, {"Sen"}, tmp_path / "logos")["Sen"] == {"tag": "SEN", "color": page.COLORS["SEN"]}
