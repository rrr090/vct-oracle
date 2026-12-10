import json
import random
import sqlite3

import predict
import sim


def match(i, teams=(), prev=(), done=None, games=3, when="2026-12-01", name="", maps=None):
    """A PandaScore bracket match. prev: (match id, 'winner' or 'loser') pairs. maps: (winner's, loser's) map score."""
    results = [{"team_id": t, "score": (maps[0] if t == done else maps[1])} for t in teams] if maps else []
    return {"id": i, "name": name, "opponents": [{"opponent": {"id": t, "name": f"T{t}"}} for t in teams],
            "number_of_games": games, "previous_matches": [{"match_id": m, "type": k} for m, k in prev],
            "status": "finished" if done else "not_started", "winner_id": done, "scheduled_at": when, "results": results}


def double_elimination(first=None):
    """Four teams: two semis, upper final, lower round, lower final, grand final."""
    return [match(1, (1, 2), done=first), match(2, (3, 4)),
            match(3, prev=((1, "winner"), (2, "winner")), when="2026-12-02"),
            match(4, prev=((1, "loser"), (2, "loser")), when="2026-12-02"),
            match(5, prev=((4, "winner"), (3, "loser")), when="2026-12-03"),
            match(6, prev=((3, "winner"), (5, "winner")), games=5, when="2026-12-04")]


def gsl(played=()):
    """A GSL group of teams 1-4: two openers, winners match, elimination match, decider.
    played: (teams, winner) of the matches already over, in that order."""
    links = [(), (), ((1, "winner"), (2, "winner")), ((1, "loser"), (2, "loser")), ((3, "loser"), (4, "winner"))]
    played = list(played) + [((1, 2), None), ((3, 4), None), ((), None), ((), None), ((), None)][len(played):]
    return [match(i + 1, t, prev=links[i], done=w, when=f"2026-12-0{1 + i // 2}") for i, (t, w) in enumerate(played)]


def round_robin(teams, first_id=1, done=None):
    """Every team plays every other team once. done: {(a, b): (winner, maps of the winner, maps of the loser)}."""
    out, i = [], first_id
    for x in teams:
        for y in teams:
            if x < y:
                w = (done or {}).get((x, y))
                out.append(match(i, (x, y), done=w and w[0], maps=w and w[1:]))
                i += 1
    return out


def best(team):
    """A chance function where this team always wins and everything else is a coin flip."""
    return lambda a, b, n: 1.0 if a == team else 0.0 if b == team else 0.5


def test_the_best_team_always_wins_when_it_cannot_lose():
    count = sim.simulate(double_elimination(), best(1), runs=500)
    assert count[1] == {1: 500}
    assert sum(sum(c.values()) for c in count.values()) == 4 * 500  # every team gets a place every run
    assert all(set(c) <= {1, 2, 3, 4} for c in count.values())


def test_finished_matches_keep_their_real_result():
    count = sim.simulate(double_elimination(first=2), lambda a, b, n: 0.5, runs=2000)
    assert 4 not in count[2]  # team 2 beat team 1, so it is in the upper final: at worst third
    assert abs(count[1][4] / 2000 - 0.5) < 0.05  # team 1 dropped down: out in its next match half the time
    win = {t: c[1] / 2000 for t, c in count.items()}
    assert abs(sum(win.values()) - 1) < 1e-9


def test_single_matches_and_unknown_teams_are_skipped():
    assert sim.simulate([match(1, (1, 2)), match(2, (3, 4))], lambda a, b, n: 0.5) is None
    unknown = double_elimination()
    unknown[1]["opponents"] = unknown[1]["opponents"][:1]  # the other team isn't decided yet
    assert sim.simulate(unknown, lambda a, b, n: 0.5) is None


def test_a_gsl_group_places_the_winners_match_winner_first():
    assert sim.kind(gsl()) == "gsl"
    count = sim.simulate(gsl((((1, 2), 1), ((3, 4), 3), ((1, 3), 1), ((2, 4), 2), ((3, 2), 2))), lambda a, b, n: 0.5, runs=10)
    assert {t: min(c) for t, c in count.items()} == {1: 1, 2: 2, 3: 3, 4: 4}  # decider winner second, loser third
    count = sim.simulate(gsl(), best(4), runs=300)
    assert count[4] == {1: 300}


def test_a_match_for_third_place_comes_after_the_final():
    bracket = [match(1, (1, 2), done=1), match(2, (3, 4), done=3),
               match(3, (1, 3), prev=((1, "winner"), (2, "winner")), done=1, when="2026-12-02"),
               match(4, (2, 4), prev=((1, "loser"), (2, "loser")), done=4, when="2026-12-02")]
    count = sim.simulate(bracket, lambda a, b, n: 0.5, runs=10)
    assert {t: min(c) for t, c in count.items()} == {1: 1, 3: 2, 4: 3, 2: 4}


