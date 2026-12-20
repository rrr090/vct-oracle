// arena.js: a 5v5 round simulator on the real maps (floor plans and agents in maps.js). No drawing here: that's arena-view.js.
// Watch: a match is played out round by round by bots, each team's aim set so it wins maps as often as the bot expects.
// Replay: rounds that end like a real one, or with everyone where they really were. Play: you are one of the ten.
"use strict";
const Arena = (() => {
  // ---- the maps: floor plans of cells, two cells to a unit; everything else is in units (about 2.2 m) ----
  const FILE = typeof ARENA_MAPS !== "undefined" ? { ARENA_MAPS, ARENA_AGENTS } : require("./maps.js");
  const MAPS = FILE.ARENA_MAPS, AGENTS = FILE.ARENA_AGENTS, NAMES = Object.keys(MAPS), C = 2;
  const SETUPS = { 2: [[1, 1, 0, 2, 2], [1, 1, 2, 2, 2], [1, 1, 1, 2, 2], [1, 0, 0, 2, 2], [1, 1, 0, 0, 2]],  // where defenders start: 0 is mid
    3: [[1, 1, 2, 3, 3], [1, 2, 2, 3, 3], [1, 1, 2, 2, 3], [1, 0, 2, 3, 3], [1, 1, 2, 0, 3]] };
  const T = { hold: 2.3, flash: .45, hear: 1, aim: .22 };  // a still player aims better; how often a flash blinds; how often a bullet hits
  const DT = 1 / 20, ROUND = 100, SPIKE = 45, PLANT = 4, DEFUSE = 7, RUN = 2.7, WALK = 1.5, SIGHT = 30, FOV = .9, R0 = .5;  // they run 6 m/s and see 103 degrees
  const SMOKE = 1.9, FIRE = 1.8;  // how big a smoke and a fire are

  let dice = Math.random, rnd = dice;
  const seeded = seed => () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const pick = a => a[Math.floor(rnd() * a.length)];
  const shuffle = a => { a = a.slice(); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
  const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y), off = (u, p) => Math.hypot(p[0] - u.x, p[1] - u.y);
  const turn = (a, b) => { const d = (b - a) % (2 * Math.PI); return d > Math.PI ? d - 2 * Math.PI : d < -Math.PI ? d + 2 * Math.PI : d; };  // the short way round
  let G = null;  // the map being played on
  const made = {};
  const cell = (x, y) => Math.floor(y * C) * G.cw + Math.floor(x * C);
  const solid = (x, y) => { const i = Math.floor(x * C), j = Math.floor(y * C); return i < 0 || j < 0 || i >= G.cw || j >= G.ch || G.wall[j * G.cw + i] === 1; };

  // distance along a ray (dx, dy a unit vector) to the first wall, at most max
  function ray(x0, y0, dx, dy, max) {
    const { cw, ch, wall } = G;
    x0 *= C; y0 *= C; max *= C;
    let x = Math.floor(x0), y = Math.floor(y0);
    const sx = dx > 0 ? 1 : -1, sy = dy > 0 ? 1 : -1, tdx = dx ? Math.abs(1 / dx) : 1e9, tdy = dy ? Math.abs(1 / dy) : 1e9;
    let tx = dx ? (dx > 0 ? x + 1 - x0 : x0 - x) * tdx : 1e9, ty = dy ? (dy > 0 ? y + 1 - y0 : y0 - y) * tdy : 1e9, t = 0;
    while (t < max) {
      if (tx < ty) { t = tx; tx += tdx; x += sx; } else { t = ty; ty += tdy; y += sy; }
      if (x < 0 || y < 0 || x >= cw || y >= ch || wall[y * cw + x]) return Math.min(t, max) / C;
    }
    return max / C;
  }
  const clear = (ax, ay, bx, by) => { const d = Math.hypot(bx - ax, by - ay); return d < 1e-6 || ray(ax, ay, (bx - ax) / d, (by - ay) / d, d) >= d - 1e-6; };
  const wide = (ax, ay, bx, by) => {  // clear for a body, not just a line
    const d = Math.hypot(bx - ax, by - ay) || 1, ox = -(by - ay) / d * .3, oy = (bx - ax) / d * .3;
    return clear(ax, ay, bx, by) && clear(ax + ox, ay + oy, bx + ox, by + oy) && clear(ax - ox, ay - oy, bx - ox, by - oy);
  };

  // the walk from every cell to one goal: how far (in units) and the next cell on the way. Kept, as goals come back often.
  const DIRS = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1], [1, 1, 1.414], [1, -1, 1.414], [-1, 1, 1.414], [-1, -1, 1.414]];
  function field(goal) {
    const { cw, ch, wall, fields } = G;
    if (fields.has(goal)) return fields.get(goal);
    const d = new Float32Array(cw * ch).fill(1e9), next = new Int32Array(cw * ch).fill(-1), heap = [[0, goal]];
    const push = e => { heap.push(e); let i = heap.length - 1; while (i) { const p = (i - 1) >> 1; if (heap[p][0] <= e[0]) break; heap[i] = heap[p]; i = p; } heap[i] = e; };
    const pop = () => {
      const top = heap[0], e = heap.pop();
      if (heap.length) { let i = 0; for (;;) { let k = 2 * i + 1; if (k >= heap.length) break; if (k + 1 < heap.length && heap[k + 1][0] < heap[k][0]) k++; if (heap[k][0] >= e[0]) break; heap[i] = heap[k]; i = k; } heap[i] = e; }
      return top;
    };
    d[goal] = 0;
    while (heap.length) {
      const [far, cur] = pop();
      if (far > d[cur] + 1e-3) continue;
      const cx = cur % cw, cy = (cur / cw) | 0;
      for (const [dx, dy, w] of DIRS) {
        const nx = cx + dx, ny = cy + dy, n = ny * cw + nx;
        if (nx < 0 || ny < 0 || nx >= cw || ny >= ch || wall[n] || (dx && dy && (wall[cy * cw + nx] || wall[ny * cw + cx]))) continue;  // no cutting corners
        const nd = far + w / C;
        if (nd < d[n] - 1e-4) { d[n] = nd; next[n] = cur; push([nd, n]); }
      }
    }
    if (fields.size > 600) fields.delete(fields.keys().next().value);
    const f = { d, next };
    fields.set(goal, f);
    return f;
  }
  const center = i => [(i % G.cw + .5) / C, (Math.floor(i / G.cw) + .5) / C];
  function findPath(ax, ay, bx, by) {  // the cells to walk through, or null if there's no way
    let g = cell(bx, by), s = cell(ax, ay);
    if (G.wall[g]) return null;
    if (!G.key.has(g)) { const k = G.keys.find(p => Math.hypot(p[0] - bx, p[1] - by) < 1.5 && clear(p[0], p[1], bx, by)); if (k) g = cell(k[0], k[1]); }  // a place walked to before is quicker
    if (G.wall[s]) s = DIRS.map(([dx, dy]) => s + dy * G.cw + dx).find(k => G.wall[k] === 0);  // brushed against a corner
    const { next } = field(g), out = [];
    if (s === undefined || (s !== g && next[s] < 0)) return null;
    for (let k = s; k !== g;) { k = next[k]; out.push(center(k)); }
    return out;
  }

  // a map, ready to play on: where teams start, the sites, the ways in and the places to hold, all worked out from the floor plan
  function geo(name) {
    if (!MAPS[name]) name = NAMES[0];
    if (made[name]) return G = made[name];
    const m = MAPS[name], cw = m.w, ch = m.h, n = cw * ch, wall = new Uint8Array(n), box = new Uint8Array(n), zone = new Uint8Array(n);
    let at = 0;
    for (const [, k, c] of m.rows.matchAll(/(\d+)(\D)/g)) for (let j = 0; j < +k; j++, at++) { wall[at] = c === "#" || c === "o" ? 1 : 0; box[at] = c === "o" ? 1 : 0; zone[at] = "ABC".indexOf(c) + 1; }
    G = made[name] = { name, cw, ch, W: cw / C, H: ch / C, wall, box, zone, fields: new Map(), sites: [null], names: m.names.map(([t, x, y]) => [t, x / C, y / C]), keys: [], key: new Set() };
    const keep = rnd; rnd = seeded(7);  // the same places every time
    const floor = shuffle([...wall.keys()].filter(i => !wall[i]));
    const around = i => [1, -1, cw, -cw, cw + 1, cw - 1, -cw + 1, -cw - 1].map(k => wall[i + k]);
    const spread = (cells, k, gap) => { const out = []; for (const i of cells) { const c = center(i); if (out.every(o => Math.hypot(o[0] - c[0], o[1] - c[1]) >= gap)) out.push(c); if (out.length === k) break; } return out; };
    const att = field(m.attack[1] * cw + m.attack[0]).d, def = field(m.defend[1] * cw + m.defend[0]).d;
    G.start = [floor.filter(i => att[i] < 3).map(center), floor.filter(i => def[i] < 3).map(center)];  // attackers', defenders'
    for (let k = 1; k <= 3; k++) {
      const z = floor.filter(i => zone[i] === k);
      if (!z.length) continue;
      const inner = z.filter(i => !around(i).some(Boolean)), from = inner.length ? inner : z;
      const [mx, my] = [0, 1].map(j => z.reduce((s, i) => s + center(i)[j], 0) / z.length);
      const main = from.reduce((b, i) => Math.hypot(center(i)[0] - mx, center(i)[1] - my) < Math.hypot(center(b)[0] - mx, center(b)[1] - my) ? i : b), P = center(main), d = field(main).d;
      const sees = i => { const c = center(i); return clear(c[0], c[1], P[0], P[1]); };
      const hold = floor.filter(i => d[i] > 1.5 && d[i] < 9 && sees(i));
      const spots = spread(hold.filter(i => around(i).some(Boolean)).concat(hold, z), 8, 2);  // against a wall or a box, in sight of the plant
      const eyes = spots.flatMap(s => [s, ...floor.filter(i => Math.hypot(center(i)[0] - s[0], center(i)[1] - s[1]) < 2 && clear(...center(i), ...s)).slice(0, 5).map(center)]), hidden = i => { const c = center(i); return !eyes.some(s => clear(c[0], c[1], s[0], s[1])); };
      const way = i => att[i] + d[i];
      const near = (lo, hi, ok) => floor.filter(i => d[i] > lo && d[i] < hi && att[i] < def[i] * 1.2 && ok(i)).sort((a, b) => way(a) - way(b));
      const stage = spread([...near(11, 18, hidden), ...near(9, 26, hidden)].filter(i => way(i) < att[main] + 16), 3, 8), wait = spread(near(17, 30, hidden).filter(i => way(i) < att[main] + 16 && att[i] > 5), 3, 5);  // where the team gathers before it goes in
      if (!stage.length) stage.push(...spread(near(9, 24, () => true), 1, 1), ...G.start[0].slice(0, 1));
      if (!wait.length) wait.push(...stage);
      const ring = (lo, hi, side, more) => spread(floor.filter(i => d[i] > lo && d[i] < hi && side[i] + d[i] < side[main] + more).sort((a, b) => side[a] + d[a] - side[b] - d[b]), 3, 3.5);
      const entries = ring(5, 9, att, 8), backs = ring(9, 14, def, 8), chokes = ring(5, 8.5, def, 6);  // where attackers come in, where defenders gather to retake, where a smoke cuts defenders off
      G.sites.push({ name: " ABC"[k], k, at: P, d, plants: spread(from, 4, 1.5), spots, stage, wait, entries: entries.length ? entries : stage, backs: backs.length ? backs : G.start[1].slice(0, 3), chokes });
    }
    const far = i => Math.max(...G.sites.slice(1).map(s => s.d[i]));
    G.mid = spread(floor.filter(i => def[i] < att[i] && G.sites.slice(1).every(s => s.d[i] > 7)).sort((a, b) => far(a) - far(b)), 4, 2.5);
    if (!G.mid.length) G.mid = G.start[1].slice(0, 4);
    for (const p of G.sites.slice(1).flatMap(s => [...s.plants, ...s.spots, ...s.stage, ...s.wait, ...s.entries, ...s.backs]).concat(G.mid)) {  // the places bots walk to, and a few around each
      G.keys.push(p);
      const c = cell(p[0], p[1]);
      p.ring = [p, ...spread(floor.filter(i => { const q = center(i); return Math.hypot(q[0] - p[0], q[1] - p[1]) < 2.4 && clear(q[0], q[1], p[0], p[1]) && i !== c; }), 3, 1.3)];
      for (const q of p.ring) G.key.add(cell(q[0], q[1]));
    }
    rnd = keep;
    return G;
  }
  const around = p => pick(p.ring || [p]);  // a place like p, a step or two away

  // ---- what a team's agents bring: smokes, flashes, a look at who's there, fire on the ground ----
  const KIT = { smoke: { omen: 2, astra: 2, brimstone: 3, viper: 2, harbor: 2, clove: 2, jett: 1 }, flash: { phoenix: 2, skye: 2, breach: 2, kayo: 1, yoru: 2, omen: 1, reyna: 1, gekko: 1, vyse: 1 },
    recon: { sova: 2, fade: 2, cypher: 1, skye: 1, tejo: 1, gekko: 1 }, fire: { viper: 1, brimstone: 1, phoenix: 1, killjoy: 1, kayo: 1, raze: 1, tejo: 1, gekko: 1 } };
  const known = a => Object.values(KIT).some(x => x[a]);
  function kit(agents) {
    if (!agents || !agents.length) return { smoke: 2, flash: 2, recon: 1, fire: 1 };
    const out = {};
    for (const k in KIT) out[k] = Math.min(4, agents.reduce((n, a) => n + (KIT[k][a] || (!known(a) && AGENTS[a] && { smoke: "controller", flash: "initiator" }[k] === AGENTS[a][1] ? 2 : 0)), 0));
    return out;
  }
  // an ability: it starts working at t0 and is gone at t1
  function use(R, kind, team, p, wait = 0) {
    const by = R.units.filter(u => u.alive && u.team === team).sort((a, b) => off(a, p) - off(b, p))[0];
    if (!by || !R.kit[team][kind]) return;
    R.kit[team][kind]--;
    const t0 = R.t + wait, life = { smoke: 15, flash: .6, recon: 2.5, fire: 6 }[kind];
    R.fx.push({ kind, team, by, x: p[0], y: p[1], x0: by.x, y0: by.y, from: R.t, t0, t1: t0 + life, r: { smoke: SMOKE, flash: 6, recon: 8, fire: FIRE }[kind] });
  }
  function effects(R, dt) {  // what the abilities do this tick
    R.smokes = R.fx.filter(f => f.kind === "smoke" && R.t >= f.t0 && R.t < f.t1);
    for (const f of R.fx) {
      if (R.t < f.t0 || R.t >= f.t1 || f.done || f.kind === "smoke") continue;
      for (const u of R.units) {
        if (!u.alive || u.team === f.team || Math.hypot(u.x - f.x, u.y - f.y) > f.r) continue;
        if (f.kind === "fire") { u.burn = R.t + .3; hurt(R, f.by, u, 30 * dt); }
        else if (!u.human && clear(f.x, f.y, u.x, u.y)) {
          if (f.kind === "recon") u.marked = R.t + 3;
          else if (rnd() < T.flash) u.blind = 1 + rnd() * .6;
        }
      }
      if (f.kind !== "fire") f.done = true;
    }
  }
  const smoked = (R, a, b) => R.smokes.some(f => {  // a smoke between two players
    const dx = b.x - a.x, dy = b.y - a.y, d2 = dx * dx + dy * dy;
    if (d2 < 1.4) return false;
    const k = Math.max(0, Math.min(1, ((f.x - a.x) * dx + (f.y - a.y) * dy) / d2));
    return Math.hypot(a.x + dx * k - f.x, a.y + dy * k - f.y) < f.r * .92;
  });

  // ---- guns: only for show, guessed from who won the rounds before ----
  function buys(winners, n, to = 13) {  // what each team buys in round n (from 0): "pistol", "eco", "half" or "full"
    const half = to - 1, start = n >= half ? half : 0;
    if (n >= 2 * half) return ["full", "full"];
    const bank = [800, 800], lost = [0, 0], cost = { pistol: 800, eco: 300, half: 2300, full: 4300 };
    const buy = k => bank[k] >= 3900 ? "full" : bank[k] >= 2300 ? "half" : "eco";
    let now = ["pistol", "pistol"];
    for (let i = start; i < n; i++) {
      for (const k of [0, 1]) {
        const won = winners[i] === k;
        lost[k] = won ? 0 : lost[k] + 1;
        bank[k] = Math.max(0, bank[k] - cost[now[k]]) + (won ? 3400 + (now[k] === "full" ? 1500 : 600) : 1700 + 500 * Math.min(3, lost[k]));
      }
      now = [buy(0), buy(1)];
    }
    return now;
  }
  function guns(buy, agents) {
    const op = buy === "full" && rnd() < .4 ? Math.max(0, (agents || []).findIndex(a => ["jett", "chamber", "yoru"].includes(a))) : -1;
    const from = { pistol: ["ghost", "classic", "sheriff", "frenzy"], eco: ["sheriff", "classic", "ghost", "shorty"], half: ["spectre", "bulldog", "marshal", "sheriff", "stinger"], full: ["vandal", "vandal", "phantom"] }[buy];
    return [0, 1, 2, 3, 4].map(i => i === op ? "operator" : pick(from));
  }

  // ---- a round ----
  const aimOf = skill => Math.exp(.35 * skill) * (.92 + rnd() * .16);
  function unit(team, i, name, skill, x, y, human) {
    return { team, i, who: i, name, agent: "", gun: "", skill, x, y, hp: 100, alive: true, aim: aimOf(skill), human: !!human, angle: Math.atan2(G.H / 2 - y, G.W / 2 - x), want: null,
             path: [], goal: null, target: null, react: 0, cool: 0, still: 1, blind: 0, marked: 0, burn: 0, burst: 0, side: 1, alarm: 0, from: null, recoil: 0, sees: [], kills: 0, next: 0, spotted: -9 };
  }

  // o: { teams: [{ names, skill, agents, guns }, { ... }], attack: team index, human: true if team 0 player 0 is you,
  //      map: its name, seed: the same seed plays the same round again, late: attackers run out of time, save: nobody defuses }
  function newRound(o) {
    rnd = o.seed != null ? seeded(o.seed) : dice;
    geo(o.map);
    const kind = rnd(), rush = kind < .14, slow = kind > .78;
    const R = { t: 0, G, attack: o.attack, defend: 1 - o.attack, units: [], over: null, go: false, goT: 0, save: !!o.save, rush,
                goAt: o.late ? 84 + rnd() * 10 : rush ? 4 + rnd() * 4 : slow ? 62 + rnd() * 24 : 30 + rnd() * 26,
                site: 1 + Math.floor(rnd() * (G.sites.length - 1)), shots: [], feed: [], alert: [null, -1, -1, -1], seen: [null, new Set(), new Set(), new Set()], fx: [], smokes: [],
                kit: o.teams.map(t => kit(t.agents)), human: !!o.human, rng: rnd, plantT: null };
    for (const k of [0, 1]) {
      const tiles = shuffle(G.start[k === o.attack ? 0 : 1]), t = o.teams[k];
      for (let i = 0; i < 5; i++) {
        const u = unit(k, i, t.names[i], t.skill, ...tiles[i], o.human && k === 0 && i === 0);
        u.agent = (t.agents || [])[i] || ""; u.gun = (t.guns || [])[i] || "";
        R.units.push(u);
      }
    }
    const n = G.sites.length - 1, S = G.sites[R.site], att = R.units.filter(u => u.team === R.attack), def = R.units.filter(u => u.team === R.defend);
    // attackers: a duelist goes in first, somebody else carries the spike, and one lurks on the other side of the map
    const first = u => (AGENTS[u.agent] || [])[1] === "duelist" ? 0 : 1, order = shuffle(att).sort((a, b) => first(a) - first(b));
    const other = G.sites[1 + (R.site + Math.floor(rnd() * (n - 1))) % n], split = S.stage.length > 1 && rnd() < .45, spots = shuffle(S.spots);
    R.plant = pick(S.plants);
    order.forEach((u, j) => {
      u.part = rush && j === 4 ? "support" : ["first", "second", "spike", "support", "lurk"][j];
      u.stage = u.part === "lurk" ? pick(other.stage) : S.stage[split && (j === 1 || j === 3) ? 1 : 0];
      u.early = rush ? u.stage : pick((u.part === "lurk" || u.part === "support" && rnd() < .5 ? other : S).wait);  // where it waits before the team gathers
      u.delay = u.part === "lurk" ? 3 + rnd() * 4 : [0, .5, 1.6, 1, 1.3][j];
      u.spot = spots[j % spots.length]; u.hold = around(u.early); u.next = 12 + rnd() * 8;
    });
    const carrier = order.find(u => u.part === "spike" && !u.human) || order.find(u => !u.human);
    R.spike = { carrier, x: carrier.x, y: carrier.y, planted: false, prog: 0, defuse: 0, timer: 0 };
    const setup = shuffle(pick(SETUPS[n])), free = [shuffle(G.mid), ...G.sites.slice(1).map(s => shuffle(s.spots))];
    def.forEach((u, j) => {
      u.home = setup[j]; u.spot = free[u.home].pop() || around(G.sites[Math.max(1, u.home)].spots[0]); u.rotDelay = 2 + rnd() * 4; u.next = 18 + rnd() * 12;
      u.face = pick(u.home ? G.sites[u.home].entries : G.start[0]); u.hold = u.spot;
      if (u.home && rnd() < .1) { u.hold = around(pick(G.sites[u.home].entries)); u.push = 14 + rnd() * 12; }  // steps out early for a look, then falls back
    });
    return R;
  }
  const zoneAt = u => G.zone[cell(u.x, u.y)];
  const where = e => {  // which site an attacker seen here is going for, if any
    const i = cell(e.x, e.y), s = G.sites.slice(1).reduce((b, x) => x.d[i] < b.d[i] ? x : b);
    return s.d[i] < 11 ? s.k : 0;
  };
  const alive = (R, k) => R.units.filter(u => u.alive && u.team === k);
  function plantSpike(R) {
    const sp = R.spike, z = zoneAt(sp);
    if (z) R.site = z;
    R.planter = sp.carrier; R.plantT = R.t;
    Object.assign(sp, { planted: true, carrier: null, timer: SPIKE });
    const S = G.sites[R.site], watch = shuffle([...S.spots, ...S.entries].filter(p => clear(p[0], p[1], sp.x, sp.y)));  // spread out where they can see the spike
    alive(R, R.attack).forEach((x, j) => { x.spot = watch.length ? watch[j % watch.length] : S.spots[0]; x.face = j % 2 ? pick(S.backs) : [sp.x, sp.y]; });
    alive(R, R.defend).forEach(x => { x.back = around(pick(S.backs)); });
    const a = alive(R, R.attack).length, d = alive(R, R.defend).length;
    if (d < a && rnd() < (a - d > 1 ? .4 : .08)) R.save = true;  // too many of them: keep the guns for the next round
    R.retakeAt = R.t + 7 + rnd() * 7;
  }
  const HOW = { "won the fight": 0, "the spike went off": 1, "defused the spike": 2, "held until time ran out": 3 };  // as in the real data
  function end(R, team, why) { if (!R.over) R.over = { team, why, how: HOW[why] }; }
  function hurt(R, by, v, dmg) {
    if (!v.alive) return;
    v.hp -= dmg;
    if (v.hp > 0) return;
    v.hp = 0; v.alive = false; by.kills++;
    R.feed.push({ t: R.t, by, v, head: dmg >= 150 });
    if (R.spike.carrier === v) Object.assign(R.spike, { carrier: null, x: v.x, y: v.y, prog: 0 });
    for (const m of R.units) if (m.alive && m.team === v.team && !m.human && dist(m, v) < 8) { m.trade = [v.x, v.y]; m.tradeT = R.t + 2.5; m.from = [by.x, by.y]; }  // friends nearby go for the trade
  }
  function shoot(R, u, e) {
    u.cool = .11 + rnd() * .05; u.burst++;
    const d = dist(u, e), p = T.aim * u.aim * (1 - .4 * Math.min(1, d / SIGHT)) * (u.still < .15 ? .55 : u.still > 1 ? T.hold : 1) * (e.still < .15 ? .85 : 1);
    const hit = rnd() < p;
    R.shots.push({ x0: u.x, y0: u.y, x1: hit ? e.x : e.x + (rnd() - .5) * 1.6, y1: hit ? e.y : e.y + (rnd() - .5) * 1.6, t: R.t, team: u.team });
    e.alarm = R.t + .8; e.from = [u.x, u.y];
    if (hit) hurt(R, u, e, rnd() < .2 * Math.sqrt(u.aim) ? 150 : 30 + rnd() * 10);
  }
  const look = (u, p) => { u.want = Math.atan2(p[1] - u.y, p[0] - u.x); };
  function walk(u, goal, dt, speed = RUN) {  // true once there
    if (!goal || off(u, goal) < .2) { u.still += dt; return true; }
    if (!u.goal || u.goal[0] !== goal[0] || u.goal[1] !== goal[1] || !u.path.length) {
      u.goal = goal; u.path = off(u, goal) < 6 && wide(u.x, u.y, goal[0], goal[1]) ? [] : findPath(u.x, u.y, goal[0], goal[1]);
      if (!u.path) { u.path = []; u.still += dt; return true; }
      u.path.push(goal);
    }
    const P = u.path;
    while (P.length > 1 && wide(u.x, u.y, P[1][0], P[1][1])) P.shift();
    const [tx, ty] = P[0], dx = tx - u.x, dy = ty - u.y, d = Math.hypot(dx, dy), s = speed * dt;
    if (d <= s) { u.x = tx; u.y = ty; P.shift(); } else { u.x += dx / d * s; u.y += dy / d * s; }
    if (P.length) look(u, P[Math.min(2, P.length - 1)]);  // looks round the next corner early
    u.still = 0;
    return false;
  }
  function fight(R, u, dt) {  // true if busy fighting
    const e = u.sees.includes(u.target) ? u.target : u.sees.reduce((b, x) => !b || dist(u, x) < dist(u, b) ? x : b, null);
    if (!e) { u.target = null; u.burst = 0; return false; }
    if (e !== u.target) { u.target = e; u.react = (.26 + rnd() * .14) / Math.exp(.2 * u.skill) * (u.still > 1 ? .7 : 1) * (e.marked > R.t || u.tradeT > R.t ? .75 : 1); }
    look(u, [e.x, e.y]);
    u.still += dt; u.react -= dt;
    if (u.burst > 4 && u.cool <= 0) { u.burst = 0; u.cool = .25 + rnd() * .25; u.side = rnd() < .5 ? 1 : -1; }  // a burst, then a step sideways
    if (u.burst === 0 && u.cool > .12) {
      const a = Math.atan2(e.y - u.y, e.x - u.x) + u.side * Math.PI / 2, x = u.x + Math.cos(a) * 1.8 * dt, y = u.y + Math.sin(a) * 1.8 * dt;
      if (!solid(x, y) && clear(x, y, e.x, e.y)) { u.x = x; u.y = y; u.still = Math.min(u.still, .2); u.path = []; }
    }
    if (u.react <= 0 && u.cool <= 0 && u.blind <= 0 && Math.abs(turn(u.angle, u.want)) < .35) shoot(R, u, e);
    return true;
  }
  function attacker(R, u, dt) {
    const sp = R.spike, S = G.sites[R.site];
    if (sp.planted) {
      const closest = () => alive(R, R.attack).reduce((b, x) => dist(x, sp) < dist(b, sp) ? x : b) === u;
      if (R.defuser && sp.defuse > 0 && (sp.defuse > 3.5 || closest())) { if (walk(u, [sp.x, sp.y], dt)) look(u, [sp.x, sp.y]); }  // someone is defusing: stop them
      else if (walk(u, u.spot, dt)) look(u, u.face);
      return;
    }
    if (!sp.carrier) {
      const mates = alive(R, R.attack).filter(x => !x.human);
      if (mates.reduce((b, x) => dist(x, sp) < dist(b, sp) ? x : b) === u) {
        if (dist(u, sp) < .6) sp.carrier = u; else { walk(u, [sp.x, sp.y], dt); return; }
      }
    }
    if (u.trade && u.tradeT > R.t && sp.carrier !== u && wide(u.x, u.y, u.trade[0], u.trade[1])) { walk(u, u.trade, dt); look(u, u.from); return; }
    if (!R.go) {  // spread out and wait, then gather
      if (R.gather && u.part !== "lurk" && !u.gathered) { u.gathered = true; u.hold = around(u.stage); }
      else if (R.t > u.next && !R.gather) { u.next = R.t + 5 + rnd() * 6; u.hold = around(u.early); }
      if (walk(u, u.hold, dt, R.rush || R.gather || R.t < 8 ? RUN : WALK)) look(u, u.part === "lurk" ? G.sites[where(u) || R.site].at : S.at);
      return;
    }
    if (R.t < R.goT + u.delay) { u.still += dt; look(u, S.at); return; }
    const deep = S.d[cell(u.x, u.y)];
    if (sp.carrier === u) {
      const busy = R.t < R.goT + 6 && deep < 8 && R.units.some(e => e.alive && e.team === R.defend && e.spotted > R.t - 1.5 && Math.hypot(e.x - R.plant[0], e.y - R.plant[1]) < 8);
      if (busy) { u.still += dt; look(u, S.at); }  // let the others clear it first
      else if (off(u, R.plant) < .4) {
        u.still += dt; sp.prog += dt; look(u, S.backs[0]);
        if (sp.prog >= PLANT) plantSpike(R);
      } else { sp.prog = 0; walk(u, R.plant, dt); }
      return;
    }
    const there = walk(u, u.spot, dt, deep > 10 ? RUN : RUN * .85);
    if (deep < 10 || there) {  // check the corners on the way in
      if (R.t > (u.checkT || 0)) { u.checkT = R.t + .5 + rnd() * .5; u.check = pick(there ? S.backs : S.spots); }
      if (there || clear(u.x, u.y, u.check[0], u.check[1])) look(u, u.check);
    }
  }
  function defender(R, u, dt) {
    const sp = R.spike, foes = alive(R, R.attack).length;
    if (sp.planted) {
      const mates = alive(R, R.defend), S = G.sites[R.site], home = () => u.hide || (u.hide = pick(G.start[1]));
      if (R.defuser !== u && R.save && (sp.timer < DEFUSE + 3 || mates.length < foes)) return walk(u, home(), dt);  // save: back to spawn
      if (foes && R.defuser !== u && sp.timer < DEFUSE - sp.defuse && dist(u, sp) < 12) return walk(u, home(), dt);  // too late: run
      if (dist(u, sp) < .7 && (!R.defuser || R.defuser === u)) {
        R.defuser = u; u.still += dt; sp.defuse += dt;
        if (sp.defuse >= DEFUSE) { R.defused = u; end(R, R.defend, "defused the spike"); }
        return;
      }
      if (!R.retake) {  // gather first, then go in together
        R.retake = !foes || sp.timer < 22 || R.t > R.retakeAt || mates.every(x => off(x, x.back) < 2.5);
        if (R.retake && foes) {
          if (rnd() < .7) use(R, "flash", R.defend, pick(S.spots), .3);
          if (rnd() < .6) use(R, "recon", R.defend, [sp.x, sp.y], .2);
          if (rnd() < .4) use(R, "smoke", R.defend, [sp.x, sp.y], .4);
        }
        if (!R.retake) { if (walk(u, u.back, dt)) look(u, [sp.x, sp.y]); return; }
      }
      const doer = R.defuser || mates.reduce((b, x) => dist(x, sp) < dist(b, sp) ? x : b);
      if (doer === u || !foes) return walk(u, [sp.x, sp.y], dt);
      if (!u.cover) u.cover = pick(S.spots);  // the others cover
      if (R.t > (u.checkT || 0)) { u.checkT = R.t + .7; u.check = pick(S.entries.concat(S.spots)); }
      if (walk(u, u.cover, dt) || dist(u, sp) < 8) look(u, u.check);
      return;
    }
    if (u.trade && u.tradeT > R.t && wide(u.x, u.y, u.trade[0], u.trade[1])) { walk(u, u.trade, dt, WALK); look(u, u.from); return; }
    for (const { k: s } of G.sites.slice(1)) {
      if (R.alert[s] < 0 || u.home === s || u.moved) continue;
      const last = u.home && !alive(R, R.defend).some(x => x !== u && x.home === u.home);  // the last one there stays until it's clear where they're going
      if (R.t - R.alert[s] > u.rotDelay + (last && R.seen[s].size < 3 ? 7 : 0)) { u.moved = true; u.home = s; u.spot = around(pick(G.sites[s].spots)); u.hold = u.spot; u.face = pick(G.sites[s].entries); u.push = 0; }
    }
    if (u.push && R.t > u.push) { u.push = 0; u.hold = u.spot; }
    else if (!u.push && R.t > u.next) { u.next = R.t + 12 + rnd() * 12; u.hold = rnd() < .5 || !u.home ? around(u.spot) : around(pick(G.sites[u.home].spots)); if (u.home) u.face = pick(G.sites[u.home].entries); }
    if (u.burn > R.t && u.home) { u.next = R.t + 8; u.hold = pick(G.sites[u.home].spots); u.burn = 0; }  // out of the fire
    if (walk(u, u.hold, dt, u.moved || R.t < 14 ? RUN : WALK)) look(u, u.face);
  }
  function bot(R, u, dt) {
    const sp = R.spike;
    if (fight(R, u, dt)) {
      if (sp.carrier === u) sp.prog = 0;
      if (R.defuser === u) stopDefuse(R);
      return;
    }
    if (u.team === R.attack) attacker(R, u, dt); else defender(R, u, dt);
    if (u.from && u.alarm > R.t) look(u, u.from);  // shot at: turn round
  }
  const stopDefuse = R => { R.spike.defuse = R.spike.defuse >= DEFUSE / 2 ? DEFUSE / 2 : 0; R.defuser = null; };  // half a defuse is kept
  function you(R, u, dt, k) {  // the player's own moves: k = { mx, my, aim, fire, use }
    const sp = R.spike, n = Math.hypot(k.mx, k.my), here = zoneAt(u), busy = k.use && ((sp.carrier === u && here) || (sp.planted && u.team === R.defend && dist(u, sp) < 1));
    if (n > .1 && !busy) {
      const s = RUN * 1.1 * dt, nx = u.x + k.mx / n * s, ny = u.y + k.my / n * s, ok = (x, y) => !solid(x - .3, y - .3) && !solid(x + .3, y - .3) && !solid(x - .3, y + .3) && !solid(x + .3, y + .3);
      if (ok(nx, u.y)) u.x = nx;
      if (ok(u.x, ny)) u.y = ny;
      u.still = 0;
    } else u.still += dt;
    u.angle = k.aim;
    if (u.team === R.attack && !sp.planted && !sp.carrier && dist(u, sp) < .7) sp.carrier = u;
    if (busy && sp.carrier === u) {
      sp.prog += dt; sp.x = u.x; sp.y = u.y;
      if (sp.prog >= PLANT) plantSpike(R);
    } else if (sp.carrier === u) sp.prog = 0;
    if (busy && sp.planted) { R.defuser = u; sp.defuse += dt; if (sp.defuse >= DEFUSE) { R.defused = u; end(R, R.defend, "defused the spike"); } }
    else if (R.defuser === u) stopDefuse(R);
    if (!k.fire) u.recoil = Math.max(0, u.recoil - dt * .3);
    if (k.fire && u.cool <= 0 && !busy) {
      u.cool = .11;
      const a = u.angle + (rnd() - .5) * 2 * ((u.still < .15 ? .09 : .012) + u.recoil), dx = Math.cos(a), dy = Math.sin(a);
      u.recoil = Math.min(.08, u.recoil + .014);
      let far = ray(u.x, u.y, dx, dy, 40), hit = null, perp = 0;
      for (const e of R.units) {
        if (!e.alive || e.team === u.team) continue;
        const vx = e.x - u.x, vy = e.y - u.y, along = vx * dx + vy * dy, miss = Math.abs(vx * dy - vy * dx);
        if (along > 0 && along < far && miss < R0) { far = along; hit = e; perp = miss; }
      }
      R.shots.push({ x0: u.x, y0: u.y, x1: u.x + dx * far, y1: u.y + dy * far, t: R.t, team: u.team });
      if (hit) { hit.alarm = R.t + .8; hit.from = [u.x, u.y]; hurt(R, u, hit, perp < .11 ? 150 : 35); }
    }
  }
  function plan(R) {  // what the attackers do as a team
    const mates = alive(R, R.attack).filter(u => !u.human);
    if (!mates.length || R.spike.planted) return;
    if (R.t >= R.goAt - 9) R.gather = true;
    if (!R.go) {
      // it went wrong there, and nothing is lost yet: try another site
      if (!R.switched && !R.human && R.t > 20 && R.t < 62 && mates.length >= 2 && mates.length < 5 && R.alert[R.site] >= 0 && rnd() < .006) {
        R.switched = true;
        const S = pick(G.sites.slice(1).filter(s => s.k !== R.site)), spots = shuffle(S.spots);
        R.site = S.k; R.plant = pick(S.plants); R.goAt = Math.max(R.goAt, R.t + 16); R.gather = true;
        mates.forEach((u, j) => { u.stage = S.stage[0]; u.gathered = false; u.part = u.part === "lurk" ? "support" : u.part; u.spot = spots[j % spots.length]; });
      }
      const ready = mates.every(u => u.part === "lurk" || (u.gathered && off(u, u.hold) < 2));
      if (R.t >= R.goAt && (ready || R.human || R.t >= R.goAt + 9)) {  // everyone in place: in they go, behind their abilities
        R.go = true; R.goT = R.t;
        const S = G.sites[R.site];
        shuffle(S.chokes).slice(0, 2).forEach(p => use(R, "smoke", R.attack, p, .8));
        use(R, "recon", R.attack, S.at, .6);
        if (rnd() < .6) use(R, "fire", R.attack, pick(S.spots), 1);
      }
      return;
    }
    if (!R.flashed) {  // a flash for the first one in
      const S = G.sites[R.site], u = mates.find(x => S.d[cell(x.x, x.y)] < 9);
      if (u) {
        R.flashed = true;
        use(R, "flash", R.attack, S.spots.reduce((b, s) => Math.abs(off(u, s) - 4) < Math.abs(off(u, b) - 4) ? s : b), .2);
        if (rnd() < .5) use(R, "flash", R.attack, S.at, 1.2);
      }
    }
  }
  function step(R, dt, keys) {
    if (R.over) return;
    G = R.G; rnd = R.rng;  // each round keeps its own dice, so a round found in the background plays the same on screen
    if (R.track) return follow(R, dt);
    R.t += dt;
    const U = R.units, sp = R.spike;
    effects(R, dt);
    for (const u of U) u.sees = [];
    for (const u of U) {
      if (u.team !== 0 || !u.alive) continue;
      for (const e of U) {
        if (e.team !== 1 || !e.alive) continue;
        const d = dist(u, e);
        if (d > SIGHT || !clear(u.x, u.y, e.x, e.y) || (R.smokes.length && smoked(R, u, e))) continue;
        const a = Math.atan2(e.y - u.y, e.x - u.x), faces = (x, b) => x.human || d < 2 || Math.abs(turn(x.angle, b)) < FOV;
        if (faces(u, a)) { u.sees.push(e); e.spotted = R.t; }
        if (faces(e, a + Math.PI)) { e.sees.push(u); u.spotted = R.t; }
      }
    }
    for (const u of U) if (u.alive && u.team === R.defend) for (const e of u.sees) { const s = where(e); if (s) { R.seen[s].add(e); if (R.alert[s] < 0) R.alert[s] = R.t; } }
    plan(R);
    if (R.go && R.alert[R.site] < 0 && R.t > R.goT + T.hear) R.alert[R.site] = R.t;  // defenders hear the push coming
    if (R.go && !R.stall && R.alert[R.site] >= 0) {  // and slow it down with a smoke or fire in the way in
      R.stall = true;
      const S = G.sites[R.site];
      if (alive(R, R.defend).some(u => u.home === R.site)) { if (rnd() < .5) use(R, "smoke", R.defend, pick(S.entries), .5); if (rnd() < .5) use(R, "fire", R.defend, pick(S.entries), .8); }
    }
    for (const u of shuffle(U)) {  // a new order every tick, so neither team always shoots first
      if (!u.alive) continue;
      u.cool -= dt; u.blind -= dt;
      if (u.human && keys) { you(R, u, dt, keys); continue; }
      bot(R, u, dt);
      if (u.want !== null) u.angle += Math.max(-9 * dt, Math.min(9 * dt, turn(u.angle, u.want)));
    }
    for (let i = 0; i < U.length; i++) for (let j = i + 1; j < U.length; j++) {  // teammates don't stand inside each other
      const a = U[i], b = U[j];
      if (!a.alive || !b.alive || a.team !== b.team) continue;
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy);
      if (d >= .9 || d < 1e-6) continue;
      const push = (.9 - d) / 2 * .5, ux = dx / d * push, uy = dy / d * push;
      if (!a.human && !solid(a.x - ux, a.y - uy)) { a.x -= ux; a.y -= uy; }
      if (!b.human && !solid(b.x + ux, b.y + uy)) { b.x += ux; b.y += uy; }
    }
    if (R.defuser && (!R.defuser.alive || dist(R.defuser, sp) > 1.2)) stopDefuse(R);
    if (sp.carrier) { sp.x = sp.carrier.x; sp.y = sp.carrier.y; }
    if (!R.keep) R.shots = R.shots.filter(s => R.t - s.t < .12);
    if (sp.planted && !R.over) { sp.timer -= dt; if (sp.timer <= 0) end(R, R.attack, "the spike went off"); }
    if (!alive(R, R.defend).length) end(R, R.attack, "won the fight");
    else if (!alive(R, R.attack).length && !sp.planted) end(R, R.defend, "won the fight");
    else if (!sp.planted && R.t >= ROUND) end(R, R.defend, "held until time ran out");
  }

  // ---- a round that ends the way a real one did ----
  // want: { winner, attack, how, planted, kills: [by team 0, by team 1], first: team with the first kill }
  function outcome(R) {
    return { winner: R.over.team, how: R.over.how, planted: R.spike.planted ? 1 : 0,
             kills: [0, 1].map(k => R.feed.filter(f => f.by.team === k).length), first: R.feed.length ? R.feed[0].by.team : -1 };
  }
  function fits(got, want, level) {  // level 3: everything; 2: kills within one; 1: who won and how; 0: who won
    if (got.winner !== want.winner) return false;
    if (level >= 1 && (got.how !== want.how || got.planted !== want.planted)) return false;
    if (level >= 2 && (want.first >= 0 && got.first !== want.first || got.kills.some((k, i) => Math.abs(k - want.kills[i]) > 1))) return false;
    return level < 3 || got.kills.every((k, i) => k === want.kills[i]);
  }
  function find(o, want, tries, level, who) {  // a seed whose round ends like want, and how far its cast is off; null after this many tries
    for (let i = 0; i < tries; i++) {
      const seed = (Math.random() * 2 ** 31) | 0, R = newRound({ ...o, seed });
      while (!R.over) step(R, DT);
      if (fits(outcome(R), want, level)) return { seed, cost: who ? cast(R, who) : 0 };
    }
    return null;
  }
  const search = (o, want, tries, level) => { const x = find(o, want, tries, level); return x && x.seed; };

  // Give the five bots on each side of a finished round the names of the players who really did what they did: as many kills, dead
  // or alive, planted or defused. who: { does: [[kills, deaths, gun] for each player, side by side], plant, defuse, names, agents, guns }.
  // Returns how far off it still is: 0 if everyone did exactly what they really did.
  const orders = a => a.length < 2 ? [a] : a.flatMap((x, i) => orders(a.filter((_, j) => j !== i)).map(r => [x, ...r]));
  const ORDERS = orders([0, 1, 2, 3, 4]);
  function cast(R, who, apply = false) {
    let sum = 0;
    for (const k of [0, 1]) {
      const U = R.units.filter(u => u.team === k), does = who.does[k], did = [[R.attack, R.planter, who.plant], [R.defend, R.defused, who.defuse]];
      const cost = U.map(u => does.map(([kills, deaths], j) => 2 * Math.abs(u.kills - kills) + 2 * Math.abs((u.alive ? 0 : 1) - Math.min(1, deaths))
        + did.filter(([side, man, j0]) => side === k && man && j0 >= 0 && (u === man) !== (j === j0)).length));
      let best = null, low = 1e9;
      for (const p of ORDERS) { let c = 0; for (let i = 0; i < 5; i++) c += cost[i][p[i]]; if (c < low) { low = c; best = p; } }
      sum += low;
      if (apply) U.forEach((u, i) => { const j = best[i]; u.who = j; u.name = who.names[k][j]; u.agent = who.agents ? who.agents[k][j] : u.agent; u.gun = does[j][2] || (who.guns ? who.guns[k][j] : u.gun); });
    }
    return sum;
  }

  // ---- a round recorded live: where the players really were ----
  // o: { map, teams: [{ names, agents, guns }, ...], attack, winner, how, planted, planter: which attacker, plant: when (if known),
  //      samples: [[seconds, [x, y, alive, kills, health, gun], ...ten players, team 0 first]] }
  function recorded(o) {
    geo(o.map);
    const [[a, b, c], [d, e, f]] = MAPS[G.name].game, S = o.samples, at = s => [(a * s[0] + b * s[1] + c) / C, (d * s[0] + e * s[1] + f) / C];  // game position to units
    const R = { t: 0, G, rng: dice, track: true, attack: o.attack, defend: 1 - o.attack, units: [], over: null, shots: [], feed: [], fx: [], smokes: [], end: S[S.length - 1][0] + 1.5, result: o, plantT: null,
                spike: { carrier: null, gone: true, x: 0, y: 0, planted: false, prog: 0, defuse: 0, timer: 0 } };
    for (let k = 0; k < 10; k++) {
      const t = o.teams[k < 5 ? 0 : 1], u = unit(k < 5 ? 0 : 1, k % 5, t.names[k % 5], 0, ...at(S[0][k + 1]));
      u.agent = (t.agents || [])[k % 5] || ""; u.gun = S.map(s => s[k + 1][5]).filter(Boolean).pop() || (t.guns || [])[k % 5] || "";
      u.alive = !!S[0][k + 1][2]; u.hp = u.alive ? S[0][k + 1][4] ?? 100 : 0; u.legs = [];
      for (let i = 1; i < S.length; i++) {
        const p = at(S[i - 1][k + 1]), q = at(S[i][k + 1]), dies = S[i - 1][k + 1][2] && !S[i][k + 1][2], t0 = S[i - 1][0], t1 = S[i][0];
        const way = [p, ...(solid(...p) || solid(...q) || clear(...p, ...q) ? [] : findPath(...p, ...q) || []), q];  // round corners, not through walls
        const len = way.slice(1).map((x, j) => Math.hypot(x[0] - way[j][0], x[1] - way[j][1]));
        u.legs.push({ t0, t1: dies ? t0 + (t1 - t0) * .6 : t1, dies, way, len, total: len.reduce((x, y) => x + y, 0), kills: S[i][k + 1][3] - S[i - 1][k + 1][3] || 0, hp: S[i][k + 1][4] ?? 100 });
      }
      R.units.push(u);
    }
    if (o.planted) {  // where and when: GRID says who planted, and they stood still on a site for a few seconds
      const u = R.units.find(x => x.team === o.attack && x.i === o.planter), on = p => !solid(...p) && G.zone[cell(...p)] > 0, last = l => l.way[l.way.length - 1];
      const legs = (u ? u.legs : []).filter(l => on(last(l)));
      const l = o.plant != null ? legs.reduce((x, y) => !x || Math.abs(y.t1 - o.plant) < Math.abs(x.t1 - o.plant) ? y : x, null) : legs.find(x => on(x.way[0]) && x.total < 1.2) || legs[0];
      if (l) R.planted = { t: o.plant ?? l.t1, x: last(l)[0], y: last(l)[1], u };
    }
    return R;
  }
  function follow(R, dt) {
    R.t += dt;
    const sp = R.spike, p = R.planted;
    for (const u of R.units) {
      while (u.legs.length && R.t >= u.legs[0].t1) {  // reached the next recorded moment
        const l = u.legs.shift(), [x, y] = l.way[l.way.length - 1];
        u.x = x; u.y = y; u.hp = l.hp;
        if (l.kills > 0) u.kills += l.kills;
        if (l.dies) {
          u.alive = false; u.hp = 0;
          const by = R.units.find(e => e.team !== u.team && (e.legs[0] && e.legs[0].t0 === l.t0 ? e.legs[0].kills : 0) > R.feed.filter(f => f.by === e && f.leg === l.t0).length);
          R.feed.push({ t: R.t, by: by || null, v: u, leg: l.t0 });
          if (by) { R.shots.push({ x0: by.x, y0: by.y, x1: u.x, y1: u.y, t: R.t, team: by.team, long: true }); look(by, [u.x, u.y]); }
        }
      }
      const l = u.legs[0];
      if (!u.alive) continue;
      if (l && R.t >= l.t0 && l.total >= .05) {
        let go = l.total * (R.t - l.t0) / (l.t1 - l.t0), j = 0;
        while (j < l.len.length - 1 && go > l.len[j]) go -= l.len[j++];
        const [a, b] = [l.way[j], l.way[j + 1]], f = Math.min(1, go / (l.len[j] || 1));
        u.x = a[0] + (b[0] - a[0]) * f; u.y = a[1] + (b[1] - a[1]) * f;
        if (l.total > .6) u.want = Math.atan2(b[1] - a[1], b[0] - a[0]);
      }
      if (u.want !== null) u.angle += Math.max(-6 * dt, Math.min(6 * dt, turn(u.angle, u.want)));
    }
    if (p && !sp.planted && R.t >= p.t) { Object.assign(sp, { planted: true, gone: false, x: p.x, y: p.y, timer: SPIKE }); R.plantT = p.t; }
    else if (p && !sp.planted && R.t > p.t - PLANT) Object.assign(sp, { gone: false, x: p.x, y: p.y, prog: R.t - p.t + PLANT });
    if (sp.planted) sp.timer = Math.max(0, sp.timer - dt);
    if (R.t >= R.end) R.over = { team: R.result.winner, how: R.result.how };
  }

  // ---- a whole round on tape, to watch forwards and backwards ----
  const WIDE = 45;  // numbers per moment: x, y, angle and health of ten players, then the spike
  const spikeNow = R => { const sp = R.spike; return [sp.x, sp.y, sp.gone ? 12 : sp.planted ? 11 : sp.carrier ? R.units.indexOf(sp.carrier) : 10, sp.planted ? sp.defuse / DEFUSE : sp.prog / PLANT, sp.timer]; };
  function tape(R) {  // plays the round to its end
    const data = [], grab = () => { for (const u of R.units) data.push(u.x, u.y, u.angle, u.alive ? Math.max(1, u.hp) : 0); data.push(...spikeNow(R)); };
    R.keep = true; grab();
    while (!R.over) { step(R, DT); grab(); }
    return { R, G: R.G, track: !!R.track, attack: R.attack, data: Float32Array.from(data), n: data.length / WIDE, end: (data.length / WIDE - 1) * DT, over: R.over, plantT: R.plantT, feed: R.feed };
  }
  function at(tp, t) {  // how things stood t seconds into a taped round, ready to draw
    const { R, data } = tp, f = Math.max(0, Math.min(tp.n - 1, t / DT)), i = Math.floor(f), j = Math.min(tp.n - 1, i + 1), k = f - i, get = (m, c) => data[m * WIDE + c];
    const feed = R.feed.filter(e => e.t <= t);
    const units = R.units.map((u, q) => {
      const c = q * 4, a = get(i, c + 2), hp = get(i, c + 3), mix = x => get(i, x) + (get(j, x) - get(i, x)) * k;
      return { team: u.team, i: u.i, who: u.who, name: u.name, agent: u.agent, gun: u.gun, x: mix(c), y: mix(c + 1), angle: a + turn(a, get(j, c + 2)) * k, hp, alive: hp > 0, kills: feed.filter(e => e.by === u).length };
    });
    const s = get(i, 42);
    return { t, G: tp.G, attack: tp.attack, track: tp.track, units, feed, shots: R.shots.filter(x => x.t <= t && t - x.t < (x.long ? .5 : .12)), fx: R.fx.filter(x => x.from <= t && x.t1 > t),
             spike: { x: get(i, 40), y: get(i, 41), gone: s === 12, planted: s === 11, carrier: s < 10 ? units[s] : null, part: get(i, 43), timer: get(i, 44) }, over: t >= tp.end ? tp.over : null };
  }
  function live(R) {  // the same, for a round being played now
    const [x, y, s, part, timer] = spikeNow(R);
    return { t: R.t, G: R.G, attack: R.attack, units: R.units, feed: R.feed, shots: R.shots, fx: R.fx.filter(f => f.from <= R.t && f.t1 > R.t), spike: { x, y, gone: false, planted: s === 11, carrier: R.spike.carrier, part, timer }, over: R.over };
  }

  // ---- chances: series -> map -> round, and the aim gap that gives a round chance ----
  const comb = (n, k) => { let v = 1; for (let i = 1; i <= k; i++) v = v * (n - k + i) / i; return v; };
  const firstTo = (q, need) => { let s = 0; for (let k = 0; k < need; k++) s += comb(need - 1 + k, k) * q ** need * (1 - q) ** k; return s; };
  function mapWin(r, to = 13) {  // first to 13, from 12-12 a team must win by two
    const dp = Array.from({ length: to }, () => new Float64Array(to)), ot = r * r / (r * r + (1 - r) * (1 - r));
    let win = 0; dp[0][0] = 1;
    for (let a = 0; a < to; a++) for (let b = 0; b < to; b++) {
      const p = dp[a][b]; if (!p) continue;
      if (a === to - 1 && b === to - 1) { win += p * ot; continue; }
      if (a + 1 === to) win += p * r; else dp[a + 1][b] += p * r;
      if (b + 1 < to) dp[a][b + 1] += p * (1 - r);
    }
    return win;
  }
  const otWin = r => r * r / (r * r + (1 - r) * (1 - r));
  function mapFrom(a, b, r, to = 13) {  // team A's chance to take the map from a-b
    const memo = {}, by = to === 13 ? 2 : 1;
    const f = (x, y) => {
      if (Math.max(x, y) >= to && Math.abs(x - y) >= by) return x > y ? 1 : 0;
      if (by === 2 && x >= to - 1 && y >= to - 1) { const ot = otWin(r); return x === y ? ot : x > y ? r + (1 - r) * ot : r * ot; }
      const k = x + "," + y;
      return k in memo ? memo[k] : (memo[k] = r * f(x + 1, y) + (1 - r) * f(x, y + 1));
    };
    return f(a, b);
  }
  // team A's chance to win a match, where maps are wins, the map is at score, A wins this round with chance now, and any other round and map with r and q
  function seriesFrom({ wins, score, bestOf, r, q, now }) {
    const need = Math.ceil(bestOf / 2), [a, b] = score;
    const left = (x, y) => x >= need ? 1 : y >= need ? 0 : q * left(x + 1, y) + (1 - q) * left(x, y + 1);
    const map = now * mapFrom(a + 1, b, r) + (1 - now) * mapFrom(a, b + 1, r);
    return map * left(wins[0] + 1, wins[1]) + (1 - map) * left(wins[0], wins[1] + 1);
  }
  // team A's chance to win this round, from how many are alive, the spike and the clock; r: its chance before the round
  function roundChance(S, r) {
    if (S.over) return S.over.team === 0 ? 1 : 0;
    const n = k => S.units.filter(u => u.alive && u.team === k).length, a = n(S.attack), d = n(1 - S.attack), sp = S.spike, even = S.attack === 0 ? r : 1 - r;
    let p;
    if (!d) p = 1;
    else if (!a) p = sp.planted ? (sp.timer < DEFUSE * (1 - sp.part) ? .97 : .06) : 0;
    else {
      let z = Math.log(even / (1 - even)) + B.men * Math.log(a / d);
      if (sp.planted) z += B.spike + (sp.timer < 10 ? (10 - sp.timer) * .3 : 0) - sp.part * 3;
      else z -= B.before + Math.max(0, S.t - 65) / 12;
      p = 1 / (1 + Math.exp(-z));
    }
    return S.attack === 0 ? p : 1 - p;
  }
  const B = { men: 3, spike: .9, before: .1 };  // men: from the rounds recorded live
  const solve = (f, target) => { let lo = 0, hi = 1; for (let i = 0; i < 40; i++) { const m = (lo + hi) / 2; if (f(m) < target) lo = m; else hi = m; } return (lo + hi) / 2; };
  const K = 1.21;  // round chance = sigmoid(K * aim gap), averaged over both sides: measured with calibrate()
  function skills(p, bestOf) {  // the aim gap that makes team A win the series with chance p
    const q = bestOf > 1 ? solve(x => firstTo(x, Math.ceil(bestOf / 2)), p) : p, r = solve(mapWin, q), gap = Math.log(r / (1 - r)) / K;
    return { q, r, a: gap / 2, b: -gap / 2 };
  }
  function calibrate(gaps = [-1.5, -.75, 0, .75, 1.5], n = 300, map = NAMES) {  // round win chance for each aim gap, and how often attack wins
    const out = [];
    for (const gap of gaps) {
      let won = 0, attack = 0, time = 0;
      for (let i = 0; i < n; i++) {
        const atk = i % 2, R = newRound({ teams: [{ names: [..."abcde"], skill: gap / 2 }, { names: [..."fghij"], skill: -gap / 2 }], attack: atk, map: typeof map === "string" ? map : map[i % map.length] });
        while (!R.over) step(R, DT);
        won += R.over.team === 0; attack += R.over.team === atk; time += R.t;
      }
      out.push({ gap, round: won / n, attack: attack / n, seconds: time / n });
    }
    return out;
  }
  // ---- a match: maps of first to `to` rounds (13 wins by two after 12-12; 7 is sudden death at 6-6), sides swap at half ----
  // o: { teams: [{ name, names, skill }, ...], bestOf, to, human, agents: map name -> [five agents, five agents] }
  function newMatch(o) {  // o.plays: the maps to play, in order
    rnd = dice;
    const M = { o, plays: o.plays || shuffle(NAMES), maps: [], wins: [0, 0], score: [0, 0], n: 0, first: rnd() < .5 ? 0 : 1, round: null, over: null };
    startRound(M);
    return M;
  }
  function startRound(M) {
    rnd = dice;
    const half = M.o.to - 1, n = M.n;
    const attack = n < half ? M.first : n < 2 * half ? 1 - M.first : (n % 2 ? M.first : 1 - M.first);
    M.mapName = M.plays[M.maps.length % M.plays.length];
    M.winners = n ? M.winners : [];
    const buy = buys(M.winners, n, M.o.to), agents = M.o.agents ? M.o.agents(M.mapName) : [null, null];
    M.play = { teams: M.o.teams.map((t, k) => ({ ...t, agents: agents[k], guns: guns(buy[k], agents[k]) })), attack, human: M.o.human, map: M.mapName, seed: M.o.human ? null : (dice() * 2 ** 31) | 0 };
    M.round = newRound(M.play);
  }
  function endRound(M) {  // after M.round.over: count it, start the next round. Returns "map" or "match" when one ends.
    const w = M.round.over.team;
    M.score[w]++; M.n++; M.winners.push(w);
    const [a, b] = M.score, by = M.o.to === 13 ? 2 : 1;
    let ended = null;
    if (Math.max(a, b) >= M.o.to && Math.abs(a - b) >= by) {
      M.maps.push({ score: [a, b], winner: w }); M.wins[w]++;
      M.score = [0, 0]; M.n = 0; M.first = dice() < .5 ? 0 : 1; ended = "map";
      if (M.wins[w] >= Math.ceil(M.o.bestOf / 2)) { M.over = { team: w }; return "match"; }
    }
    startRound(M);
    return ended;
  }
  function playRound(M) { while (!M.round.over) step(M.round, DT); return endRound(M); }  // the rest of this round, without drawing

  return { NAMES, AGENTS, MAPS, geo, DT, ROUND, SPIKE, PLANT, DEFUSE, newMatch, endRound, playRound, newRound, recorded, search, find, outcome, fits, cast, buys, guns, tape, at, live, step, skills, mapWin, mapFrom,
           seriesFrom, roundChance, firstTo, calibrate, T, B, sight: (on, x, y, dx, dy, max) => { G = on; return ray(x, y, dx, dy, max); }, setRandom: f => { dice = rnd = f; } };
})();
if (typeof module !== "undefined") module.exports = Arena;
