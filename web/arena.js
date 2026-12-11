// arena.js: a made-up top-down map and a small 5v5 round simulator.
// Watch: a match is played out round by round by bots, each team's aim set so it wins maps as often as the bot expects.
// Play: you are one of the ten.
"use strict";
const Arena = (() => {
  // ---- the map, "Quarry": 48 x 32 tiles, attackers start at the bottom, defenders at the top ----
  const W = 48, H = 32, wall = new Uint8Array(W * H).fill(1), cover = new Uint8Array(W * H), zone = new Uint8Array(W * H);
  const fill = (arr, v, [x0, y0, x1, y1]) => { for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) arr[y * W + x] = v; };
  const OPEN = [[18, 1, 29, 5], [22, 6, 25, 7], [18, 8, 29, 16], [21, 17, 24, 20], [21, 21, 28, 22], [26, 23, 28, 25], [18, 26, 29, 30],
    [3, 3, 14, 11], [33, 3, 44, 11], [15, 2, 17, 4], [30, 2, 32, 4], [15, 8, 17, 10], [30, 8, 32, 10],
    [9, 12, 11, 14], [4, 15, 11, 16], [4, 17, 7, 28], [4, 26, 17, 28], [36, 12, 38, 14], [36, 15, 43, 16], [40, 17, 43, 28], [30, 26, 43, 28],
    [8, 19, 20, 20], [29, 21, 39, 22]];
  const BOXES = [[6, 5, 7, 6], [10, 8, 11, 9], [12, 4, 12, 5], [36, 5, 37, 6], [40, 8, 41, 9], [35, 9, 35, 10], [20, 11, 21, 12],
    [26, 13, 27, 14], [24, 22, 24, 22], [6, 21, 7, 21], [40, 21, 41, 21]];
  OPEN.forEach(r => fill(wall, 0, r));
  BOXES.forEach(r => { fill(wall, 1, r); fill(cover, 1, r); });
  fill(zone, 1, [3, 3, 14, 11]); fill(zone, 2, [33, 3, 44, 11]); fill(zone, 3, [18, 1, 29, 5]); fill(zone, 4, [18, 26, 29, 30]);
  const MAP = "Quarry";
  const c = ([x, y]) => [x + .5, y + .5];
  const SITES = [null,
    { name: "A", plant: c([8, 7]), spots: [[5, 9], [9, 4], [13, 10], [4, 4], [12, 7], [8, 10], [4, 7]].map(c),
      stage: { main: c([5, 23]), mid: c([22, 18]), lobby: c([12, 19]) } },
    { name: "B", plant: c([39, 7]), spots: [[42, 9], [38, 4], [34, 10], [43, 4], [35, 7], [39, 10], [43, 7]].map(c),
      stage: { main: c([42, 23]), mid: c([23, 18]), lobby: c([35, 21]) } }];
  const MID = [[23, 10], [19, 14], [28, 15], [24, 13]].map(c);
  const PLANS = [["main", "main", "main", "main", "main"], ["main", "main", "main", "mid", "mid"], ["main", "main", "mid", "mid", "lobby"],
    ["mid", "mid", "mid", "main", "main"], ["lobby", "lobby", "main", "main", "mid"]];
  const SETUPS = [[1, 1, 0, 2, 2], [1, 1, 2, 2, 2], [1, 1, 1, 2, 2], [1, 0, 0, 2, 2], [1, 1, 0, 0, 2]];  // where defenders start: 0 is mid
  const T = { hold: 1.8, flash: .3, hear: 3 };  // a still player aims better; how often a flash blinds
  const DT = 1 / 30, ROUND = 100, SPIKE = 40, PLANT = 4, DEFUSE = 7, SPEED = 4.2, SIGHT = 30, R0 = 0.36;

  let dice = Math.random, rnd = dice;
  const seeded = seed => () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const pick = a => a[Math.floor(rnd() * a.length)];
  const shuffle = a => { a = a.slice(); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
  const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const solid = (x, y) => x < 0 || y < 0 || x >= W || y >= H || wall[Math.floor(y) * W + Math.floor(x)] === 1;

  // distance along a ray (dx, dy a unit vector) to the first wall, at most max
  function cast(x0, y0, dx, dy, max) {
    let x = Math.floor(x0), y = Math.floor(y0);
    const sx = dx > 0 ? 1 : -1, sy = dy > 0 ? 1 : -1, tdx = dx ? Math.abs(1 / dx) : 1e9, tdy = dy ? Math.abs(1 / dy) : 1e9;
    let tx = dx ? (dx > 0 ? x + 1 - x0 : x0 - x) * tdx : 1e9, ty = dy ? (dy > 0 ? y + 1 - y0 : y0 - y) * tdy : 1e9, t = 0;
    while (t < max) {
      if (tx < ty) { t = tx; tx += tdx; x += sx; } else { t = ty; ty += tdy; y += sy; }
      if (x < 0 || y < 0 || x >= W || y >= H || wall[y * W + x]) return Math.min(t, max);
    }
    return max;
  }
  const clear = (ax, ay, bx, by) => { const d = Math.hypot(bx - ax, by - ay); return d < 1e-6 || cast(ax, ay, (bx - ax) / d, (by - ay) / d, d) >= d - 1e-6; };
  const wide = (ax, ay, bx, by) => {  // clear for a body, not just a line
    const d = Math.hypot(bx - ax, by - ay) || 1, ox = -(by - ay) / d * .3, oy = (bx - ax) / d * .3;
    return clear(ax, ay, bx, by) && clear(ax + ox, ay + oy, bx + ox, by + oy) && clear(ax - ox, ay - oy, bx - ox, by - oy);
  };

  // A* on the tiles, 8 directions, no cutting corners
  const DIRS = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1], [1, 1, 1.414], [1, -1, 1.414], [-1, 1, 1.414], [-1, -1, 1.414]];
  function findPath(ax, ay, bx, by) {
    const s = Math.floor(ay) * W + Math.floor(ax), g = Math.floor(by) * W + Math.floor(bx);
    if (wall[s] || wall[g]) return [];
    const cost = new Float32Array(W * H).fill(1e9), prev = new Int32Array(W * H).fill(-1), gx = g % W, gy = (g / W) | 0;
    const heap = [[0, s]]; cost[s] = 0;
    const push = e => { heap.push(e); let i = heap.length - 1; while (i) { const p = (i - 1) >> 1; if (heap[p][0] <= e[0]) break; heap[i] = heap[p]; i = p; } heap[i] = e; };
    const pop = () => {
      const top = heap[0], e = heap.pop();
      if (heap.length) { let i = 0; for (;;) { let k = 2 * i + 1; if (k >= heap.length) break; if (k + 1 < heap.length && heap[k + 1][0] < heap[k][0]) k++; if (heap[k][0] >= e[0]) break; heap[i] = heap[k]; i = k; } heap[i] = e; }
      return top;
    };
    while (heap.length) {
      const [, cur] = pop();
      if (cur === g) break;
      const cx = cur % W, cy = (cur / W) | 0;
      for (const [dx, dy, w] of DIRS) {
        const nx = cx + dx, ny = cy + dy, n = ny * W + nx;
        if (wall[n] || (dx && dy && (wall[cy * W + nx] || wall[ny * W + cx]))) continue;
        const nc = cost[cur] + w;
        if (nc < cost[n]) {
          cost[n] = nc; prev[n] = cur;
          const hx = Math.abs(nx - gx), hy = Math.abs(ny - gy);
          push([nc + Math.max(hx, hy) + .414 * Math.min(hx, hy), n]);
        }
      }
    }
    if (s !== g && prev[g] < 0) return [];
    const out = [];
    for (let k = g; k !== s; k = prev[k]) out.push([k % W + .5, ((k / W) | 0) + .5]);
    return out.reverse();
  }

  // ---- a round ----
  const aimOf = skill => Math.exp(.35 * skill) * (.92 + rnd() * .16);
  function unit(team, i, name, skill, x, y, human) {
    return { team, i, name, skill, x, y, hp: 100, alive: true, aim: aimOf(skill), human: !!human, angle: team ? Math.PI / 2 : -Math.PI / 2,
             path: [], goal: null, target: null, react: 0, cool: 0, still: 1, blind: 0, recoil: 0, sees: [], kills: 0 };
  }
  function spawnTiles([x0, y0, x1, y1]) {
    const all = [];
    for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) if (!wall[y * W + x]) all.push([x + .5, y + .5]);
    return shuffle(all);
  }
  const near = (p, r) => {  // a floor point within r tiles of p, in sight of it
    for (let k = 0; k < 12; k++) { const x = p[0] + (rnd() - .5) * 2 * r, y = p[1] + (rnd() - .5) * 2 * r; if (!solid(x, y) && clear(p[0], p[1], x, y)) return [x, y]; }
    return p.slice();
  };

  // o: { teams: [{ names, skill }, { names, skill }], attack: team index, human: true if team 0 player 0 is you,
  //      seed: the same seed plays the same round again }
  function newRound(o) {
    rnd = o.seed != null ? seeded(o.seed) : dice;
    const R = { t: 0, attack: o.attack, defend: 1 - o.attack, units: [], over: null, why: "", go: false, goAt: o.late ? 84 + rnd() * 12 : 15 + rnd() * 30, save: !!o.save,
                site: rnd() < .5 ? 1 : 2, shots: [], feed: [], alert: [null, -1, -1], flashed: false, flashes: [], human: !!o.human, rng: rnd };
    for (const k of [0, 1]) {
      const tiles = spawnTiles(k === o.attack ? [19, 27, 28, 29] : [19, 2, 28, 4]);
      for (let i = 0; i < 5; i++) R.units.push(unit(k, i, o.teams[k].names[i], o.teams[k].skill, ...tiles[i], o.human && k === 0 && i === 0));
    }
    const S = SITES[R.site], att = R.units.filter(u => u.team === R.attack), def = R.units.filter(u => u.team === R.defend);
    const plan = shuffle(pick(PLANS)), spots = shuffle(S.spots);
    att.forEach((u, j) => { u.route = plan[j]; u.stage = near(S.stage[u.route], 1.2); u.spot = spots[j % spots.length]; });
    const carriers = att.filter(u => !u.human);
    const carrier = carriers.find(u => u.route === "main") || carriers[0];
    R.spike = { carrier, x: carrier.x, y: carrier.y, planted: false, prog: 0, defuse: 0, timer: 0 };
    const setup = shuffle(pick(SETUPS)), free = { 1: shuffle(SITES[1].spots), 2: shuffle(SITES[2].spots), 0: shuffle(MID) };
    def.forEach((u, j) => { u.home = setup[j]; u.spot = free[u.home].pop(); u.rotDelay = 2 + rnd() * 4; });
    return R;
  }
  const where = e => {  // which site an attacker seen here is going for, if any
    const z = zone[Math.floor(e.y) * W + Math.floor(e.x)];
    if (z === 1 || z === 2) return z;
    if (e.y < 17) return e.x < 18 ? 1 : e.x > 29 ? 2 : 0;
    return 0;
  };
  function plantSpike(R) {
    const sp = R.spike, z = zone[Math.floor(sp.y) * W + Math.floor(sp.x)];
    if (z === 1 || z === 2) R.site = z;
    Object.assign(sp, { planted: true, carrier: null, timer: SPIKE });
    R.units.forEach(x => { if (x.team === R.attack) x.spot = near([sp.x, sp.y], 3 + rnd() * 3); });  // watch the spike
  }
  const HOW = { "won the fight": 0, "the spike went off": 1, "defused the spike": 2, "held until time ran out": 3 };  // as in the real data
  function end(R, team, why) { if (!R.over) { R.over = { team, why, how: HOW[why] }; } }
  function hurt(R, by, v, dmg) {
    v.hp -= dmg;
    if (v.hp > 0) return;
    v.hp = 0; v.alive = false; by.kills++;
    R.feed.push({ t: R.t, by, v, head: dmg >= 150 });
    if (R.spike.carrier === v) Object.assign(R.spike, { carrier: null, x: v.x, y: v.y, prog: 0 });
  }
  function shoot(R, u, e) {
    u.cool = .11 + rnd() * .05;
    const d = dist(u, e), p = .24 * u.aim * (1 - .4 * Math.min(1, d / SIGHT)) * (u.still < .15 ? .5 : u.still > 1 ? T.hold : 1) * (e.still < .15 ? .85 : 1);
    const hit = rnd() < p;
    R.shots.push({ x0: u.x, y0: u.y, x1: hit ? e.x : e.x + (rnd() - .5) * 1.6, y1: hit ? e.y : e.y + (rnd() - .5) * 1.6, t: R.t, team: u.team });
    if (hit) hurt(R, u, e, rnd() < .2 * Math.sqrt(u.aim) ? 150 : 30 + rnd() * 10);
  }
  function walk(u, goal, dt, speed = SPEED) {
    if (!goal || Math.hypot(goal[0] - u.x, goal[1] - u.y) < .2) { u.still += dt; return; }
    if (u.goal !== goal || !u.path.length) { u.goal = goal; u.path = findPath(u.x, u.y, goal[0], goal[1]); u.path.push(goal); }
    const P = u.path;
    while (P.length > 1 && wide(u.x, u.y, P[1][0], P[1][1])) P.shift();
    const [tx, ty] = P[0], dx = tx - u.x, dy = ty - u.y, d = Math.hypot(dx, dy), s = speed * dt;
    if (d <= s) { u.x = tx; u.y = ty; P.shift(); } else { u.x += dx / d * s; u.y += dy / d * s; }
    if (d > 1e-6) u.angle = Math.atan2(dy, dx);
    u.still = 0;
  }
  function fight(R, u, dt) {  // true if busy fighting
    const e = u.sees.includes(u.target) ? u.target : u.sees.reduce((b, x) => !b || dist(u, x) < dist(u, b) ? x : b, null);
    if (!e) { u.target = null; return false; }
    if (e !== u.target) { u.target = e; u.react = (.26 + rnd() * .14) / Math.exp(.2 * u.skill) * (u.still > 1 ? .6 : 1); }
    u.angle = Math.atan2(e.y - u.y, e.x - u.x);
    u.still += dt; u.react -= dt;
    if (u.react <= 0 && u.cool <= 0 && u.blind <= 0) shoot(R, u, e);
    return true;
  }
  function bot(R, u, dt) {
    const sp = R.spike, S = SITES[R.site];
    if (fight(R, u, dt)) {
      if (sp.carrier === u) sp.prog = 0;
      if (R.defuser === u) sp.defuse = sp.defuse >= DEFUSE / 2 ? DEFUSE / 2 : 0;
      return;
    }
    if (u.team === R.attack) {
      if (!sp.planted && !sp.carrier) {
        const mates = R.units.filter(x => x.alive && x.team === R.attack && !x.human);
        if (mates.reduce((b, x) => dist(x, sp) < dist(b, sp) ? x : b) === u) {
          if (dist(u, sp) < .6) sp.carrier = u; else return walk(u, [sp.x, sp.y], dt);
        }
      }
      if (sp.carrier === u && R.go && !sp.planted) {
        if (Math.hypot(S.plant[0] - u.x, S.plant[1] - u.y) < .4) {
          u.still += dt; sp.prog += dt; sp.x = u.x; sp.y = u.y;
          if (sp.prog >= PLANT) plantSpike(R);
          return;
        }
        return walk(u, S.plant, dt);
      }
      return walk(u, R.go || sp.planted ? u.spot : u.stage, dt);
    }
    if (sp.planted) {
      const att = R.units.filter(x => x.alive && x.team === R.attack).length, def = R.units.filter(x => x.alive && x.team === R.defend).length;
      if (R.defuser !== u && R.save && (sp.timer < DEFUSE + 3 || def < att)) return walk(u, u.hide || (u.hide = near(c([23, 3]), 2)), dt);  // save: back to spawn
      if (dist(u, sp) < .7 && (!R.defuser || R.defuser === u || !R.defuser.alive)) {
        R.defuser = u; u.still += dt; sp.defuse += dt;
        if (sp.defuse >= DEFUSE) end(R, R.defend, "defused the spike");
        return;
      }
      const mates = R.units.filter(x => x.alive && x.team === R.defend), close = x => dist(x, sp) < 9;
      const together = sp.timer < 20 || mates.every(close);  // retake together, unless time is short
      if (!together && close(u)) { u.still += dt; return; }
      return walk(u, [sp.x, sp.y], dt);
    }
    for (const s of [1, 2]) if (R.alert[s] >= 0 && u.home !== s && !u.moved && R.t - R.alert[s] > u.rotDelay) { u.moved = true; u.home = s; u.spot = pick(SITES[s].spots); }
    walk(u, u.spot, dt);
  }
  function you(R, u, dt, k) {  // the player's own moves: k = { mx, my, aim, fire, use }
    const sp = R.spike, n = Math.hypot(k.mx, k.my), here = zone[Math.floor(u.y) * W + Math.floor(u.x)], busy = k.use && ((sp.carrier === u && (here === 1 || here === 2)) || (sp.planted && u.team === R.defend && dist(u, sp) < 1));
    if (n > .1 && !busy) {
      const s = 4.5 * dt, nx = u.x + k.mx / n * s, ny = u.y + k.my / n * s, ok = (x, y) => !solid(x - .3, y - .3) && !solid(x + .3, y - .3) && !solid(x - .3, y + .3) && !solid(x + .3, y + .3);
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
    if (busy && sp.planted) { R.defuser = u; sp.defuse += dt; if (sp.defuse >= DEFUSE) end(R, R.defend, "defused the spike"); }
    else if (R.defuser === u) { sp.defuse = sp.defuse >= DEFUSE / 2 ? DEFUSE / 2 : 0; R.defuser = null; }
    if (!k.fire) u.recoil = Math.max(0, u.recoil - dt * .3);
    if (k.fire && u.cool <= 0 && !busy) {
      u.cool = .11;
      const a = u.angle + (rnd() - .5) * 2 * ((u.still < .15 ? .09 : .012) + u.recoil), dx = Math.cos(a), dy = Math.sin(a);
      u.recoil = Math.min(.08, u.recoil + .014);
      let far = cast(u.x, u.y, dx, dy, 40), hit = null, perp = 0;
      for (const e of R.units) {
        if (!e.alive || e.team === u.team) continue;
        const vx = e.x - u.x, vy = e.y - u.y, along = vx * dx + vy * dy, off = Math.abs(vx * dy - vy * dx);
        if (along > 0 && along < far && off < R0) { far = along; hit = e; perp = off; }
      }
      R.shots.push({ x0: u.x, y0: u.y, x1: u.x + dx * far, y1: u.y + dy * far, t: R.t, team: u.team });
      if (hit) hurt(R, u, hit, perp < .11 ? 150 : 35);
    }
  }
  function step(R, dt, keys) {
    if (R.over) return;
    rnd = R.rng;  // each round keeps its own dice, so a round found in the background plays the same on screen
    R.t += dt;
    const U = R.units, sp = R.spike;
    for (const u of U) if (u.alive) u.sees = U.filter(e => e.alive && e.team !== u.team && dist(u, e) < SIGHT && clear(u.x, u.y, e.x, e.y));
    for (const u of U) if (u.alive && u.team === R.defend) for (const e of u.sees) { const s = where(e); if (s && R.alert[s] < 0) R.alert[s] = R.t; }
    if (R.human && !R.go) R.go = R.t >= R.goAt;  // when you attack, your team goes at its own time
    if (!R.go) {
      const att = U.filter(u => u.alive && u.team === R.attack && !u.human);  // wait until everyone is in place, then go at the planned time
      R.go = R.t >= R.goAt && (R.t >= R.goAt + 8 || att.every(u => Math.hypot(u.stage[0] - u.x, u.stage[1] - u.y) < 1.5));
    }
    if (R.go && R.alert[R.site] < 0 && R.t > R.goAt + T.hear) R.alert[R.site] = R.t;  // defenders hear the push coming
    if (R.go && !R.flashed) {  // the first one onto the site throws a flash: defenders there may be blinded for a moment
      const first = U.find(u => u.alive && u.team === R.attack && zone[Math.floor(u.y) * W + Math.floor(u.x)] === R.site);
      if (first) {
        R.flashed = true; R.flashes.push({ x: first.x, y: first.y, t: R.t });
        for (const d of U) if (d.alive && d.team === R.defend && !d.human && zone[Math.floor(d.y) * W + Math.floor(d.x)] === R.site && rnd() < T.flash) d.blind = 1 + rnd() * .5;
      }
    }
    for (const u of shuffle(U)) {  // a new order every tick, so neither team always shoots first
      if (!u.alive) continue;
      u.cool -= dt; u.blind -= dt;
      if (u.human && keys) you(R, u, dt, keys); else bot(R, u, dt);
    }
    for (let i = 0; i < U.length; i++) for (let j = i + 1; j < U.length; j++) {  // teammates don't stand inside each other
      const a = U[i], b = U[j];
      if (!a.alive || !b.alive || a.team !== b.team) continue;
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy);
      if (d >= .75 || d < 1e-6) continue;
      const push = (.75 - d) / 2 * .5, ux = dx / d * push, uy = dy / d * push;
      if (!a.human && !solid(a.x - ux, a.y - uy)) { a.x -= ux; a.y -= uy; }
      if (!b.human && !solid(b.x + ux, b.y + uy)) { b.x += ux; b.y += uy; }
    }
    if (sp.carrier) { sp.x = sp.carrier.x; sp.y = sp.carrier.y; }
    R.shots = R.shots.filter(s => R.t - s.t < .12);
    if (sp.planted) { sp.timer -= dt; if (sp.timer <= 0) end(R, R.attack, "the spike went off"); }
    const alive = k => U.some(u => u.alive && u.team === k);
    if (!alive(R.defend)) end(R, R.attack, "won the fight");
    else if (!alive(R.attack) && !sp.planted) end(R, R.defend, "won the fight");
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
  function search(o, want, tries, level) {  // a seed whose round ends like want, or null after this many tries
    for (let i = 0; i < tries; i++) {
      const seed = (Math.random() * 2 ** 31) | 0, R = newRound({ ...o, seed });
      while (!R.over) step(R, DT);
      if (fits(outcome(R), want, level)) return seed;
    }
    return null;
  }

  // ---- drawing ----
  const COLORS = ["#3ee6b0", "#ff4d5e"];
  let base = null;
  function backdrop(s) {
    if (base && base.s === s) return base.c;
    const cv = document.createElement("canvas"); cv.width = W * s; cv.height = H * s;
    const g = cv.getContext("2d");
    g.fillStyle = "#07090d"; g.fillRect(0, 0, cv.width, cv.height);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const i = y * W + x;
      if (!wall[i]) { g.fillStyle = zone[i] === 1 || zone[i] === 2 ? "#202736" : zone[i] ? "#181d27" : "#1a202b"; g.fillRect(x * s, y * s, s, s); }
      else if (cover[i]) { g.fillStyle = "#3a4458"; g.fillRect(x * s + 1, y * s + 1, s - 2, s - 2); }
    }
    g.strokeStyle = "rgba(255,255,255,.07)"; g.lineWidth = 1;
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      if (wall[y * W + x] && !cover[y * W + x]) continue;
      const edge = (nx, ny, x0, y0, x1, y1) => { if (wall[ny * W + nx] && !cover[ny * W + nx]) { g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke(); } };
      if (wall[y * W + x]) continue;
      edge(x, y - 1, x * s, y * s + .5, x * s + s, y * s + .5); edge(x, y + 1, x * s, y * s + s - .5, x * s + s, y * s + s - .5);
      edge(x - 1, y, x * s + .5, y * s, x * s + .5, y * s + s); edge(x + 1, y, x * s + s - .5, y * s, x * s + s - .5, y * s + s);
    }
    g.fillStyle = "rgba(255,255,255,.07)"; g.font = `700 ${s * 4}px Bahnschrift, "Arial Narrow", sans-serif`; g.textAlign = "center"; g.textBaseline = "middle";
    g.fillText("A", 9 * s, 7.5 * s); g.fillText("B", 39 * s, 7.5 * s);
    base = { s, c: cv };
    return cv;
  }
  // fog: the team whose view is shown (enemies only appear when one of that team sees them), or null to show all
  function draw(g, R, s, fog = null, label = s >= 13) {
    g.drawImage(backdrop(s), 0, 0);
    const sp = R.spike, seen = new Set();
    if (fog !== null) R.units.forEach(u => { if (u.alive && u.team === fog) u.sees.forEach(e => seen.add(e)); });
    for (const f of R.flashes) { const a = 1 - (R.t - f.t) / .6; if (a > 0) { g.fillStyle = `rgba(255,255,255,${a * .35})`; g.beginPath(); g.arc(f.x * s, f.y * s, s * 5 * (1.2 - a * .5), 0, 7); g.fill(); } }
    if (!sp.carrier) {
      const pulse = sp.planted ? .5 + .5 * Math.sin(R.t * (sp.timer < 10 ? 18 : 8)) : 1;
      g.fillStyle = sp.planted ? `rgba(255,170,60,${.5 + .5 * pulse})` : "#ffaa3c";
      g.save(); g.translate(sp.x * s, sp.y * s); g.rotate(Math.PI / 4); g.fillRect(-s * .28, -s * .28, s * .56, s * .56); g.restore();
      if (sp.planted) { g.strokeStyle = `rgba(255,170,60,${.25 * pulse})`; g.lineWidth = 2; g.beginPath(); g.arc(sp.x * s, sp.y * s, s * (1.2 + pulse), 0, 7); g.stroke(); }
    }
    const ring = (x, y, part, color) => { g.strokeStyle = color; g.lineWidth = Math.max(2, s * .14); g.beginPath(); g.arc(x * s, y * s, s * .75, -Math.PI / 2, -Math.PI / 2 + part * 2 * Math.PI); g.stroke(); };
    if (!sp.planted && sp.prog > 0) ring(sp.x, sp.y, sp.prog / PLANT, "#ffaa3c");
    if (sp.planted && sp.defuse > 0) ring(sp.x, sp.y, sp.defuse / DEFUSE, "#8fd3ff");
    for (const sh of R.shots) { g.strokeStyle = sh.team ? "rgba(255,120,130,.8)" : "rgba(120,255,210,.8)"; g.lineWidth = Math.max(1, s * .07); g.beginPath(); g.moveTo(sh.x0 * s, sh.y0 * s); g.lineTo(sh.x1 * s, sh.y1 * s); g.stroke(); }
    g.font = `600 ${Math.max(10, Math.round(s * .55))}px system-ui, sans-serif`; g.textAlign = "center"; g.textBaseline = "bottom";
    for (const u of R.units) {
      const x = u.x * s, y = u.y * s, r = s * R0;
      if (!u.alive) { g.strokeStyle = COLORS[u.team] + "66"; g.lineWidth = Math.max(1.5, s * .1); g.beginPath(); g.moveTo(x - r, y - r); g.lineTo(x + r, y + r); g.moveTo(x + r, y - r); g.lineTo(x - r, y + r); g.stroke(); continue; }
      if (fog !== null && u.team !== fog && !seen.has(u)) continue;
      g.fillStyle = COLORS[u.team]; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill();
      g.strokeStyle = "#0a0c11"; g.lineWidth = Math.max(1.5, s * .1); g.beginPath(); g.moveTo(x, y); g.lineTo(x + Math.cos(u.angle) * r * 1.6, y + Math.sin(u.angle) * r * 1.6); g.stroke();
      if (u.human) { g.strokeStyle = "#fff"; g.lineWidth = 2; g.beginPath(); g.arc(x, y, r + 3, 0, 7); g.stroke(); }
      if (u.blind > 0) { g.fillStyle = "rgba(255,255,255,.75)"; g.beginPath(); g.arc(x, y, r * .55, 0, 7); g.fill(); }
      if (sp.carrier === u) { g.fillStyle = "#ffaa3c"; g.fillRect(x + r * .4, y - r * 1.1, r * .7, r * .7); }
      if (u.hp < 100) { g.fillStyle = "rgba(0,0,0,.6)"; g.fillRect(x - r, y + r + 2, 2 * r, 3); g.fillStyle = COLORS[u.team]; g.fillRect(x - r, y + r + 2, 2 * r * u.hp / 100, 3); }
      if (label) { g.fillStyle = "rgba(238,241,246,.85)"; g.fillText(u.human ? "You" : u.name.length > 11 ? u.name.slice(0, 10) + "…" : u.name, x, y - r - 3); }
    }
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
  const solve = (f, target) => { let lo = 0, hi = 1; for (let i = 0; i < 40; i++) { const m = (lo + hi) / 2; if (f(m) < target) lo = m; else hi = m; } return (lo + hi) / 2; };
  const K = 1.6;  // round chance = sigmoid(K * aim gap), averaged over both sides: measured with calibrate()
  function skills(p, bestOf) {  // the aim gap that makes team A win the series with chance p
    const q = bestOf > 1 ? solve(x => firstTo(x, Math.ceil(bestOf / 2)), p) : p, r = solve(mapWin, q), gap = Math.log(r / (1 - r)) / K;
    return { q, r, a: gap / 2, b: -gap / 2 };
  }
  function calibrate(gaps = [-1.5, -.75, 0, .75, 1.5], n = 300, dt = DT) {  // round win chance for each aim gap, and how often attack wins
    const out = [];
    for (const gap of gaps) {
      let won = 0, attack = 0, time = 0;
      for (let i = 0; i < n; i++) {
        const atk = i % 2, R = newRound({ teams: [{ names: [..."abcde"], skill: gap / 2 }, { names: [..."fghij"], skill: -gap / 2 }], attack: atk });
        while (!R.over) step(R, dt);
        won += R.over.team === 0; attack += R.over.team === atk; time += R.t;
      }
      out.push({ gap, round: won / n, attack: attack / n, seconds: time / n });
    }
    return out;
  }
  // ---- a match: maps of first to `to` rounds (13 wins by two after 12-12; 7 is sudden death at 6-6), sides swap at half ----
  // o: { teams: [{ name, names, skill }, ...], bestOf, to, human }
  function newMatch(o) {
    const M = { o, maps: [], wins: [0, 0], score: [0, 0], n: 0, first: rnd() < .5 ? 0 : 1, round: null, over: null };
    startRound(M);
    return M;
  }
  function startRound(M) {
    const half = M.o.to - 1, n = M.n;
    const attack = n < half ? M.first : n < 2 * half ? 1 - M.first : (n % 2 ? M.first : 1 - M.first);
    M.round = newRound({ teams: M.o.teams, attack, human: M.o.human });
  }
  function endRound(M) {  // after M.round.over: count it, start the next round. Returns "map" or "match" when one ends.
    const w = M.round.over.team;
    M.score[w]++; M.n++;
    const [a, b] = M.score, by = M.o.to === 13 ? 2 : 1;
    let ended = null;
    if (Math.max(a, b) >= M.o.to && Math.abs(a - b) >= by) {
      M.maps.push({ score: [a, b], winner: w }); M.wins[w]++;
      M.score = [0, 0]; M.n = 0; M.first = rnd() < .5 ? 0 : 1; ended = "map";
      if (M.wins[w] >= Math.ceil(M.o.bestOf / 2)) { M.over = { team: w }; return "match"; }
    }
    startRound(M);
    return ended;
  }
  function playRound(M) { while (!M.round.over) step(M.round, DT); return endRound(M); }  // the rest of this round, without drawing

  return { W, H, MAP, DT, newMatch, endRound, playRound, newRound, search, outcome, fits, SITES, newRound, step, draw, skills, mapWin, firstTo, calibrate, T, setRandom: f => { dice = rnd = f; }, ROUND, SPIKE };
})();
// ---- the two pages. They use the site's own helpers (el, link, logo, TEAMS, D), which exist by the time a page is shown. ----
const ArenaPages = (() => {
  const A = Arena, SAY = { "won the fight": "They won the fight.", "defused the spike": "They defused the spike.",
    "the spike went off": "The spike went off.", "held until time ran out": "They held until time ran out." };
  const mmss = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
  function five(name, skip = 0) {  // the team's likely five as names on the map; unknown players get a number
    const known = ((TEAMS[name] || {}).five || []).slice(skip, 5);
    const tag = (TEAMS[name] || {}).tag || name.split(/\s+/)[0];
    while (known.length < 5 - skip) known.push(`${tag} ${known.length + skip + 1}`);
    return known;
  }

  // the board, the map, the rosters and the kill feed, kept up to date from a match M
  function view(names, opts = {}) {
    const side = k => {
      const n = el("div", "aname", el("b", "", names[k]), el("span", "awins"), el("span", "aside"));
      return el("div", "ateam" + (k ? " right" : ""), logo(names[k], 40), n);
    };
    const mid = el("div", "amid", el("div", "ascore num"), el("div", "asub"));
    const board = el("div", "aboard", side(0), mid, side(1));
    const cv = el("canvas"), banner = el("div", "abanner"), stage = el("div", "astage", cv, banner);
    const rosters = [0, 1].map(k => el("div", "panel aroster " + (k ? "b" : "a")));
    const feed = el("div", "panel afeed");
    const root = [el("article", "panel arena", board, stage), opts.controls || null,
      el("div", "acols", rosters[0], rosters[1], feed), opts.extra || null].filter(Boolean);
    let s = 0, dpr = 1, lastList = 0;
    const fit = () => {
      const w = stage.clientWidth;
      if (!w) return;
      const ns = Math.max(6, Math.min(Math.floor(w / A.W), Math.floor((innerHeight - 170) / A.H))),  // fits the window both ways
        nd = window.devicePixelRatio || 1;
      if (ns === s && nd === dpr) return;
      s = ns; dpr = nd;
      cv.width = A.W * s * dpr; cv.height = A.H * s * dpr; cv.style.width = A.W * s + "px"; cv.style.height = A.H * s + "px";
    };
    const say = (text, sub = "", keep = false) => {
      banner.replaceChildren(...[el("b", "", text), sub ? el("span", "", sub) : null].filter(Boolean)); banner.classList.toggle("on", !!text); banner.classList.toggle("keep", keep);
    };
    function update(M, fog = null) {
      fit(); cv.match = M;  // handy when testing
      const R = M.round;
      if (s) A.draw(cv.getContext("2d"), R, s * dpr, fog, s >= 13);
      const need = Math.ceil(M.o.bestOf / 2);
      board.querySelectorAll(".ateam").forEach((t, k) => {
        t.querySelector(".awins").replaceChildren(...(M.o.bestOf > 1 ? Array.from({ length: need }, (_, i) => el("i", i < M.wins[k] ? "on" : "")) : []));
        t.querySelector(".aside").textContent = R.attack === k ? "Attack" : "Defence";
      });
      mid.firstChild.textContent = `${M.score[0]} : ${M.score[1]}`;
      const sp = R.spike, clock = sp.planted ? `Spike ${Math.max(0, sp.timer).toFixed(0)}s` : mmss(Math.max(0, A.ROUND - R.t));
      mid.lastChild.textContent = `${M.o.bestOf > 1 ? `Map ${M.maps.length + 1} · ` : ""}${M.mapName ? M.mapName + " (real)" : A.MAP} · Round ${M.n + 1} · ${clock}`;
      mid.lastChild.classList.toggle("hot", sp.planted);
      const now = performance.now();
      if (now - lastList < 200) return;
      lastList = now;
      rosters.forEach((box, k) => box.replaceChildren(el("div", "ahead", names[k]), ...R.units.filter(u => u.team === k).map(u =>
        el("div", "arow" + (u.alive ? "" : " dead"), el("span", "dot"), el("span", "who", u.human ? "You" : u.name),
          el("span", "hp num", u.alive ? String(Math.ceil(u.hp)) : "dead"), el("span", "k num", (M.kills?.[u.team]?.[u.i] || 0) + u.kills + " K")))));
      const items = R.feed.slice(-6).reverse().map(f => el("div", "kf", el("span", "t" + f.by.team, f.by.human ? "You" : f.by.name),
        el("span", "x", f.head ? " ⌖ " : " › "), el("span", "t" + f.v.team, f.v.human ? "You" : f.v.name)));
      feed.replaceChildren(el("div", "ahead", "This round"), ...(items.length ? items : [el("div", "kf none", "No one down yet.")]));
    }
    return { root, cv, update, say, stage, get s() { return s; } };
  }
  // kills over the whole map, not just this round
  function countKills(M) {
    M.kills = M.kills || [[0, 0, 0, 0, 0], [0, 0, 0, 0, 0]];
    for (const u of M.round.units) M.kills[u.team][u.i] += u.kills;
  }
  const winText = (M, names, w) => `${names[w]} win the round`;

  // ---- watch: a real match round by round, or the bot's match played by bots ----
  let mode = "real";
  function simPage(o) {  // o: { a, b, p, bestOf, back, backText, replay (real rounds, or none), next (the next replay's address) }
    const real = o.replay && mode === "real";
    const pickMode = o.replay ? seg([["real", "Real rounds"], ["bots", "Bots decide"]], real ? "real" : "bots", x => { mode = x; render(); }) : null;
    const head = [link(o.back, "back", o.backText), el("h1", "", `${o.a} vs ${o.b}`)];
    if (real) return head.concat(el("p", "lead", `A replay of the real match. Every round ends the way it really did: who won, how (elimination, spike, defuse or time), the kills on each side and who got first blood. Where the players move is made up, and it's drawn on Quarry, our own map: the real ${o.replay.length > 1 ? "maps were" : "map was"} ${o.replay.map(m => m.map).join(", ")}.`),
      el("div", "controls", pickMode), ...realPage(o));
    return head.concat(botsLead(o), pickMode ? el("div", "controls", pickMode) : null, ...botsPage(o)).filter(Boolean);
  }
  function botsLead(o) {
    const k = A.skills(o.p, o.bestOf), sure = pct(Math.max(k.q, 1 - k.q));
    return el("p", "lead", `Bots play it out on Quarry, a made-up map, round by round. They're not the real players: each team's aim is set so it wins a map as often as the bot expects (${sure} for ${[o.a, o.b][k.q >= .5 ? 0 : 1]}${o.bestOf > 1 ? `, best of ${o.bestOf}` : ""}). Run it again and you'll get a different story.`);
  }
  function botsPage(o) {
    const names = [o.a, o.b], k = A.skills(o.p, o.bestOf);
    let M, v, speed = 3, paused = false, between = 0, acc = 0, last = 0;
    const btn = (text, f, cls = "btn ghost") => { const b = el("button", cls, text); b.type = "button"; b.onclick = f; return b; };
    const pause = btn("Pause", () => { paused = !paused; pause.textContent = paused ? "Play" : "Pause"; });
    const speeds = el("div", "seg");
    for (const x of [1, 3, 10]) { const b = el("button", "", x + "×"); b.type = "button"; b.setAttribute("aria-pressed", x === speed); b.onclick = () => { speed = x; speeds.querySelectorAll("button").forEach(y => y.setAttribute("aria-pressed", y === b)); }; speeds.append(b); }
    const after = r => {  // a round just ended
      const w = M.round.over.team, why = M.round.over.why;
      countKills(M);
      const ended = A.endRound(M);
      if (ended === "match") return v.say(`${names[w]} win ${M.wins[w]}-${M.wins[1 - w]}`, M.maps.map(m => `${m.score[0]}-${m.score[1]}`).join(", ") + ". Run it again for a different story.", true);
      if (ended === "map") { const m = M.maps[M.maps.length - 1]; v.say(`${names[w]} take map ${M.maps.length}`, `${m.score[0]}-${m.score[1]}`); between = 2.2; M.kills = null; return; }
      if (r) { v.say(winText(M, names, w), SAY[why] || ""); between = speed >= 10 ? .5 : 1.3; }
    };
    const skipRound = () => { if (M.over) return; while (!M.round.over) A.step(M.round, A.DT); after(true); };
    const skipMap = () => { if (M.over) return; const maps = M.maps.length; while (!M.over && M.maps.length === maps) { while (!M.round.over) A.step(M.round, A.DT); after(false); } if (!M.over) v.say(`${names[M.maps[M.maps.length - 1].winner]} take map ${M.maps.length}`, `${M.maps[M.maps.length - 1].score.join("-")}`); between = 2.2; };
    const again = () => { M = A.newMatch({ teams: [{ names: five(o.a), skill: k.a }, { names: five(o.b), skill: k.b }], bestOf: o.bestOf, to: 13 }); between = 0; v.say(""); };
    const controls = el("div", "actions abar", pause, speeds, btn("Skip round", skipRound), btn("Skip map", skipMap), el("span", "grow"), btn("Run it again", again));
    v = view(names, { controls });
    again();
    const frame = now => {
      if (!v.cv.isConnected) return;  // left the page
      const real = Math.min(.1, (now - (last || now)) / 1000); last = now;
      if (!paused && !M.over) {
        if (between > 0) { between -= real; if (between <= 0) v.say(""); }
        else {
          acc += real * speed;
          while (acc >= A.DT) { A.step(M.round, A.DT); acc -= A.DT; if (M.round.over) { after(true); acc = 0; break; } }
        }
      }
      v.update(M);
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    return v.root;
  }

  // the real match: each round is searched for in the background (a seed whose round ends like the real one), then shown
  const HOWTEXT = ["won the fight", "the spike went off", "defused the spike", "held until time ran out"];
  const LEVELS = [[3, 300], [2, 150], [1, 150], [0, Infinity]];  // match everything, then a little less, then less
  let autoplay = true;
  function realPage(o) {
    const data = o.replay, names = [o.a, o.b];
    const S = { o: { bestOf: o.bestOf }, wins: [0, 0], score: [0, 0], n: 0, maps: [], kills: null, round: null, mapName: "", over: null };
    let v, speed = 3, paused = false, between = 0, acc = 0, last = 0, mi = 0, ri = 0, next = null, hunt = null, waiting = false, leaving = 0;
    const btn = (text, f, cls = "btn ghost") => { const b = el("button", cls, text); b.type = "button"; b.onclick = f; return b; };
    const five5 = (m, k) => { const ps = (data[m].players[k] || []).map(p => p[0]).slice(0, 5); while (ps.length < 5) ps.push(`${(TEAMS[names[k]] || {}).tag || names[k]} ${ps.length + 1}`); return ps; };
    const setup = (m, r) => {
      const x = data[m].rounds[r], want = { winner: x[0], attack: x[1] ? 0 : 1, how: x[2], planted: x[3], kills: [Math.min(5, x[4]), Math.min(5, x[5])], first: x[6] ? 0 : 1 };
      return { want, o: { teams: [{ names: five5(m, 0), skill: want.winner === 0 ? .4 : 0 }, { names: five5(m, 1), skill: want.winner === 1 ? .4 : 0 }], attack: want.attack, late: want.how === 3, save: want.how === 1 } };
    };
    const after = (m, r) => r + 1 < data[m].rounds.length ? [m, r + 1] : m + 1 < data.length ? [m + 1, 0] : null;
    const hunt4 = at => { next = null; hunt = at ? { m: at[0], r: at[1], ...setup(...at), level: 0, tries: 0 } : null; };
    const work = n => {  // a few more tries at the round being searched for
      if (!hunt) return;
      const [level, cap] = LEVELS[hunt.level], seed = A.search(hunt.o, hunt.want, n, level);
      if (seed !== null) { next = { m: hunt.m, r: hunt.r, seed, o: hunt.o }; hunt = null; return; }
      if ((hunt.tries += n) >= cap) { hunt.level++; hunt.tries = 0; }
    };
    const show = x => {  // put a found round on screen and start looking for the one after it
      mi = x.m; ri = x.r; waiting = false;
      if (S.mapName !== data[mi].map) { S.mapName = data[mi].map; stats(); }
      S.round = A.newRound({ ...x.o, seed: x.seed });
      hunt4(after(mi, ri));
    };
    const tally = text => {  // the real result of round ri: count it, and say so
      const w = data[mi].rounds[ri][0];
      countKills(S); S.score[w]++; S.n++;
      if (ri < data[mi].rounds.length - 1) { if (text) { v.say(`${names[w]} win the round`, SAY[HOWTEXT[data[mi].rounds[ri][2]]] || ""); between = speed >= 10 ? .5 : 1.3; } return; }
      const mw = S.score[0] > S.score[1] ? 0 : 1, sc = `${S.score[0]}-${S.score[1]}`;
      S.maps.push({ score: S.score.slice(), winner: mw }); S.wins[mw]++;
      S.score = [0, 0]; S.n = 0; S.kills = null;
      if (mi === data.length - 1) {
        S.over = { team: mw };
        v.say(`${names[mw]} win ${S.wins[mw]}-${S.wins[1 - mw]}`, data.map(m => `${m.map} ${m.score[0]}-${m.score[1]}`).join(", ") + (o.next && autoplay ? ". Next real match in a moment." : ". That's how it really went."), true);
        if (o.next && autoplay) leaving = 6;
        return;
      }
      v.say(`${names[mw]} take ${data[mi].map}`, sc); between = 2.4;
    };
    const skipRound = () => { if (S.over || waiting) return; while (!S.round.over) A.step(S.round, A.DT); tally(true); waiting = true; };
    const skipMap = () => {
      if (S.over) return;
      const m = mi;
      if (!waiting) { tally(false); waiting = true; }  // this round
      while (!S.over && mi === m && ri < data[m].rounds.length - 1) { ri++; tally(false); }  // the rest of the map, straight from the data
      if (!S.over) { between = 2.4; hunt4(after(m, data[m].rounds.length - 1)); }
    };
    const pause = btn("Pause", () => { paused = !paused; pause.textContent = paused ? "Play" : "Pause"; });
    const speeds = el("div", "seg");
    for (const x of [1, 3, 10]) { const b = el("button", "", x + "×"); b.type = "button"; b.setAttribute("aria-pressed", x === speed); b.onclick = () => { speed = x; speeds.querySelectorAll("button").forEach(y => y.setAttribute("aria-pressed", y === b)); }; speeds.append(b); }
    const auto = el("button", "star", "Autoplay next match"); auto.type = "button"; auto.setAttribute("aria-pressed", autoplay);
    auto.onclick = () => { autoplay = !autoplay; auto.setAttribute("aria-pressed", autoplay); if (!autoplay) leaving = 0; };
    const controls = el("div", "actions abar", pause, speeds, btn("Skip round", skipRound), btn("Skip map", skipMap), el("span", "grow"), o.next ? auto : null);
    const board = el("div", "panel areal");
    function stats() {  // the real scoreboard of this map, from GRID
      const d = data[mi];
      board.replaceChildren(el("div", "ahead", `Real scoreboard · ${d.map} ${d.score[0]}-${d.score[1]}`), el("div", "acols2", ...[0, 1].map(k =>
        el("div", k ? "b" : "", el("div", "arow head", el("span"), el("span", "rteam t" + k, names[k]), el("span", "k", "K"), el("span", "k", "D")), ...(d.players[k] || []).map(([n, kills, deaths]) => el("div", "arow", el("span", "dot"), el("span", "who", n), el("span", "k num", `${kills ?? "-"}`), el("span", "k num", `${deaths ?? "-"}`)))))));
    }
    v = view(names, { controls, extra: board });
    hunt4([0, 0]);
    for (let i = 0; i < 8 && !next; i++) work(15);  // the first round now, if it's quick to find
    if (next) show(next);
    else { S.round = A.newRound(setup(0, 0).o); waiting = true; }
    const frame = now => {
      if (!v.cv.isConnected) return;
      const real = Math.min(.1, (now - (last || now)) / 1000); last = now;
      if (!next) work(2);  // keep searching, a little each frame
      if (leaving > 0 && (leaving -= real) <= 0 && autoplay) { location.hash = o.next; return; }
      if (!paused && !S.over) {
        if (between > 0) { between -= real; if (between <= 0) v.say(""); }
        else if (waiting) { if (next) { v.say(""); show(next); } else v.say("Getting the next round ready…"); }
        else {
          acc += real * speed;
          while (acc >= A.DT) { A.step(S.round, A.DT); acc -= A.DT; if (S.round.over) { tally(true); waiting = true; acc = 0; break; } }
        }
      }
      v.update(S);
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    return v.root;
  }

  // ---- play: you are one of the five ----
  const play = { a: null, b: null, level: "normal" };
  function playPage() {
    const R = D.ranking || [], names = R.length ? R.map(t => t.team) : Object.keys(TEAMS).slice(0, 20);
    if (!play.a || !names.includes(play.a)) play.a = names.find(n => typeof following === "function" && following(n)) || names[0];
    if (!play.b || !names.includes(play.b) || play.b === play.a) play.b = names.find(n => n !== play.a);
    const head = [el("h1", "", "Play"), el("p", "lead", "You and four bots against five bots on Quarry, a made-up map. First to 7 rounds; sides swap after 6. Attackers plant the spike on A or B; defenders stop them or defuse it.")];
    const choose = (value, f) => { const s = el("select"); s.setAttribute("aria-label", "Team"); names.forEach(n => s.append(new Option(n, n))); s.value = value; s.onchange = () => f(s.value); return s; };
    const lv = el("div", "seg");
    for (const [x, label] of [["easy", "Easy"], ["normal", "Normal"], ["hard", "Hard"]]) { const b = el("button", "", label); b.type = "button"; b.setAttribute("aria-pressed", play.level === x); b.onclick = () => { play.level = x; lv.querySelectorAll("button").forEach(y => y.setAttribute("aria-pressed", y === b)); }; lv.append(b); }
    const start = el("button", "btn", "Start"); start.type = "button";
    const touch = matchMedia("(pointer: coarse)").matches;
    const help = touch ? "Drag the pad to move. Hold Fire to shoot the nearest enemy you can see. Hold Use to plant or defuse. Standing still makes you far more accurate."
      : "WASD or the arrow keys to move, mouse to aim, click to shoot (hold for more). Hold E to plant or defuse. Standing still makes you far more accurate.";
    const setup = el("div", "panel asetup", el("label", "", el("span", "", "Your team"), choose(play.a, x => { play.a = x; })), el("label", "", el("span", "", "Against"), choose(play.b, x => { play.b = x; })),
      el("label", "", el("span", "", "Bots"), lv), start, el("p", "note", help));
    const box = el("div");
    start.onclick = () => { if (play.a === play.b) return; box.replaceChildren(...game(names, touch)); setup.hidden = true; requestAnimationFrame(() => box.querySelector(".arena").scrollIntoView({ block: "start" })); };
    return head.concat(setup, box);
  }
  function game(names, touch) {
    const R = D.ranking || [], ia = names.indexOf(play.a), ib = names.indexOf(play.b);
    const p = R[ia] && R[ia].vs ? R[ia].vs[ib] : .5, k = A.skills(p == null ? .5 : p, 3), harder = { easy: -.6, normal: 0, hard: .6 }[play.level];
    const teams = [{ names: ["You", ...five(play.a, 1)], skill: k.a }, { names: five(play.b), skill: k.b + harder }];
    const keys = new Set(), aim = { x: 0, y: 0, set: false }, pad = { x: 0, y: 0 };
    let fire = false, use = false, M = A.newMatch({ teams, bestOf: 1, to: 7, human: true }), between = 0, acc = 0, last = 0, told = 0;
    const btn = (text, f, cls = "btn ghost") => { const b = el("button", cls, text); b.type = "button"; b.onclick = f; return b; };
    const again = btn("Play again", () => { M = A.newMatch({ teams, bestOf: 1, to: 7, human: true }); between = 0; v.say(""); again.hidden = true; }, "btn");
    again.hidden = true;
    const pauseB = btn("Pause", () => { paused = !paused; pauseB.textContent = paused ? "Resume" : "Pause"; });
    let paused = false;
    const controls = el("div", "actions abar", pauseB, el("span", "grow"), again, btn("Change teams", () => render()));
    const v = view([play.a, play.b], { controls });
    const me = () => M.round.units.find(u => u.human);
    // mouse and keyboard
    const toMap = e => { const r = v.cv.getBoundingClientRect(); aim.x = (e.clientX - r.left) / v.s; aim.y = (e.clientY - r.top) / v.s; aim.set = true; };
    v.cv.addEventListener("mousemove", toMap);
    v.cv.addEventListener("mousedown", e => { if (e.button === 0) { toMap(e); fire = true; e.preventDefault(); } });
    addEventListener("mouseup", () => { fire = false; });
    v.cv.addEventListener("contextmenu", e => e.preventDefault());
    const GAME = ["w", "a", "s", "d", "arrowup", "arrowdown", "arrowleft", "arrowright", "e", " "];
    const down = e => { if (!v.cv.isConnected) return removeEventListener("keydown", down); if (e.target.closest && e.target.closest("input, select, textarea")) return; const key = e.key.toLowerCase(); if (GAME.includes(key)) { keys.add(key); e.preventDefault(); } if (key === "escape") pauseB.click(); };
    const up = e => { if (!v.cv.isConnected) return removeEventListener("keyup", up); keys.delete(e.key.toLowerCase()); };
    addEventListener("keydown", down); addEventListener("keyup", up);
    addEventListener("blur", () => { keys.clear(); fire = false; use = false; });
    // touch: a pad to move, Fire and Use buttons
    let touchBar = null;
    if (touch) {
      const stick = el("div", "astick", el("i")), fireB = el("button", "btn afire", "Fire"), useB = el("button", "btn ghost ause", "Use");
      const hold = (b, f) => { b.type = "button"; b.addEventListener("pointerdown", e => { f(true); b.setPointerCapture(e.pointerId); e.preventDefault(); }); b.addEventListener("pointerup", () => f(false)); b.addEventListener("pointercancel", () => f(false)); };
      hold(fireB, x => { fire = x; }); hold(useB, x => { use = x; });
      const move = e => { const r = stick.getBoundingClientRect(), dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2), n = Math.hypot(dx, dy), m = r.width / 2;
        pad.x = n > 8 ? dx / Math.max(n, m) : 0; pad.y = n > 8 ? dy / Math.max(n, m) : 0; stick.firstChild.style.transform = `translate(${pad.x * m * .6}px, ${pad.y * m * .6}px)`; };
      stick.addEventListener("pointerdown", e => { stick.setPointerCapture(e.pointerId); move(e); e.preventDefault(); });
      stick.addEventListener("pointermove", e => { if (stick.hasPointerCapture(e.pointerId)) move(e); });
      const stop = () => { pad.x = pad.y = 0; stick.firstChild.style.transform = ""; };
      stick.addEventListener("pointerup", stop); stick.addEventListener("pointercancel", stop);
      touchBar = el("div", "atouch", stick, el("span", "grow"), useB, fireB);
    }
    const input = () => {
      const u = me();
      let mx = (keys.has("d") || keys.has("arrowright") ? 1 : 0) - (keys.has("a") || keys.has("arrowleft") ? 1 : 0) + pad.x;
      let my = (keys.has("s") || keys.has("arrowdown") ? 1 : 0) - (keys.has("w") || keys.has("arrowup") ? 1 : 0) + pad.y;
      let angle = u.angle;
      if (touch) {  // aim at the nearest enemy in sight, else where you're going
        const e = u.sees.reduce((b, x) => !b || Math.hypot(x.x - u.x, x.y - u.y) < Math.hypot(b.x - u.x, b.y - u.y) ? x : b, null);
        angle = e ? Math.atan2(e.y - u.y, e.x - u.x) : Math.hypot(mx, my) > .1 ? Math.atan2(my, mx) : u.angle;
      } else if (aim.set) angle = Math.atan2(aim.y - u.y, aim.x - u.x);
      return { mx, my, aim: angle, fire, use: use || keys.has("e") || keys.has(" ") };
    };
    const after = () => {
      const w = M.round.over.team, why = M.round.over.why;
      countKills(M);
      const ended = A.endRound(M);
      if (ended === "match") { const [a, b] = M.maps[0].score; again.hidden = false; return v.say(w === 0 ? `You win ${a}-${b}!` : `You lose ${a}-${b}`, w === 0 ? "Nice. Try Hard next." : "Stand still when you shoot, and let your team go first."); }
      v.say(w === 0 ? "Your team wins the round" : `${play.b} win the round`, SAY[why] || ""); between = 2; told = 0;
    };
    const frame = now => {
      if (!v.cv.isConnected) return;
      const real = Math.min(.1, (now - (last || now)) / 1000); last = now;
      if (!paused && !M.over) {
        if (between > 0) { between -= real; if (between <= 0) v.say(""); }
        else {
          const R0 = M.round;
          if (!told) {  // say what the team is doing at the start of each round
            told = 1;
            const u = me();
            v.say(R0.attack === 0 ? `Attack: your team hits ${A.SITES[R0.site].name}` : "Defend: stop the plant", R0.attack === 0 ? "A bot carries the spike. Pick it up if it drops." : "If they plant, defuse it.");
            setTimeout(() => { if (M.round === R0 && !R0.over) v.say(""); }, 1800);
          }
          acc += real;
          while (acc >= A.DT) {
            A.step(M.round, A.DT, input()); acc -= A.DT;
            if (M.round.over) { after(); acc = 0; break; }
          }
          const u = me();
          if (u && !u.alive && told === 1) { told = 2; v.say("You're down", "Watching your team"); setTimeout(() => { if (told === 2) v.say(""); }, 1500); }
        }
      }
      v.update(M, 0);
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    const out = v.root.slice();
    if (touchBar) out.splice(1, 0, touchBar);
    return out;
  }
  return { simPage, playPage, mode: x => { mode = x; } };
})();
if (typeof module !== "undefined") module.exports = Arena;