def test_a_round_robin_ranks_by_wins_then_map_difference():
    done = {(1, 2): (1, 2, 0), (1, 3): (3, 2, 1), (2, 3): (2, 2, 1), (1, 4): (1, 2, 1), (2, 4): (2, 2, 0), (3, 4): (3, 2, 0)}
    group = round_robin((1, 2, 3, 4), done=done)  # 1, 2, 3 won twice, with maps +2, +1, +2; 4 never
    assert sim.kind(group) == "round robin"
    count = sim.simulate(group, lambda a, b, n: 0.5, runs=400)
    assert count[2] == {3: 400} and count[4] == {4: 400}
    assert abs(count[1][1] / 400 - 0.5) < 0.1 and set(count[1]) == {1, 2}  # 1 and 3 are level: luck decides


def test_unplayed_group_matches_use_the_chance():
    count = sim.simulate(round_robin((1, 2, 3, 4)), best(2), runs=500)
    assert count[2] == {1: 500}
    assert sum(sum(c.values()) for c in count.values()) == 4 * 500
    third = sum(c[3] for c in count.values()) / 500
    assert third == 1  # exactly one team third in every run


def test_two_groups_in_one_stage_are_ranked_apart():
    stage = round_robin((1, 2, 3)) + round_robin((4, 5, 6), first_id=10)
    assert sim.kind(stage) == "round robin" and len(sim.sections(stage, "round robin")) == 2
    count = sim.simulate(stage, lambda a, b, n: 0.5, runs=300)
    assert all(set(c) <= {1, 2, 3} for c in count.values())
    assert all(sum(c[1] for t, c in count.items() if t in g) == 300 for g in ((1, 2, 3), (4, 5, 6)))  # one first per group


def test_a_group_with_a_team_still_unknown_waits():
    group = round_robin((1, 2, 3))
    group[1]["opponents"] = group[1]["opponents"][:1]  # like the Last Chance Qualifier: a team from another event
    group[2]["opponents"] = group[2]["opponents"][1:]
    assert sim.kind(group) is None and sim.simulate(group, lambda a, b, n: 0.5) is None


