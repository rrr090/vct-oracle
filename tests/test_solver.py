import copy
import math

import pytest

import history
import solver
from collect import DB

pytestmark = pytest.mark.skipif(not DB.exists(), reason="needs data/matches.db")


@pytest.fixture(scope="module")
def series():
    return [m for m in history.load() if m["year"] >= 2024][:1500]


def test_solver_never_sees_its_own_day_or_later(series):
    day = int(series[1200]["date"].timestamp() // 86400)
    fake = copy.deepcopy(series)
    for m in fake:
        if m["date"].timestamp() // 86400 >= day:
            m["a_won"], m["games"] = 1 - m["a_won"], history.swap(m["games"])
    one, two = solver.Solver(series), solver.Solver(fake)
    one.solve(day), two.solve(day)
    assert one.predict(series[1200]) == two.predict(series[1200])


def test_swapping_teams_flips_the_chance(series):
    s = solver.Solver(series)
    s.solve(series[-1]["date"].timestamp() / 86400)
    m = series[-1]
    other = m | {"a": m["b"], "b": m["a"], "pa": m["pb"], "pb": m["pa"]}
    assert math.isclose(s.predict(m), 1 - s.predict(other), abs_tol=1e-9)


def test_unknown_teams_are_even(series):
    s = solver.Solver(series)
    s.solve(series[-1]["date"].timestamp() / 86400)
    assert s.predict({"a": "nobody", "b": "no one", "pa": None, "pb": None, "wins_needed": 2}) == 0.5


def test_players_count_even_if_only_one_lineup_is_known(series):
    s = solver.Solver(series)
    s.solve(series[-1]["date"].timestamp() / 86400)
    m = next(m for m in reversed(series) if m["pa"] and m["pb"]) | {"pb": None}
    assert s.predict(m) != s.predict(m | {"pa": None})
