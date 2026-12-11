"""The round simulator in web/arena.js, run with Node. Skipped when Node isn't installed."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ARENA = Path(__file__).parent.parent / "web" / "arena.js"
node = shutil.which("node")


def run(js):
    code = f"const A = require({json.dumps(str(ARENA))}); let s = 5; A.setRandom(() => (s = (s * 16807) % 2147483647) / 2147483647);\n{js}"
    return json.loads(subprocess.run([node, "-e", code], capture_output=True, text=True, check=True, timeout=120).stdout)


@pytest.mark.skipif(not node, reason="needs Node")
def test_the_chance_for_a_series_turns_into_map_and_round_chances_that_give_it_back():
    out = run("const k = A.skills(0.7, 3); console.log(JSON.stringify({ k, back: A.firstTo(k.q, 2), map: A.mapWin(k.r) }))")
    assert out["back"] == pytest.approx(0.7, abs=1e-6)
    assert out["map"] == pytest.approx(out["k"]["q"], abs=1e-6)
    assert out["k"]["a"] > 0 > out["k"]["b"]


@pytest.mark.skipif(not node, reason="needs Node")
def test_matches_end_with_a_winner_and_maps_end_at_13_or_after_overtime():
    out = run("""const res = [];
for (let i = 0; i < 3; i++) {
  const M = A.newMatch({ teams: [{ names: [..."abcde"], skill: .2 }, { names: [..."fghij"], skill: -.2 }], bestOf: 3, to: 13 });
  while (!M.over) A.playRound(M);
  res.push({ winner: M.over.team, maps: M.maps.map(m => m.score) });
}
console.log(JSON.stringify(res))""")
    for m in out:
        assert sum(max(s) > min(s) and s.index(max(s)) == m["winner"] for s in m["maps"]) == 2
        for a, b in m["maps"]:
            assert max(a, b) == 13 and min(a, b) <= 11 or abs(a - b) == 2 and min(a, b) >= 12


@pytest.mark.skipif(not node, reason="needs Node")
def test_you_can_play_a_whole_game_to_7_without_errors():
    out = run("""const M = A.newMatch({ teams: [{ names: ["You", ..."bcde"], skill: 0 }, { names: [..."fghij"], skill: 0 }], bestOf: 1, to: 7, human: true });
let n = 0, k = {};
while (!M.over) { if (n++ % 15 === 0) k = { mx: Math.cos(n), my: Math.sin(n), aim: n, fire: n % 2 === 0, use: n % 3 === 0 }; A.step(M.round, A.DT, k); if (M.round.over) A.endRound(M); }
console.log(JSON.stringify(M.maps[0].score))""")
    assert max(out) == 7


@pytest.mark.skipif(not node, reason="needs Node")
def test_a_round_found_to_end_like_a_real_one_plays_the_same_again_from_its_seed():
    out = run("""const want = { winner: 1, attack: 0, how: 2, planted: 1, kills: [3, 5], first: 0 };
const o = { teams: [{ names: [..."abcde"], skill: 0 }, { names: [..."fghij"], skill: .4 }], attack: 0 };
let seed = null; for (let i = 0; i < 40 && seed === null; i++) seed = A.search(o, want, 50, 2);
const R = A.newRound({ ...o, seed }); while (!R.over) A.step(R, A.DT);
console.log(JSON.stringify({ fits: A.fits(A.outcome(R), want, 2), seed }))""")
    assert out["seed"] is not None and out["fits"]
