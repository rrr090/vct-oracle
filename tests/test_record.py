import record


def state(started=True, finished=False):
    player = lambda n, x: {"name": n, "position": {"x": x, "y": -x}, "alive": x > 0, "currentHealth": 100, "kills": 3, "character": {"name": "sova"},
                            "inventory": {"items": [{"name": "ghost", "equipped": 0}, {"name": "Vandal", "equipped": 1}]}}
    return {"started": True, "finished": False, "games": [
        {"sequenceNumber": 1, "started": True, "finished": True, "map": {"name": "bind"}, "segments": [{}] * 24, "teams": []},
        {"sequenceNumber": 2, "started": started, "finished": finished, "map": {"name": "lotus"}, "segments": [{}] * 4 + [{"teams": [{"name": "A", "objectives": [{"type": "plantBomb"}]}, {"name": "B", "objectives": []}]}],
         "teams": [{"name": "A", "side": "attacker", "score": 3, "players": [player("a1", 10.04)]},
                   {"name": "B", "side": "defender", "score": 2, "players": [player("b1", -5)]}]}]}


def test_snapshot_is_the_game_being_played():
    game, name, rnd, rows = record.compact(state())
    assert (game, name, rnd) == (2, "lotus", 5)
    assert rows == [["A", "attacker", "a1", 10.0, -10.0, True, 100, "sova", 3, "vandal", 1], ["B", "defender", "b1", -5, 5, False, 100, "sova", 3, "vandal", 0]]


def test_no_snapshot_between_games():
    assert record.compact(state(finished=True)) is None