def swiss_round_one(teams=8):
    return [match(i, (2 * i - 1, 2 * i), name=f"Round 1: T{2 * i - 1} vs T{2 * i}") for i in range(1, teams // 2 + 1)]


def test_a_swiss_stage_is_played_to_two_wins():
    stage = swiss_round_one()
    assert sim.kind(stage) == "swiss" and sim.swiss_target(stage) == 2
    count = sim.simulate(stage, best(5), runs=500)
    assert set(count[5]) <= {1, 2, 3, 4}  # goes through every time
    assert all(set(c) <= set(range(1, 9)) for c in count.values())


def test_swiss_pairs_teams_with_the_same_record_and_avoids_rematches():
    for seed in range(50):
        met = []

        def chance(a, b, n):
            met.append(frozenset((a, b)))
            return 0.5

        places = sim.table(swiss_round_one(), chance, random.Random(seed), swiss=2)
        assert sorted(places.values()) == list(range(1, 9))
        assert len(met) == 10 and len(set(met)) == 10  # 4 + 4 + 2 matches, no one meets twice


def test_swiss_target_comes_from_teams_already_through():
    stage = [match(i, (2 * i - 1, 2 * i), done=2 * i - 1, name="Round 1") for i in range(1, 9)]  # 16 teams: odd ids win
    stage += [match(10 + i, (4 * i - 3, 4 * i - 1), done=4 * i - 3, name="Round 2") for i in range(1, 5)]  # 1-0 teams
    stage += [match(20 + i, (4 * i - 2, 4 * i), done=4 * i - 2, name="Round 2") for i in range(1, 5)]  # 0-1 teams
    assert sim.swiss_target(stage) == 3  # 16 teams and nothing shown yet
    stage += [match(30 + i, (4 * i - 1, 4 * i - 2), name="Round 3") for i in range(1, 5)]  # only the 1-1 teams play on
    assert sim.swiss_target(stage) == 2


def test_map_chance_gives_back_the_series_chance():
    for p in (0.2, 0.5, 0.8):
        q = sim.map_chance(p, 2)
        assert abs(q * q * (3 - 2 * q) - p) < 1e-9
    rng, wins = random.Random(1), 0
    for _ in range(20000):
        wins += sim.series(1, 2, 3, lambda a, b, n: 0.7, rng)[0] == 1
    assert abs(wins / 20000 - 0.7) < 0.015


def test_odds_tells_groups_from_brackets(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.execute("create table bracket (tournament_id integer primary key, fetched text, json text)")
    db.execute("insert into bracket values (1, '', ?)", (json.dumps(double_elimination()),))
    db.execute("insert into bracket values (2, '', ?)", (json.dumps(round_robin((1, 2, 3)) + round_robin((4, 5, 6), 10)),))
    upcoming = [{"status": "not_started", "tournament_id": t, "tournament": "VCT Kickoff", "stage": s} for t, s in ((1, "Playoffs"), (2, "Groups"))]
    monkeypatch.setattr(predict, "forecast", lambda done, games, db: {g["id"]: {"Champion": 0.5} for g in games})
    bracket, groups = sim.odds([], upcoming, db)
    assert bracket["kind"] == "bracket" and set(bracket["teams"][0]) == {"team", "win", "top2", "top3"}
    assert groups["kind"] == "groups" and groups["format"] == "round robin" and groups["groups"] == 2
    assert {t["group"] for t in groups["teams"]} == {1, 2} and len(groups["teams"]) == 6
    t = groups["teams"][0]
    assert abs(sum(t["places"]) - 1) < 1e-9 and t["first"] == t["win"] == t["places"][0] and t["top3"] == 1


def test_round_labels_come_from_match_names():
    assert sim.label("Upper Bracket Semifinal 2: A vs B") == "Semifinal"
    assert sim.label("Upper Bracket Quarterfinals Match 3: GSH vs GG") == "Quarterfinals"
    assert sim.label("Lower bracket round 1 match 1: AMHR vs DFM") == "Round 1"
    assert sim.label("Lower Bracket Final: SZ vs TBD") == "Final"
    assert sim.label("Grand final: 9z vs Leones") == "Grand final"
    assert sim.label("YFP vs ELE") == "" and sim.label("") == ""


def test_layout_puts_matches_in_upper_lower_and_final():
    got = sim.layout(double_elimination())
    assert got == {1: ("upper", 1), 2: ("upper", 1), 3: ("upper", 2), 4: ("lower", 1), 5: ("lower", 2), 6: ("final", 3)}
    assert list(got) == sim.plan(double_elimination())  # playing order
    single = [match(1, (1, 2)), match(2, (3, 4)), match(3, prev=((1, "winner"), (2, "winner")), when="2026-12-02")]
    assert sim.layout(single) == {1: ("upper", 1), 2: ("upper", 1), 3: ("upper", 2)}  # no lower bracket: no "final" side


def test_slots_count_who_played_and_won_each_match():
    slots, runs = {}, 400
    sim.simulate(double_elimination(first=1), best(3), runs=runs, slots=slots)
    assert slots[1]["in"] == {1: runs, 2: runs} and slots[1]["won"] == {1: runs}  # finished: the real teams
    assert slots[3]["in"] == {1: runs, 3: runs} and slots[3]["won"] == {3: runs}
    assert slots[6]["in"][3] == runs and slots[6]["won"] == {3: runs}
    assert all(sum(c["in"].values()) == 2 * runs and sum(c["won"].values()) == runs for c in slots.values())
    assert slots[4]["in"] == {2: runs, 4: runs} and 0.4 < slots[4]["won"][2] / runs < 0.6  # a coin flip
    assert sim.simulate(double_elimination(), best(3), runs=10) == sim.simulate(double_elimination(), best(3), runs=10, slots={})


def test_drawing_gives_the_page_each_match():
    bracket = double_elimination(first=1)
    bracket[0]["results"] = [{"team_id": 1, "score": 2}, {"team_id": 2, "score": 1}]
    slots = {}
    sim.simulate(bracket, best(3), runs=200, slots=slots)
    rows = {r["id"]: r for r in sim.drawing(bracket, slots, {t: f"T{t}" for t in range(1, 5)}, runs=200)}
    assert rows[1]["winner"] == "T1" and rows[1]["score"] == [2, 1] and rows[1]["known"] == ["T1", "T2"]
    assert "winner" not in rows[3] and rows[3]["known"] == [] and rows[3]["from"] == [[1, "winner"], [2, "winner"]]
    assert rows[3]["teams"] == [["T1", 1.0, 0.0], ["T3", 1.0, 1.0]] or rows[3]["teams"] == [["T3", 1.0, 1.0], ["T1", 1.0, 0.0]]
    assert (rows[6]["side"], rows[6]["col"], rows[6]["best_of"]) == ("final", 3, 5)
    assert rows[6]["teams"][0] == ["T3", 1.0, 1.0]  # most likely first


def test_odds_draws_brackets_and_keeps_its_keys(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.execute("create table bracket (tournament_id integer primary key, fetched text, json text)")
    db.execute("insert into bracket values (1, '', ?)", (json.dumps(double_elimination()),))
    upcoming = [{"status": "not_started", "tournament_id": 1, "tournament": "VCT Kickoff", "stage": "Playoffs"}]
    monkeypatch.setattr(predict, "forecast", lambda done, games, db: {g["id"]: {"Champion": 0.5} for g in games})
    (bracket,) = sim.odds([], upcoming, db)
    assert {"kind", "event", "left", "teams", "slots"} <= set(bracket)
    assert [s["id"] for s in bracket["slots"]] == sim.plan(double_elimination())
    final = bracket["slots"][-1]
    assert final["side"] == "final" and abs(sum(t[2] for t in final["teams"]) - 1) < 0.01  # someone wins it every run
    assert abs(sum(t[1] for t in final["teams"]) - 2) < 0.02  # two teams play it
