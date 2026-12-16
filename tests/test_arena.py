"""The round simulator in web/arena.js, run with Node. Skipped when Node isn't installed."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ARENA = Path(__file__).parent.parent / "web" / "arena.js"
node = shutil.which("node")


def run(js):
    code = f"const ARENA = {json.dumps(str(ARENA))}; const A = require({json.dumps(str(ARENA))}); let s = 5; A.setRandom(() => (s = (s * 16807) % 2147483647) / 2147483647);\n{js}"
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


@pytest.mark.skipif(not node, reason="needs Node")
def test_on_every_real_map_both_teams_can_walk_to_every_site():
    out = run("""console.log(JSON.stringify(A.NAMES.map(name => { const G = A.geo(name);
  return { name, sites: G.sites.length - 1, spots: Math.min(...G.sites.slice(1).map(s => s.spots.length)), start: G.start.map(s => s.length),
    far: Math.max(...G.sites.slice(1).flatMap(s => G.start.flat().map(([x, y]) => s.d[Math.floor(y * 2) * G.cw + Math.floor(x * 2)]))) }; })))""")
    assert len(out) == 13
    for m in out:
        assert m["sites"] == (3 if m["name"] in ("Haven", "Lotus") else 2), m
        assert m["spots"] >= 5 and min(m["start"]) >= 5 and m["far"] < 100, m  # 1e9 would mean no way there


@pytest.mark.skipif(not node, reason="needs Node")
def test_a_recorded_round_shows_players_where_they_really_were_and_who_died():
    out = run("""const G = A.geo("Abyss"), [[ma, mb, mc], [md, me, mf]] = require(ARENA.replace("arena.js", "maps.js")).ARENA_MAPS.Abyss.game;
const game = ([x, y]) => { const u = x * 2 - mc, v = y * 2 - mf, det = ma * me - mb * md;  // units to a game position (undo the map's fit)
  return [(me * u - mb * v) / det, (ma * v - md * u) / det]; };
const a = G.start[0][0], b = G.sites[1].at, rest = G.start[1][0];
const row = (t, p, alive, kills) => [t, ...Array.from({ length: 10 }, (_, k) => k === 0 ? [...game(p), alive, 0] : k === 5 ? [...game(rest), 1, kills] : [...game(rest), 1, 0])];
const R = A.recorded({ map: "Abyss", teams: [{ names: [..."abcde"] }, { names: [..."fghij"] }], attack: 0, winner: 1, how: 0, samples: [row(0, a, 1, 0), row(8, b, 1, 0), row(12, b, 0, 1)] });
let through = 0; const u = R.units[0], at8 = [];
while (!R.over) { A.step(R, A.DT); if (G.wall[Math.floor(u.y * 2) * G.cw + Math.floor(u.x * 2)]) through++; if (Math.abs(R.t - 8) < .02) at8.push(Math.hypot(u.x - b[0], u.y - b[1])); }
console.log(JSON.stringify({ through, at8: Math.min(...at8), alive: u.alive, feed: R.feed.map(f => [f.by && f.by.name, f.v.name]), over: R.over }))""")
    assert out["at8"] < .5 and out["through"] == 0  # at the site on time, and round the walls
    assert not out["alive"] and out["feed"] == [["f", "a"]]
    assert out["over"] == {"team": 1, "how": 0}
