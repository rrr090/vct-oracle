import math

import live
from ratings import series_prob


def test_map_chance_is_fair_and_finished_maps_are_certain():
    assert math.isclose(live.map_from(0, 0, 0.5), 0.5, abs_tol=1e-9)
    assert live.map_from(13, 5, 0.3) == 1.0 and live.map_from(11, 13, 0.9) == 0.0
    assert live.map_from(12, 0, 0.5) > 0.99
    assert math.isclose(live.map_from(12, 12, 0.5), 0.5)
    assert math.isclose(live.map_from(3, 7, 0.6) + live.map_from(7, 3, 0.4), 1)


def test_before_any_round_the_live_chance_is_the_bot_chance():
    for p, need in ((0.7, 2), (0.35, 3), (0.55, 1)):
        assert math.isclose(live.live_chance(p, need, [], 0, 0), p, abs_tol=0.005)


def test_winning_rounds_and_maps_raises_the_chance():
    p = 0.5
    after_map = live.live_chance(p, 2, [(13, 9)], 0, 0)
    assert after_map > 0.7
    assert live.live_chance(p, 2, [(13, 9)], 8, 2) > after_map
    assert live.live_chance(p, 2, [(13, 9), (5, 13)], 0, 0) < after_map
    assert live.live_chance(p, 2, [(13, 9), (13, 11)], 0, 0) == 1.0
    assert math.isclose(series_prob(live.map_from(0, 0, 0.5), 2), 0.5)
