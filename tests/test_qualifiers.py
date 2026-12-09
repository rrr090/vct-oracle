import numpy as np

import champion
import qualifiers


def test_experienced_team_gets_the_edge_and_swapping_flips_it():
    maps = qualifiers.maps_played([{"pa": ["a1", "a2"], "pb": ["b1", "b2"], "games": [1, 2, 3]},
                                   {"pa": ["a1", "a2"], "pb": ["c1", "c2"], "games": [1, 2]}])
    assert maps["a1"] == 5 and maps["b1"] == 3 and maps["new"] == 0
    assert qualifiers.edge(maps, ["a1", "a2"], ["b1", "new"]) > 0
    assert qualifiers.edge(maps, ["a1", "a2"], ["b1", "new"]) == -qualifiers.edge(maps, ["b1", "new"], ["a1", "a2"])
    assert qualifiers.edge(maps, None, []) == 0


def test_chance_is_the_old_mix_without_experience_and_has_no_home_team():
    plain = {"scale": 1, "experience": 0}
    assert np.isclose(qualifiers.chance(0.7, 0.6, 1.5, plain), champion.mix(0.7, 0.6))
    p = qualifiers.chance(0.7, 0.6, 0.8)
    assert np.isclose(p + qualifiers.chance(0.3, 0.4, -0.8), 1)
    assert p > qualifiers.chance(0.7, 0.6, 0)
