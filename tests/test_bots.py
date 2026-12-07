import copy
import math

import numpy as np

from bots import MODELS, logloss, market
from data import load
from ratings import series_prob


def test_series_prob():
    assert series_prob(0.5, 2) == 0.5
    assert math.isclose(series_prob(0.6, 2), 0.36 + 2 * 0.36 * 0.4)
    assert series_prob(0.6, 3) > series_prob(0.6, 2) > series_prob(0.6, 1)


def test_coins_are_conserved_and_rank_like_log_loss():
    rng = np.random.default_rng(1)
    y = rng.integers(0, 2, 60)
    bots = {str(i): rng.uniform(0.1, 0.9, 60) for i in range(4)}
    names, path = market(bots, y)
    assert np.allclose(path.sum(1), 4000)
    ll = [logloss(bots[n], y).sum() for n in names]
    assert math.isclose(math.log(path[-1][0] / path[-1][1]), ll[1] - ll[0], rel_tol=1e-6)


def test_prediction_ignores_the_result():
    """Flip the result and scores of a match: the prediction made before it must not move."""
    s = load()[-900:-700]
    for cls in MODELS.values():
        a, b = cls(), cls()
        for m in s[:-1]:
            a.learn(m), b.learn(m)
        fake = copy.deepcopy(s[-1])
        fake["a_won"] = 1 - fake["a_won"]
        for g in fake["games"]:
            g["a"], g["b"] = g["b"], g["a"]
        assert a.predict(s[-1]) == b.predict(fake)
