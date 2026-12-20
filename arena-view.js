// arena-view.js: how the simulator looks (the map, the players, the panels) and its two pages, Watch and Play.
// The rounds themselves are played out in arena.js. Uses the site's own helpers (el, link, logo, TEAMS, D), which exist by the time a page is shown.
"use strict";
const ArenaPages = (() => {
  const A = Arena, COLORS = ["#3fe0c5", "#ff5d55"], SEE = .9, PAD = 1.8;  // SEE: half of what a player sees, as an angle; PAD: units of room round the map
  const HOWTEXT = ["won the fight", "the spike went off", "defused the spike", "held until time ran out"];
  const SAY = ["They won the fight.", "The spike went off.", "They defused the spike.", "They held until time ran out."];
  const mmss = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
  const gunName = g => g ? g[0].toUpperCase() + g.slice(1) : "";
  const agentName = a => (A.AGENTS[a] || [])[0] || "";
  const keep = (key, value) => { try { if (value === undefined) return localStorage.getItem(key); localStorage.setItem(key, value); } catch { /* private window */ } return null; };
  const button = (text, f, cls = "btn ghost", title = "") => { const b = el("button", cls, text); b.type = "button"; if (title) b.title = title; b.onclick = e => { b.blur(); f(e); }; return b; };
  const toggle = (text, on, f, title = "") => { const b = button(text, () => { on = !on; b.setAttribute("aria-pressed", on); f(on); }, "star", title); b.setAttribute("aria-pressed", on); return b; };
  const choice = (options, value, f) => {  // a row of buttons, one pressed
    const box = el("div", "seg");
    for (const [x, label] of options) { const b = button(label, () => { box.set(x); f(x); }, ""); b.value2 = x; box.append(b); }
    box.set = x => box.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", b.value2 === x));
    box.set(value);
    return box;
  };

  // ---- pictures: Riot's minimaps and agent portraits ----
  const pictures = {};
  function picture(src) {  // an image once it has loaded, or null
    if (typeof Image === "undefined") return null;
    if (!pictures[src]) { const im = pictures[src] = new Image(); im.onload = () => { im.ok = true; }; im.src = src; }
    return pictures[src].ok ? pictures[src] : null;
  }
  function face(agent, team, z = 28) {  // a portrait for the panels
    const f = el("span", "aface t" + team);
    f.style.setProperty("--z", z + "px");
    if (agent) { const i = el("img"); i.src = `agents/${agent}.webp`; i.alt = agentName(agent); i.title = agentName(agent); i.onerror = () => i.replaceWith((agentName(agent) || "?").slice(0, 2)); f.append(i); }
    return f;
  }

  // ---- the map and everything on it. S: a moment of a round (Arena.at or Arena.live); s: pixels to a unit ----
  let base = null;
  function backdrop(G, s) {
    const im = picture(`maps/${G.name}.webp`);
    if (base && base.s === s && base.G === G && base.im === im) return base.c;
    const c = document.createElement("canvas"); c.width = Math.round(G.W * s); c.height = Math.round(G.H * s);
    const g = c.getContext("2d"), p = s / 2;
    g.imageSmoothingQuality = "high";
    if (im) g.drawImage(im, 0, 0, c.width, c.height);
    else for (let i = 0; i < G.wall.length; i++) {  // no picture: the floor plan itself
      if (G.wall[i] && !G.box[i]) continue;
      g.fillStyle = G.box[i] ? "#8a8a8a" : G.zone[i] ? "#8f8f66" : "#737373"; g.fillRect((i % G.cw) * p, Math.floor(i / G.cw) * p, p + .5, p + .5);
    }
    base = { s, G, im, c };
    return c;
  }
  function text(g, t, x, y, color, edge = "rgba(8,10,14,.9)") { g.lineJoin = "round"; g.strokeStyle = edge; g.lineWidth = Math.max(2, parseFloat(g.font.match(/([\d.]+)px/)[1]) * .28); g.strokeText(t, x, y); g.fillStyle = color; g.fillText(t, x, y); }
  function cone(g, G, u, s) {  // what a player can see, cut off by walls
    const far = 15, n = 26;
    g.beginPath(); g.moveTo(u.x * s, u.y * s);
    for (let i = 0; i <= n; i++) { const a = u.angle - SEE + 2 * SEE * i / n, dx = Math.cos(a), dy = Math.sin(a), d = A.sight(G, u.x, u.y, dx, dy, far); g.lineTo((u.x + dx * d) * s, (u.y + dy * d) * s); }
    g.closePath();
    const fill = g.createRadialGradient(u.x * s, u.y * s, 0, u.x * s, u.y * s, far * s);
    fill.addColorStop(0, COLORS[u.team] + "4d"); fill.addColorStop(1, COLORS[u.team] + "00");
    g.fillStyle = fill; g.fill();
  }
  // o: { hide: players not to show (a Set), callouts: write every place's name, chosen: the player clicked on, dpr }
  function draw(g, S, s, o = {}) {
    const G = S.G, dpr = o.dpr || 1, r = Math.max(10.5 * dpr, Math.min(15 * dpr, s * .85)), hide = o.hide || new Set(), circle = (x, y, rad) => { g.beginPath(); g.arc(x * s, y * s, rad, 0, 7); };
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, g.canvas.width, g.canvas.height);
    g.setTransform(1, 0, 0, 1, Math.round(PAD * s), Math.round(PAD * s));
    g.drawImage(backdrop(G, s), 0, 0);
    g.textAlign = "center"; g.textBaseline = "middle";
    g.font = `800 ${Math.max(20 * dpr, s * 2.6)}px "Sofia Sans Extra Condensed", Bahnschrift, sans-serif`;
    for (const z of G.sites.slice(1)) { g.fillStyle = "rgba(255,246,190,.55)"; g.fillText(z.name, z.at[0] * s, z.at[1] * s); }
    if (o.callouts) { g.font = `600 ${10.5 * dpr}px "Sofia Sans", system-ui, sans-serif`; for (const [t, x, y] of G.names) text(g, t, x * s, y * s, "rgba(255,255,255,.85)", "rgba(8,10,14,.6)"); }

    // abilities
    for (const f of S.fx) {
      const c = COLORS[f.team], k = (S.t - f.t0) / (f.t1 - f.t0);
      if (S.t < f.t0) { const q = (S.t - f.from) / Math.max(.01, f.t0 - f.from); g.fillStyle = c; circle(f.x0 + (f.x - f.x0) * q, f.y0 + (f.y - f.y0) * q, 3 * dpr); g.fill(); continue; }  // on its way
      if (f.kind === "smoke") { const a = Math.min(1, (S.t - f.t0) * 3, (f.t1 - S.t) * 2); g.globalAlpha = a; g.fillStyle = "rgba(196,202,214,.82)"; circle(f.x, f.y, f.r * s); g.fill(); g.strokeStyle = c; g.lineWidth = 2 * dpr; g.stroke(); g.globalAlpha = 1; }
      else if (f.kind === "fire") { g.fillStyle = `rgba(255,${110 + 40 * Math.sin(S.t * 9)},40,.5)`; circle(f.x, f.y, f.r * s); g.fill(); g.strokeStyle = "rgba(255,170,70,.9)"; g.lineWidth = 1.5 * dpr; g.stroke(); }
      else if (f.kind === "flash") { g.fillStyle = `rgba(255,255,255,${.85 * (1 - k)})`; circle(f.x, f.y, s * (1 + 3 * k)); g.fill(); }
      else { g.strokeStyle = c; g.globalAlpha = 1 - k; g.lineWidth = 2.5 * dpr; circle(f.x, f.y, f.r * s * ((k * 2) % 1)); g.stroke(); g.globalAlpha = 1; }
    }
    for (const u of S.units) if (u.alive && !hide.has(u) && (!o.chosen || o.chosen === u.team * 5 + u.who)) cone(g, G, u, s);

    // where players died, the spike, shots
    const X = r * .5;
    for (const u of S.units) {
      if (u.alive) continue;
      g.lineCap = "round"; g.lineWidth = 5 * dpr; g.strokeStyle = "rgba(8,10,14,.75)";
      const x = u.x * s, y = u.y * s, line = () => { g.beginPath(); g.moveTo(x - X, y - X); g.lineTo(x + X, y + X); g.moveTo(x + X, y - X); g.lineTo(x - X, y + X); g.stroke(); };
      line(); g.lineWidth = 2.5 * dpr; g.strokeStyle = COLORS[u.team]; line(); g.lineCap = "butt";
    }
    const sp = S.spike;
    if (!sp.carrier && !sp.gone) {
      const x = sp.x * s, y = sp.y * s, pulse = .5 + .5 * Math.sin(S.t * (sp.timer < 10 ? 18 : 8));
      if (sp.planted) { g.strokeStyle = `rgba(255,200,61,${.8 - .6 * pulse})`; g.lineWidth = 3 * dpr; g.beginPath(); g.arc(x, y, r * (1.1 + pulse), 0, 7); g.stroke(); }
      g.save(); g.translate(x, y); g.rotate(Math.PI / 4); g.fillStyle = "#1b1208"; g.fillRect(-r * .55, -r * .55, r * 1.1, r * 1.1); g.fillStyle = "#ffc83d"; g.fillRect(-r * .4, -r * .4, r * .8, r * .8); g.restore();
      if (sp.planted) { g.font = `800 ${12 * dpr}px "Sofia Sans Extra Condensed", Bahnschrift, sans-serif`; text(g, String(Math.ceil(sp.timer)), x, y - r * 1.5, "#ffc83d"); }
    }
    for (const sh of S.shots) {
      g.strokeStyle = "rgba(255,255,255,.9)"; g.lineWidth = 2.6 * dpr; g.beginPath(); g.moveTo(sh.x0 * s, sh.y0 * s); g.lineTo(sh.x1 * s, sh.y1 * s); g.stroke();
      g.strokeStyle = COLORS[sh.team]; g.lineWidth = 1.4 * dpr; g.stroke();
    }

    // players
    for (const u of S.units) {
      if (!u.alive || hide.has(u)) continue;
      const x = u.x * s, y = u.y * s, c = COLORS[u.team], me = u.human || o.chosen === u.team * 5 + u.who;
      g.fillStyle = c; g.beginPath();  // which way they face
      g.moveTo(x + Math.cos(u.angle) * r * 1.65, y + Math.sin(u.angle) * r * 1.65); g.lineTo(x + Math.cos(u.angle + .55) * r * 1.1, y + Math.sin(u.angle + .55) * r * 1.1); g.lineTo(x + Math.cos(u.angle - .55) * r * 1.1, y + Math.sin(u.angle - .55) * r * 1.1); g.fill();
      g.fillStyle = "#0d1016"; g.beginPath(); g.arc(x, y, r + 1.5 * dpr, 0, 7); g.fill();
      const im = u.agent && picture(`agents/${u.agent}.webp`);
      g.fillStyle = u.team ? "#4a1f28" : "#14463a"; g.beginPath(); g.arc(x, y, r - 1.5 * dpr, 0, 7); g.fill();
      if (im) { g.save(); g.clip(); g.imageSmoothingQuality = "high"; g.drawImage(im, x - r, y - r, 2 * r, 2 * r); g.restore(); }
      else { g.font = `800 ${r * .85}px "Sofia Sans Extra Condensed", Bahnschrift, sans-serif`; g.fillStyle = "#fff"; g.fillText((agentName(u.agent) || u.name).slice(0, 2), x, y + .5); }
      g.lineWidth = 3 * dpr; g.strokeStyle = "rgba(255,255,255,.18)"; g.beginPath(); g.arc(x, y, r, 0, 7); g.stroke();  // the ring is their health
      g.strokeStyle = u.hp < 35 ? "#ffc14d" : c; g.beginPath(); g.arc(x, y, r, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * Math.min(1, u.hp / 100)); g.stroke();
      if (me) { g.strokeStyle = "#fff"; g.lineWidth = 2 * dpr; g.beginPath(); g.arc(x, y, r + 3.5 * dpr, 0, 7); g.stroke(); }
      if (u.blind > 0) { g.fillStyle = "rgba(255,255,255,.7)"; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); }
      if (sp.carrier && sp.carrier === u) { g.save(); g.translate(x + r * .85, y - r * .85); g.rotate(Math.PI / 4); g.fillStyle = "#1b1208"; g.fillRect(-r * .38, -r * .38, r * .76, r * .76); g.fillStyle = "#ffc83d"; g.fillRect(-r * .27, -r * .27, r * .54, r * .54); g.restore(); }
    }
    const taken = [], W = G.W * s + PAD * s, hits = q => taken.some(t => q[0] < t[2] && q[2] > t[0] && q[1] < t[3] && q[3] > t[1]);  // names on top of everything, kept apart where there's room
    const up = S.units.filter(u => u.alive && !hide.has(u));
    for (const u of up) { const e = r * .8; taken.push([u.x * s - e, u.y * s - e, u.x * s + e, u.y * s + e]); }
    for (const u of up) {
      const name = u.human ? "You" : u.name.length > 12 ? u.name.slice(0, 11) + "…" : u.name, gun = gunName(u.gun), x = u.x * s, y = u.y * s, big = `700 ${11 * dpr}px "Sofia Sans", system-ui, sans-serif`, small = `500 ${9.5 * dpr}px "Sofia Sans", system-ui, sans-serif`;
      g.font = big;
      const w = Math.max(g.measureText(name).width, gun ? 40 * dpr : 0) / 2 + 2, h = (gun ? 23 : 12) * dpr, gap = r + 4 * dpr;
      const at = [[x, y + gap], [x, y - gap - h], [x + gap + w, y - h / 2], [x - gap - w, y - h / 2]].map(([cx, top]) => [Math.max(w - PAD * s, Math.min(W - w, cx)), top]);
      const free = at.find(([cx, top]) => !hits([cx - w, top, cx + w, top + h])), [cx, top] = free || at[0], full = free || o.chosen === u.team * 5 + u.who;
      taken.push([cx - w, top, cx + w, top + (full ? h : 12 * dpr)]);
      text(g, name, cx, top + 6 * dpr, "#fff");
      if (gun && full) { g.font = small; text(g, gun, cx, top + 17 * dpr, "rgba(255,255,255,.8)"); }
    }
    if (sp.part > 0 && !sp.gone) {  // planting or defusing
      g.lineWidth = 4 * dpr; g.strokeStyle = sp.planted ? "#8fd3ff" : "#ffc83d"; g.beginPath(); g.arc(sp.x * s, sp.y * s, r * 1.9, -Math.PI / 2, -Math.PI / 2 + sp.part * 2 * Math.PI); g.stroke();
    }
  }

  // ---- sound: made on the spot, off until asked for ----
  const Sound = (() => {
    let ctx = null, on = keep("simSound") === "1";
    const tone = (f, len, vol, type = "sine", to = f, wait = 0) => { const o = ctx.createOscillator(), v = ctx.createGain(), t = ctx.currentTime + wait; o.type = type; o.frequency.setValueAtTime(f, t); o.frequency.exponentialRampToValueAtTime(to, t + len); v.gain.setValueAtTime(vol, t); v.gain.exponentialRampToValueAtTime(.0001, t + len); o.connect(v).connect(ctx.destination); o.start(t); o.stop(t + len); };
    const noise = (len, vol, freq) => { const b = ctx.createBuffer(1, ctx.sampleRate * len, ctx.sampleRate), d = b.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / d.length) ** 2; const n = ctx.createBufferSource(), f = ctx.createBiquadFilter(), v = ctx.createGain(); n.buffer = b; f.type = "lowpass"; f.frequency.value = freq; v.gain.value = vol; n.connect(f).connect(v).connect(ctx.destination); n.start(); };
    const what = { shot: () => noise(.09, .12, 2600), kill: () => { tone(880, .12, .1, "triangle"); tone(1320, .18, .08, "triangle", 1320, .07); }, plant: () => { tone(520, .15, .12, "square", 520); tone(780, .25, .1, "square", 780, .16); }, beep: () => tone(1250, .07, .07, "square"),
      smoke: () => noise(.5, .06, 500), boom: () => { noise(1.4, .5, 420); tone(90, 1.2, .3, "sine", 30); }, round: () => { tone(392, .2, .09, "triangle"); tone(587, .4, .09, "triangle", 587, .16); } };
    return { get on() { return on; }, set(x) { on = x; keep("simSound", x ? "1" : "0"); if (on) { ctx = ctx || new (window.AudioContext || window.webkitAudioContext)(); ctx.resume(); } },
      play(k) { if (!on) return; try { ctx = ctx || new (window.AudioContext || window.webkitAudioContext)(); if (ctx.state === "running") what[k](); else ctx.resume(); } catch { /* no sound here */ } } };
  })();
  function hear(tp, from, to) {  // the sounds between two moments of a taped round
    const R = tp.R, hit = t => t > from && t <= to;
    if (R.shots.some(x => hit(x.t))) Sound.play("shot");
    if (R.feed.some(x => hit(x.t))) Sound.play("kill");
    if (R.fx.some(x => x.kind === "smoke" && hit(x.t0))) Sound.play("smoke");
    if (tp.plantT != null && hit(tp.plantT)) Sound.play("plant");
    if (tp.plantT != null && from > tp.plantT && to < tp.end) { const left = A.SPIKE - (to - tp.plantT), every = left < 10 ? .25 : left < 20 ? .5 : 1; if (Math.floor(to / every) !== Math.floor(from / every)) Sound.play("beep"); }
    if (hit(tp.end)) Sound.play(tp.over.how === 1 ? "boom" : "round");
  }

  // ---- the screen: score on top, the whole map in the middle, a team on each side ----
  // o: { bar: buttons under the map, rounds and settings: panels at the sides, play: you are playing, chance: false for no win chance }
  function screen(names, o = {}) {
    const side = k => tint(el("div", "ateam" + (k ? " right" : ""), logo(names[k], 66), el("div", "aname", el("b", "", names[k]), el("span", "aside")), el("span", "awins")), names[k]);
    const mid = el("div", "amid", el("div", "ascore num"), el("div", "asub"));
    const bar = el("i"), left = el("b", "num"), right = el("b", "num"), now = el("span");
    const chance = el("div", "achance", left, el("div", "abarline", bar), right, now);
    chance.title = "The bot's chance for each team to win the match, as things stand";
    const cv = el("canvas"), banner = el("div", "abanner"), stage = el("div", "astage", cv, banner);
    const rosters = [0, 1].map(k => el("div", "aroster " + (k ? "b" : "a"))), feed = el("div", "panel afeed"), card = el("div", "panel acard");
    if (o.chance !== false) mid.append(chance);
    const sub = mid.children[1], sim = el("article", "sim", el("div", "aboard", side(0), mid, side(1)),
      el("div", "amain", el("div", "aleft", rosters[0], feed, o.rounds || null), stage, el("div", "aright", rosters[1], card, o.settings || null)), o.bar || null);
    let s = 0, dpr = 1, shown = null, lastList = 0, chosen = null, S = null;
    const fit = G => {
      const narrow = matchMedia("(max-width: 900px)").matches, w = stage.clientWidth, h = narrow ? innerHeight * .75 : stage.clientHeight;
      if (!w || !h) return;
      const ns = Math.min(w / (G.W + 2 * PAD), h / (G.H + 2 * PAD)), nd = window.devicePixelRatio || 1;
      if (Math.abs(ns - s) < .01 && nd === dpr && G === shown) return;
      s = ns; dpr = nd; shown = G;
      const [cw, ch] = [(G.W + 2 * PAD) * s, (G.H + 2 * PAD) * s];
      cv.width = Math.round(cw * dpr); cv.height = Math.round(ch * dpr); cv.style.width = cw + "px"; cv.style.height = ch + "px";
    };
    const choose = id => { chosen = chosen === id ? null : id; lastList = 0; };
    if (!o.play) cv.addEventListener("click", e => {
      if (!S) return;
      const b = cv.getBoundingClientRect(), x = (e.clientX - b.left) / s - PAD, y = (e.clientY - b.top) / s - PAD;
      const u = S.units.filter(u => u.alive).reduce((m, u) => !m || Math.hypot(u.x - x, u.y - y) < Math.hypot(m.x - x, m.y - y) ? u : m, null);
      if (u && Math.hypot(u.x - x, u.y - y) * s < 22) choose(u.team * 5 + u.who); else chosen = null;
      lastList = 0;
    });
    const say = (text, sub = "") => { banner.replaceChildren(...(text ? [el("b", "", text), sub ? el("span", "", sub) : null].filter(Boolean) : [])); banner.classList.toggle("on", !!text); };
    // i: { score, wins, bestOf, title (under the score), hide, callouts, chance: [match, round] or null, stats: (team, who) -> [kills, deaths] before this round, note }
    function update(S_, i) {
      S = S_;
      fit(S.G);
      if (s) draw(cv.getContext("2d"), S, s * dpr, { hide: i.hide, callouts: i.callouts, chosen, dpr });
      const t = performance.now();
      if (t - lastList < 150) return;
      lastList = t;
      sim.querySelectorAll(".ateam").forEach((box, k) => {
        box.querySelector(".awins").replaceChildren(...(i.bestOf > 1 ? Array.from({ length: Math.ceil(i.bestOf / 2) }, (_, j) => el("i", j < i.wins[k] ? "on" : "")) : []));
        box.querySelector(".aside").textContent = S.attack === k ? "Attack" : "Defence";
      });
      mid.firstChild.textContent = `${i.score[0]} : ${i.score[1]}`;
      const sp = S.spike;
      sub.textContent = `${i.title} · ${sp.planted ? `Spike ${Math.ceil(sp.timer)}s` : S.track ? mmss(S.t) : mmss(Math.max(0, A.ROUND - S.t))}`;
      sub.classList.toggle("hot", sp.planted);
      if (i.chance) { const [m, r] = i.chance, p = x => Math.round(x * 100); bar.style.width = m * 100 + "%"; left.textContent = p(m) + "%"; right.textContent = 100 - p(m) + "%"; now.textContent = `This round ${p(r)}% – ${100 - p(r)}%`; }
      rosters.forEach((box, k) => box.replaceChildren(...S.units.filter(u => u.team === k).sort((a, b) => a.who - b.who).map(u => {
        const st = i.stats ? i.stats(k, u.who) : [0, 0], hp = el("i"); hp.style.width = (u.alive ? Math.min(100, u.hp) : 0) + "%";
        const row = el("button", "arow" + (u.alive ? "" : " dead") + (chosen === k * 5 + u.who ? " on" : ""), face(u.agent, k), el("span", "who", el("b", "", u.human ? "You" : u.name), el("small", "", u.alive ? gunName(u.gun) || agentName(u.agent) || " " : "dead"), el("span", "hpbar", hp)),
          el("span", "k num", `${st[0] + u.kills}/${st[1] + (u.alive ? 0 : 1)}`));
        row.type = "button"; row.title = "Kills / deaths this map"; row.onclick = () => choose(k * 5 + u.who);
        return row;
      })));
      const hit = u => el("span", "kfu", face(u.agent, u.team, 20), el("span", "t" + u.team, u.human ? "You" : u.name));
      const items = S.feed.slice(-7).reverse().map(f => el("div", "kf", f.by ? hit(f.by) : null, el("span", "x", f.by ? (gunName(f.by.gun) || "›") + (f.head ? " ⌖" : "") : "down:"), hit(f.v)));
      feed.replaceChildren(el("div", "ahead", "Kill feed"), ...(items.length ? items : [el("div", "kf none", "No kills yet this round")]));
      const u = chosen === null ? null : S.units.find(u => u.team * 5 + u.who === chosen);
      if (!u) card.replaceChildren(el("div", "ahead", o.play ? "Tip" : "Player"), el("div", "kf none", o.play ? "Standing still makes you far more accurate." : "Click a player to follow them"));
      else {
        const st = i.stats ? i.stats(u.team, u.who) : [0, 0], line = (a, b) => el("div", "cline", el("span", "", a), el("b", "", b));
        card.replaceChildren(el("div", "chead", face(u.agent, u.team, 44), el("div", "", el("b", "t" + u.team, u.name), el("small", "", [agentName(u.agent), (A.AGENTS[u.agent] || [])[1]].filter(Boolean).join(" · ")))),
          line("Health", u.alive ? String(Math.ceil(Math.min(100, u.hp))) : "dead"), line("Gun", gunName(u.gun) || "unknown"), line("This round", `${u.kills} ${u.kills === 1 ? "kill" : "kills"}`), line("This map", `${st[0] + u.kills} kills, ${st[1] + (u.alive ? 0 : 1)} deaths`));
      }
    }
    return { root: sim, cv, stage, update, say, refresh: () => { lastList = 0; }, get s() { return s; }, get chosen() { return chosen; } };
  }

  // ---- who plays what ----
  function five(name, skip = 0) {  // the team's likely five as names on the map; unknown players get a number
    const known = ((TEAMS[name] || {}).five || []).slice(skip, 5), tag = (TEAMS[name] || {}).tag || name.split(/\s+/)[0];
    while (known.length < 5 - skip) known.push(`${tag} ${known.length + skip + 1}`);
    return known;
  }
  function usual(name, map) {  // the agents a team usually plays on a map, else the most common ones there
    const all = (TEAMS[name] || {}).comps || {}, text = all[map] || (D.comps || {})[map] || Object.values(all)[0] || "omen,jett,sova,cypher,raze";
    return text.split(",");
  }
  const pool = () => { const p = (D.map_pool || []).filter(n => A.NAMES.includes(n)), from = p.length ? p.slice() : A.NAMES.slice(); for (let i = from.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [from[i], from[j]] = [from[j], from[i]]; } return from; };  // the maps pros play now, shuffled

  // ---- where rounds come from. Both kinds give: maps: [{ map, rounds: [{ winner, how, does }] }], whole(m): is all of map m known yet,
  // want(m, r): get this round ready, get(m, r): its tape, or null if it isn't ready, work(ms): keep getting things ready ----
  function botsSource(o) {
    const k = A.skills(o.p, o.bestOf);
    const M = A.newMatch({ teams: [{ names: five(o.a), skill: k.a }, { names: five(o.b), skill: k.b }], bestOf: o.bestOf, to: 13, plays: (o.replay || []).map(m => m.map).concat(pool()), agents: map => [usual(o.a, map), usual(o.b, map)] });
    const maps = [];
    const one = () => {  // play the next round of the match, without showing it
      const m = M.maps.length, play = M.play, R = M.round;
      if (!maps[m]) maps[m] = { map: M.mapName, rounds: [] };
      while (!R.over) A.step(R, A.DT);
      maps[m].rounds.push({ winner: R.over.team, how: R.over.how, play, does: [0, 1].map(t => R.units.filter(u => u.team === t).map(u => [u.kills, u.alive ? 0 : 1])) });
      A.endRound(M);
    };
    one();
    let made = null;
    return { maps, label: () => "simulated", whole: m => M.over || M.maps.length > m, done: () => !!M.over, want() {},
      get(m, r) {
        while (!M.over && !(maps[m] && maps[m].rounds[r]) && !(M.maps.length > m)) one();
        const x = maps[m] && maps[m].rounds[r];
        if (!x) return null;
        if (!made || made.x !== x) made = { x, tape: A.tape(A.newRound(x.play)) };
        return made.tape;
      },
      work(ms) { const stop = performance.now() + ms; while (!M.over && performance.now() < stop) one(); } };
  }
  const LEVELS = [[3, 300], [2, 150], [1, 150], [0, Infinity]];  // match everything, then a little less, then less
  function realSource(o) {  // the real match: each round is searched for (a seed whose round ends like the real one), or was recorded live
    const data = o.replay, names = [o.a, o.b];
    const five5 = (m, k) => { const ps = (data[m].players[k] || []).map(p => p[0]).slice(0, 5); while (ps.length < 5) ps.push(`${(TEAMS[names[k]] || {}).tag || names[k]} ${ps.length + 1}`); return ps; };
    const maps = data.map(d => ({ map: d.map, rounds: d.rounds.map(x => ({ winner: x[0], how: x[2], does: x[7] || null })) }));
    const setup = (m, r) => {
      const d = data[m], x = d.rounds[r], full = [0, 1].map(k => ((d.agents || [])[k] || []).length === 5), agents = [0, 1].map(k => full[k] ? d.agents[k] : usual(names[k], d.map));
      const buy = A.buys(d.rounds.slice(0, r).map(y => y[0]), r), guns = [0, 1].map(k => A.guns(buy[k], agents[k])), five = [five5(m, 0), five5(m, 1)];
      const want = { winner: x[0], attack: x[1] ? 0 : 1, how: x[2], planted: x[3], kills: [Math.min(5, x[4]), Math.min(5, x[5])], first: x[6] ? 0 : 1 };
      const who = x[7] && x[7].every(t => t.length === 5) ? { does: x[7], plant: x[8], defuse: x[9], names: five, agents, guns } : null;
      return { want, who, o: { teams: [0, 1].map(k => ({ names: five[k], agents: agents[k], guns: guns[k], skill: want.winner === k ? .4 : 0 })), map: d.map, attack: want.attack, late: want.how === 3, save: want.how === 1 } };
    };
    const after = (m, r) => r + 1 < data[m].rounds.length ? [m, r + 1] : m + 1 < data.length ? [m + 1, 0] : null;
    const ready = new Map();  // tapes by "map,round": this one and the next
    let hunt = null;
    const tracked = (m, r) => (data[m].tracks || {})[r];
    function want(m, r) {
      const id = m + "," + r;
      if (ready.has(id) || (hunt && hunt.id === id)) return;
      const t = tracked(m, r), x = setup(m, r);
      if (t) ready.set(id, A.tape(A.recorded({ map: x.o.map, teams: x.o.teams, attack: x.o.attack, winner: x.want.winner, how: x.want.how, planted: x.want.planted, planter: data[m].rounds[r][8] ?? -1, plant: t.plant, samples: t.s })));
      else hunt = { id, m, r, ...x, level: 0, tries: 0, best: null, extra: 0 };
    }
    const settle = () => {  // the round found: tape it, with everybody's real name on
      const R = A.newRound({ ...hunt.o, seed: hunt.best.seed }), tp = A.tape(R);
      if (hunt.who) A.cast(R, hunt.who, true);
      if (ready.size > 3) ready.delete(ready.keys().next().value);
      ready.set(hunt.id, tp); hunt = null;
    };
    function work(ms, hurry = false) {
      const start = performance.now();
      while (hunt && performance.now() - start < ms) {
        const [level, cap] = LEVELS[hunt.level], t0 = performance.now(), x = A.find(hunt.o, hunt.want, 1, level, hunt.who);
        if (x && (!hunt.best || x.cost < hunt.best.cost)) hunt.best = x;
        if (hunt.best) { hunt.extra += performance.now() - t0; if (!hunt.best.cost || hunt.extra > 1500 || hurry) settle(); }  // found one: keep looking a little for one where the right players get the kills
        else if (++hunt.tries >= cap) { hunt.level++; hunt.tries = 0; }
      }
      if (hunt && hunt.best && hurry) settle();
    }
    return { maps, label: (m, r) => tracked(m, r) ? "recorded live" : "simulated", whole: () => true, done: () => true, want, work, get: (m, r) => { want(m, r); return ready.get(m + "," + r) || null; }, next: after };
  }

  // ---- watch ----
  let mode = "real", autoplay = true, speed = 1, callouts = keep("simCallouts") === "1";
  function simPage(o) {  // o: { a, b, p, bestOf, back, backText, replay (real rounds, or none), next (the next replay's address) }
    const real = !!o.replay && mode === "real";
    const parts = [o.replay ? choice([["real", "Real match"], ["bots", "Bots decide"]], real ? "real" : "bots", x => { mode = x; render(); }) : null].filter(Boolean);
    let note;
    if (real) {
      const rec = o.replay.reduce((n, m) => n + Object.keys(m.tracks || {}).length, 0), all = o.replay.reduce((n, m) => n + m.rounds.length, 0), agents = o.replay.every(m => m.agents);
      note = rec ? `This is the real match. In ${rec} of the ${all} rounds we recorded where every player really was, every 4 to 10 seconds (those say "recorded live"). Between two recordings the path is a guess, and so is where they look; abilities weren't recorded, and a longer hole is skipped. In the other rounds the movement and abilities are simulated, but who won, how, and each side's kills match the real round as closely as we can.`
        : `This is the real match, simulated: nobody recorded where the players were, so how they move, their abilities and most guns are made up. Who won each round, how, and each side's kills match the real round as closely as we can${agents ? ", and the agents are the real picks" : ""}.`;
    } else {
      const k = A.skills(o.p, o.bestOf), sure = pct(Math.max(k.q, 1 - k.q));
      note = `Bots play this out; it isn't a recording. Each team's aim is set so it wins a map as often as the bot expects (${sure} for ${[o.a, o.b][k.q >= .5 ? 0 : 1]}${o.bestOf > 1 ? `, best of ${o.bestOf}` : ""}). Agents are what each team usually picks on the map, and guns are a guess.`;
    }
    const board = real ? scoreboard(o) : null;
    return [watch(o, real ? realSource(o) : botsSource(o), real, parts), el("p", "lead simnote", note), board].filter(Boolean);
  }
  let liveBoard = null;
  function scoreboard(o) {  // the real scoreboard of the map being shown, from GRID
    const box = el("div", "panel areal"), names = [o.a, o.b];
    liveBoard = m => {
      const d = o.replay[m];
      box.replaceChildren(el("div", "ahead", `Real final scoreboard · ${d.map} ${d.score[0]}-${d.score[1]}`), el("div", "acols2", ...[0, 1].map(k => el("div", k ? "b" : "", el("div", "srow head", el("span"), el("span", "t" + k, names[k]), el("span", "k", "K"), el("span", "k", "D")),
        ...(d.players[k] || []).map(([n, kills, deaths], i) => el("div", "srow", face(((d.agents || [])[k] || [])[i], k, 24), el("span", "who", n), el("span", "k num", `${kills ?? "-"}`), el("span", "k num", `${deaths ?? "-"}`)))))));
    };
    return el("details", "simscore", el("summary", "", "Real final scoreboard (spoiler)"), box);
  }
  function watch(o, src, real, parts) {
    const names = [o.a, o.b], chances = A.skills(o.p, o.bestOf);
    let m = 0, r = 0, t = 0, far = [0, 0], farT = 0, tp = null, paused = false, hold = 0, over = false, last = 0, leaving = 0, gone = 0;
    const before = (a, b) => a[0] < b[0] || (a[0] === b[0] && a[1] < b[1]);
    const score = (mi, n) => { const s = [0, 0]; src.maps[mi].rounds.slice(0, n).forEach(x => s[x.winner]++); return s; };
    const wins = mi => { const w = [0, 0]; for (let j = 0; j < mi; j++) { const s = score(j); w[s[0] > s[1] ? 0 : 1]++; } return w; };
    function go(mi, ri) {  // show another round
      if (mi < 0) return;
      if (!src.maps[mi]) src.get(mi, 0);
      if (src.whole(mi)) ri = Math.min(ri, src.maps[mi].rounds.length - 1);
      m = mi; r = Math.max(0, ri); t = 0; farT = 0; tp = null; over = false; leaving = 0; hold = 0; gone = 0;
      if (before(far, [m, r])) far = [m, r];
      v.say(""); src.want(m, r); list(); v.refresh();
      if (real && liveBoard) liveBoard(m);
    }
    const isLast = () => src.whole(m) && r === src.maps[m].rounds.length - 1, lastMap = () => src.done() && m === src.maps.length - 1;
    function next() { if (!isLast()) go(m, r + 1); else if (!lastMap()) go(m + 1, 0); else finish(); }
    function back() { if (t > 3) { t = 0; hold = 0; over = false; v.say(""); } else if (r > 0) go(m, r - 1); else if (m > 0) go(m - 1, 999); else t = 0; }
    function nextMap() { while (!src.whole(m)) src.work(50); if (lastMap()) go(m, 999); else go(m + 1, 0); }
    function ended() {  // this round is over
      const x = src.maps[m].rounds[r], w = x.winner, s = score(m, r + 1);
      while (!src.whole(m) && Math.max(...s) >= 13) src.work(50);  // was it the last of the map?
      if (isLast()) {
        const mw = s[0] > s[1] ? 0 : 1, won = wins(m); won[mw]++;
        far = before(far, [m + 1, 0]) && !lastMap() ? [m + 1, 0] : far;
        v.say(lastMap() ? `${names[mw]} win the match ${won[mw]}-${won[1 - mw]}` : `${names[mw]} take ${src.maps[m].map}`, `${s[0]}-${s[1]}`);
      } else v.say(`${names[w]} win the round`, SAY[x.how]);
      hold = isLast() ? 4 : 2.2;
    }
    function finish() {
      if (over) return;
      over = true; hold = 0; paused = true; playText();
      if (o.next && autoplay) { leaving = 5; paused = false; playText(); }
    }
    const playB = button("Pause", () => { if (over || (tp && t >= tp.end && hold <= 0)) { over = false; leaving = 0; t = 0; } paused = !paused; playText(); }, "btn ghost", "Space");
    const playText = () => { playB.textContent = paused ? "Play" : "Pause"; };
    const seek = el("input", "aseek"); seek.type = "range"; seek.min = 0; seek.step = .1; seek.setAttribute("aria-label", "Time in this round");
    const marks = el("div", "amarks"), clock = el("span", "num aclock");
    const jump = x => { if (!tp) return; t = Math.max(0, Math.min(tp.end - .05, x)); farT = Math.max(farT, t); hold = 0; over = false; leaving = 0; v.say(""); };
    seek.oninput = () => jump(+seek.value); seek.onchange = () => seek.blur();
    const speeds = choice([[1, "1×"], [2, "2×"], [4, "4×"], [8, "8×"]], speed, x => { speed = x; });
    const call = toggle("Callouts", callouts, x => { callouts = x; keep("simCallouts", x ? "1" : "0"); }, "Names of places (C)"), sound = toggle("Sound", Sound.on, x => Sound.set(x), "M");
    const auto = real && o.next ? toggle("Autoplay", autoplay, x => { autoplay = x; if (!x) leaving = 0; }, "Go on to the next real match") : null;
    const full = button("Full screen", () => { if (document.fullscreenElement) document.exitFullscreen(); else if (v.root.requestFullscreen) v.root.requestFullscreen(); }, "btn ghost", "F");
    const again = real ? null : button("Run it again", () => render());
    const bar = el("div", "abar aline", link(o.back, "back", o.backText), playB, button("‹ Round", back, "btn ghost", "Left arrow"), button("Round ›", next, "btn ghost", "Right arrow"), button("Skip map", nextMap), el("div", "aseekbox", seek, marks), clock, speeds);
    const settings = el("div", "panel aset", parts.length ? el("div", "aline", ...parts) : null, el("div", "aline", call, sound, full, auto, again));
    const row = el("div", "panel arounds");
    const v = screen(names, { bar, rounds: row, settings });
    function list() {  // the maps and rounds so far; what comes later stays blank
      const tabs = src.maps.map((x, j) => {
        const open = j <= far[0], done = j < far[0], s = done ? score(j) : null;
        if (!open) return null;
        const b = button(`${x.map}${s ? ` ${s[0]}-${s[1]}` : ""}`, () => go(j, 0), "amap" + (j === m ? " on" : ""));
        return b;
      }).filter(Boolean);
      const x = src.maps[m], seen = m < far[0] ? x.rounds.length : far[0] === m ? far[1] : 0, n = m < far[0] ? x.rounds.length : Math.max(24, far[1] + 1, r + 1);
      const boxes = Array.from({ length: n }, (_, j) => {
        const known = j < seen, w = known ? x.rounds[j].winner : null;
        const b = button(String(j + 1), () => go(m, j), "around" + (known ? " w" + w : "") + (j === r ? " on" : ""), known ? `${names[w]} ${HOWTEXT[x.rounds[j].how]}` : `Round ${j + 1}`);
        return b;
      });
      row.replaceChildren(el("div", "atabs", ...tabs), el("div", "aboxes", ...boxes));
    }
    const stats = (k, who) => { const s = [0, 0]; if (src.maps[m]) for (const x of src.maps[m].rounds.slice(0, r)) { const d = x.does && x.does[k] && x.does[k][who]; if (d) { s[0] += d[0]; s[1] += d[1]; } } return s; };
    const key = e => {
      if (!v.cv.isConnected) return removeEventListener("keydown", key);
      if ((e.target.closest && e.target.closest("input:not(.aseek), select, textarea")) || e.ctrlKey || e.metaKey || e.altKey) return;
      const f = { " ": () => playB.click(), arrowright: next, arrowleft: back, l: () => jump(t + 5), j: () => jump(t - 5), f: () => full.click(), m: () => sound.click(), c: () => call.click() }[e.key.toLowerCase()];
      if (f) { e.preventDefault(); f(); }
    };
    addEventListener("keydown", key);
    let S = null;
    const frame = time => {
      if (!v.cv.isConnected) { if (gone++ > 5) return; return requestAnimationFrame(frame); }  // left the page
      gone = 0;
      const dt = Math.min(.1, (time - (last || time)) / 1000); last = time;
      if (!tp) {
        tp = src.get(m, r);
        if (tp) { v.say(""); if (src.next) { const x = src.next(m, r); if (x) src.want(...x); } list(); }
        else { v.say("Getting the round ready…"); src.work(24, true); }
      } else src.work(paused || hold > 0 ? 20 : 8);
      if (leaving > 0 && (leaving -= dt) <= 0 && autoplay) { location.hash = o.next; return; }
      if (tp) {
        if (!paused && !over) {
          if (hold > 0) { hold -= dt; if (hold <= 0) next(); }
          else { const was = t; t += dt * speed; if (speed <= 2) hear(tp, was, t); if (t >= tp.end) { t = tp.end; ended(); } farT = Math.max(farT, t); }
        }
      }
      if (tp) {
        S = A.at(tp, t);
        const x = src.maps[m], sc = score(m, r), w = wins(m), now = A.roundChance(S, chances.r);
        const match = A.seriesFrom({ wins: w, score: sc, bestOf: o.bestOf, r: chances.r, q: chances.q, now });
        if (S.over && t >= tp.end) sc[S.over.team]++;
        v.update(S, { score: sc, wins: w, bestOf: o.bestOf, callouts, stats, chance: [match, now],
          title: `${o.bestOf > 1 ? `Map ${m + 1} · ` : ""}${x.map}${S.G.name !== x.map ? ` (drawn on ${S.G.name})` : ""} · Round ${r + 1} · ${src.label(m, r)}` });
        seek.max = tp.end; if (document.activeElement !== seek) seek.value = t;
        clock.textContent = `${mmss(t)} / ${mmss(tp.end)}`;
        const ms = tp.feed.filter(f => f.t <= farT).length + (tp.plantT != null && tp.plantT <= farT ? 100 : 0);
        const hole = real && tp.track && ((o.replay[m].tracks[r] || {}).holes || []).find(h => t >= h[0] && t < h[0] + 3);
        if (hole && !tp.said) { tp.said = true; v.say(`${hole[1]} seconds weren't recorded`, "Skipping ahead"); } else if (!hole && tp.said) { tp.said = false; if (hold <= 0) v.say(""); }
        if (marks.n !== ms || marks.tp !== tp) {
          marks.n = ms; marks.tp = tp;
          const put = (at, cls) => { const i = el("i", cls); i.style.left = at / tp.end * 100 + "%"; return i; };
          marks.replaceChildren(...tp.feed.filter(f => f.t <= farT).map(f => put(f.t, "t" + (1 - f.v.team))), ...(ms >= 100 ? [put(tp.plantT, "sp")] : []));
        }
      }
      requestAnimationFrame(frame);
    };
    go(0, 0);
    requestAnimationFrame(frame);
    v.root.sim = { get t() { return t; }, get at() { return [m, r]; }, get S() { return S; }, jump, go };  // handy when testing
    return v.root;
  }

  // ---- play: you are one of the five ----
  const play = { a: null, b: null, level: "normal", map: "" };
  function playPage() {
    const R = D.ranking || [], names = R.length ? R.map(t => t.team) : Object.keys(TEAMS).slice(0, 20);
    if (!play.a || !names.includes(play.a)) play.a = names.find(n => typeof following === "function" && following(n)) || names[0];
    if (!play.b || !names.includes(play.b) || play.b === play.a) play.b = names.find(n => n !== play.a);
    const head = [el("h1", "", "Play"), el("p", "lead", "You and four bots against five bots on a real map. First to 7 rounds; sides swap after 6. Attackers start at the bottom and plant the spike on a site; defenders stop them or defuse it.")];
    const lv = choice([["easy", "Easy"], ["normal", "Normal"], ["hard", "Hard"]], play.level, x => { play.level = x; });
    const touch = matchMedia("(pointer: coarse)").matches;
    const help = touch ? "Drag the pad to move. Hold Fire to shoot the nearest enemy you can see. Hold Use to plant or defuse. Standing still makes you far more accurate."
      : "WASD or the arrow keys to move, mouse to aim, click to shoot (hold for more). Hold E to plant or defuse. Standing still makes you far more accurate.";
    const maps = el("select"); maps.setAttribute("aria-label", "Map"); maps.append(new Option("Any map", "")); A.NAMES.forEach(n => maps.append(new Option(n, n))); maps.value = play.map; maps.onchange = () => { play.map = maps.value; };
    // both teams on the same split card as a match; picking a team the other side has swaps them
    const face = el("div", "face");
    const side = (who, right) => {
      const s = el("select"), name = play[who], other = right ? "a" : "b";
      s.setAttribute("aria-label", right ? "Enemy team" : "Your team"); names.forEach(n => s.append(new Option(n, n))); s.value = name;
      s.onchange = () => { if (play[other] === s.value) play[other] = name; play[who] = s.value; draw(); };
      return tint(el("div", "side" + (right ? " right" : ""), logo(name, 96), el("div", "", s, el("div", "sub", right ? "Five bots" : "You and four bots"))), name);
    };
    const draw = () => face.replaceChildren(side("a", false), el("span", "vs", "vs"), side("b", true));
    draw();
    const box = el("div"), start = button("Start", () => {
      document.body.classList.add("wide");  // the match needs the whole window; choosing teams doesn't
      box.replaceChildren(...game(names, touch)); setup.hidden = true; head.forEach(h => { h.hidden = true; }); scrollTo(0, 0);
    }, "btn");
    const setup = el("div", "", el("article", "hero fo", face, el("div", "asetup", el("label", "", el("span", "", "Map"), maps), el("label", "", el("span", "", "Bots"), lv), el("span", "grow"), start)), el("p", "note", help));
    return head.concat(setup, box);
  }
  function game(names, touch) {
    const R = D.ranking || [], ia = names.indexOf(play.a), ib = names.indexOf(play.b);
    const p = R[ia] && R[ia].vs ? R[ia].vs[ib] : .5, k = A.skills(p == null ? .5 : p, 3), harder = { easy: -.6, normal: 0, hard: .6 }[play.level];
    const teams = [{ names: ["You", ...five(play.a, 1)], skill: k.a }, { names: five(play.b), skill: k.b + harder }];
    const held = new Set(), aim = { x: 0, y: 0, set: false }, pad = { x: 0, y: 0 };
    const fresh = () => A.newMatch({ teams, bestOf: 1, to: 7, human: true, plays: play.map ? [play.map] : pool(), agents: map => [usual(play.a, map), usual(play.b, map)] });
    let fire = false, use = false, M = fresh(), between = 0, acc = 0, last = 0, told = 0, open = false, paused = false, kd = null;
    const zero = () => { kd = [0, 1].map(() => Array.from({ length: 5 }, () => [0, 0])); };
    zero();
    const again = button("Play again", () => { M = fresh(); zero(); between = 0; v.say(""); again.hidden = true; }, "btn");
    again.hidden = true;
    const pauseB = button("Pause", () => { paused = !paused; pauseB.textContent = paused ? "Resume" : "Pause"; });
    const bar = el("div", "abar", el("div", "aline", pauseB, again, el("span", "grow"), toggle("Show enemies", false, x => { open = x; }, "See both teams all the time"), toggle("Callouts", callouts, x => { callouts = x; keep("simCallouts", x ? "1" : "0"); }), toggle("Sound", Sound.on, x => Sound.set(x)), button("Change teams", () => render())));
    const v = screen([play.a, play.b], { bar, play: true, chance: false });
    const me = () => M.round.units.find(u => u.human);
    // mouse and keyboard
    const toMap = e => { const b = v.cv.getBoundingClientRect(); aim.x = (e.clientX - b.left) / v.s - PAD; aim.y = (e.clientY - b.top) / v.s - PAD; aim.set = true; };
    v.cv.addEventListener("mousemove", toMap);
    v.cv.addEventListener("mousedown", e => { if (e.button === 0) { toMap(e); fire = true; e.preventDefault(); } });
    addEventListener("mouseup", () => { fire = false; });
    v.cv.addEventListener("contextmenu", e => e.preventDefault());
    const GAME = ["w", "a", "s", "d", "arrowup", "arrowdown", "arrowleft", "arrowright", "e", " "];
    const down = e => { if (!v.cv.isConnected) return removeEventListener("keydown", down); if (e.target.closest && e.target.closest("input, select, textarea")) return; const key = e.key.toLowerCase(); if (GAME.includes(key)) { held.add(key); e.preventDefault(); } if (key === "escape") pauseB.click(); };
    const up = e => { if (!v.cv.isConnected) return removeEventListener("keyup", up); held.delete(e.key.toLowerCase()); };
    addEventListener("keydown", down); addEventListener("keyup", up);
    addEventListener("blur", () => { held.clear(); fire = false; use = false; });
    // touch: a pad to move, Fire and Use buttons
    let touchBar = null;
    if (touch) {
      const stick = el("div", "astick", el("i")), fireB = el("button", "btn afire", "Fire"), useB = el("button", "btn ghost ause", "Use");
      const press = (b, f) => { b.type = "button"; b.addEventListener("pointerdown", e => { f(true); b.setPointerCapture(e.pointerId); e.preventDefault(); }); b.addEventListener("pointerup", () => f(false)); b.addEventListener("pointercancel", () => f(false)); };
      press(fireB, x => { fire = x; }); press(useB, x => { use = x; });
      const move = e => { const b = stick.getBoundingClientRect(), dx = e.clientX - (b.left + b.width / 2), dy = e.clientY - (b.top + b.height / 2), n = Math.hypot(dx, dy), h = b.width / 2;
        pad.x = n > 8 ? dx / Math.max(n, h) : 0; pad.y = n > 8 ? dy / Math.max(n, h) : 0; stick.firstChild.style.transform = `translate(${pad.x * h * .6}px, ${pad.y * h * .6}px)`; };
      stick.addEventListener("pointerdown", e => { stick.setPointerCapture(e.pointerId); move(e); e.preventDefault(); });
      stick.addEventListener("pointermove", e => { if (stick.hasPointerCapture(e.pointerId)) move(e); });
      const stop = () => { pad.x = pad.y = 0; stick.firstChild.style.transform = ""; };
      stick.addEventListener("pointerup", stop); stick.addEventListener("pointercancel", stop);
      touchBar = el("div", "atouch", stick, el("span", "grow"), useB, fireB);
      v.root.querySelector(".amain").after(touchBar);
    }
    const input = () => {
      const u = me();
      const mx = (held.has("d") || held.has("arrowright") ? 1 : 0) - (held.has("a") || held.has("arrowleft") ? 1 : 0) + pad.x;
      const my = (held.has("s") || held.has("arrowdown") ? 1 : 0) - (held.has("w") || held.has("arrowup") ? 1 : 0) + pad.y;
      let angle = u.angle;
      if (touch) {  // aim at the nearest enemy in sight, else where you're going
        const e = u.sees.reduce((b, x) => !b || Math.hypot(x.x - u.x, x.y - u.y) < Math.hypot(b.x - u.x, b.y - u.y) ? x : b, null);
        angle = e ? Math.atan2(e.y - u.y, e.x - u.x) : Math.hypot(mx, my) > .1 ? Math.atan2(my, mx) : u.angle;
      } else if (aim.set) angle = Math.atan2(aim.y - u.y, aim.x - u.x);
      return { mx, my, aim: angle, fire, use: use || held.has("e") || held.has(" ") };
    };
    const after = () => {
      const w = M.round.over.team, how = M.round.over.how;
      for (const u of M.round.units) { kd[u.team][u.i][0] += u.kills; if (!u.alive) kd[u.team][u.i][1]++; }
      Sound.play(how === 1 ? "boom" : "round");
      if (A.endRound(M) === "match") { const [a, b] = M.maps[0].score; again.hidden = false; return v.say(w === 0 ? `You win ${a}-${b}!` : `You lose ${a}-${b}`, w === 0 ? "Nice. Try Hard next." : "Stand still when you shoot, and let your team go first."); }
      v.say(w === 0 ? "Your team wins the round" : `${play.b} win the round`, SAY[how]); between = 2; told = 0;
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
            v.say(R0.attack === 0 ? `Attack: your team hits ${R0.G.sites[R0.site].name}` : "Defend: stop the plant", R0.attack === 0 ? "A bot carries the spike. Pick it up if it drops." : "If they plant, defuse it.");
            setTimeout(() => { if (M.round === R0 && !R0.over) v.say(""); }, 1800);
          }
          const dead = R0.feed.length, shots = R0.shots.length;
          acc += real * 1.35;  // a little quicker than real life
          while (acc >= A.DT) {
            A.step(M.round, A.DT, input()); acc -= A.DT;
            if (M.round.over) { after(); acc = 0; break; }
          }
          if (R0.feed.length > dead) Sound.play("kill"); else if (R0.shots.length > shots) Sound.play("shot");
          const u = me();
          if (u && !u.alive && told === 1) { told = 2; v.say("You're down", "Watching your team"); setTimeout(() => { if (told === 2) v.say(""); }, 1500); }
        }
      }
      const R1 = M.round, seen = new Set();
      R1.units.forEach(u => { if (u.alive && u.team === 0) u.sees.forEach(e => seen.add(e)); });
      v.update(A.live(R1), { score: M.over ? M.maps[0].score : M.score, wins: M.wins, bestOf: 1, title: `${M.mapName} · Round ${M.n + 1}`, callouts, stats: (t, i) => kd[t][i], hide: open ? null : new Set(R1.units.filter(u => u.team === 1 && !seen.has(u))) });
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    return [v.root];
  }
  return { simPage, playPage, mode: x => { mode = x; } };
})();
