import copy
import json

import numpy as np
import pytest

import bots
import data
import features
import history
from collect import DB

pytestmark = pytest.mark.skipif(not DB.exists(), reason="needs data/matches.db")


@pytest.fixture(scope="module")
def setup():
    return [m for m in history.without_grid(history.load()) if m["year"] >= 2024 and m["pa"] and m["pb"]][:400], json.loads(bots.SETTINGS.read_text())


def test_inputs_ignore_the_result(setup):
    """Change the last match's result, scores and stats: its inputs must not move."""
    series, settings = setup
    X, _ = features.build(series, settings)
    fake = copy.deepcopy(series)
    m = fake[-1]
    m["a_won"], m["games"] = 1 - m["a_won"], history.swap(m["games"])
    assert np.array_equal(features.build(fake, settings)[0][-1], X[-1])


def test_swapping_teams_flips_every_input(setup):
    series, settings = setup
    other = [m | {"a": m["b"], "b": m["a"], "pa": m["pb"], "pb": m["pa"], "a_won": 1 - m["a_won"], "games": history.swap(m["games"])} for m in series]
    assert np.allclose(features.build(series, settings)[0], -features.build(other, settings)[0], atol=1e-6)


def test_swap_moves_stats_with_their_team():
    m = next(m for m in data.load() if m["year"] == 2025)
    g, h = m["games"][0], history.swap(m["games"])[0]
    assert (g["a"], g["stats_a"], g["agents_b"], g["map"]) == (h["b"], h["stats_b"], h["agents_a"], h["map"])
    assert history.swap([h])[0] == g
