import sim


def match(i, teams=(), prev=(), done=None, games=3, when="2026-12-01"):
    """A PandaScore bracket match. prev: (match id, 'winner' or 'loser') pairs."""
    return {"id": i, "opponents": [{"opponent": {"id": t, "name": f"T{t}"}} for t in teams], "number_of_games": games,
            "previous_matches": [{"match_id": m, "type": k} for m, k in prev], "status": "finished" if done else "not_started",
            "winner_id": done, "scheduled_at": when}


def double_elimination(first=None):
    """Four teams: two semis, upper final, lower round, lower final, grand final."""
    return [match(1, (1, 2), done=first), match(2, (3, 4)),
            match(3, prev=((1, "winner"), (2, "winner")), when="2026-12-02"),
            match(4, prev=((1, "loser"), (2, "loser")), when="2026-12-02"),
            match(5, prev=((4, "winner"), (3, "loser")), when="2026-12-03"),
            match(6, prev=((3, "winner"), (5, "winner")), games=5, when="2026-12-04")]


def test_the_best_team_always_wins_when_it_cannot_lose():
    count = sim.simulate(double_elimination(), lambda a, b, n: 1.0 if a == 1 else 0.0 if b == 1 else 0.5, runs=500)
    assert count[1] == {1: 500}
    assert sum(sum(c.values()) for c in count.values()) == 4 * 500  # every team gets a place every run
    assert all(set(c) <= {1, 2, 3, 4} for c in count.values())


def test_finished_matches_keep_their_real_result():
    count = sim.simulate(double_elimination(first=2), lambda a, b, n: 0.5, runs=2000)
    assert 4 not in count[2]  # team 2 beat team 1, so it is in the upper final: at worst third
    assert abs(count[1][4] / 2000 - 0.5) < 0.05  # team 1 dropped down: out in its next match half the time
    win = {t: c[1] / 2000 for t, c in count.items()}
    assert abs(sum(win.values()) - 1) < 1e-9


def test_group_stages_and_unknown_teams_are_skipped():
    assert sim.simulate([match(1, (1, 2)), match(2, (3, 4))], lambda a, b, n: 0.5) is None
    unknown = double_elimination()
    unknown[1]["opponents"] = unknown[1]["opponents"][:1]  # the other team isn't decided yet
    assert sim.simulate(unknown, lambda a, b, n: 0.5) is None
