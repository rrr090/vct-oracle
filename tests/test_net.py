import copy

import numpy as np
import pytest

torch = pytest.importorskip("torch")
import history
import net
from collect import DB

pytestmark = pytest.mark.skipif(not DB.exists(), reason="needs data/matches.db")
C = net.SETUP | {"epochs": 1}


@pytest.fixture(scope="module")
def series():
    return [m for m in history.without_grid(history.load()) if m["year"] >= 2024 and net.usable(m)][250:550]


@pytest.fixture(scope="module")
def trained(series):
    return net.Job(series).train(C, 9999)


def test_predictions_ignore_their_own_result_and_the_future(series, trained):
    before = net.Job(series).chances(trained, C)
    fake = copy.deepcopy(series)
    for m in fake[200:]:
        m["a_won"], m["games"] = 1 - m["a_won"], history.swap(m["games"])
    after = net.Job(fake).chances(trained, C)
    assert np.array_equal(before[:201], after[:201])
    assert not np.allclose(before[250:], after[250:])  # but later predictions do use earlier results


def test_swapping_teams_flips_the_chance(series, trained):
    other = [m | {"a": m["b"], "b": m["a"], "pa": m["pb"], "pb": m["pa"], "a_won": 1 - m["a_won"], "games": history.swap(m["games"])} for m in series]
    assert np.allclose(net.Job(series).chances(trained, C), 1 - net.Job(other).chances(trained, C), atol=1e-4)


def test_training_ignores_matches_after_the_cutoff(series):
    fake = copy.deepcopy(series)
    late = [m for m in fake if m["year"] >= 2025]
    for m in late:
        m["a_won"], m["games"] = 1 - m["a_won"], history.swap(m["games"])
    a, b = net.Job(series).train(C, 2025), net.Job(fake).train(C, 2025)
    assert late and all(torch.equal(x, y) for x, y in zip(a.parameters(), b.parameters()))


def test_unplayed_match_gets_a_chance_and_changes_nothing(series, trained):
    new = series[-1] | {"id": -1, "a_won": None, "games": [], "date": series[-1]["date"]}
    p = net.Job(series + [new]).chances(trained, C)
    assert 0 < p[-1] < 1
    assert np.array_equal(p[:-1], net.Job(series).chances(trained, C))
