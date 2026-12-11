"""The real maps and agents for the simulator: downloads each minimap once and turns it into a floor plan the bots can walk on.

Writes web/maps.js (floor plans, callouts and the list of agents, saved in git), web/maps/<Map>.webp (Riot's minimap) and
web/agents/<agent>.webp (the portraits); the pictures are not in git, like the logos. Every map is turned so attackers start at
the bottom. All of it is Riot's, served by valorant-api.com. Run again after a new map or agent comes out.

uv run python maps.py
"""
import itertools
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

RAW, FACES, WEB = Path("data/maps"), Path("data/agents"), Path("web")
FACE = 112  # pixels: agent portraits are saved this size
CELL = 8  # minimap pixels per floor-plan cell: about 1.1 m
BOX = 1500  # a lighter outlined patch smaller than this many pixels is a box to hide behind, not a floor
SPAWN = {("Summit", "attack"): (.486, .955), ("Sunset", "attack"): (.54, .95), ("Sunset", "defend"): (.5, .1), ("Pearl", "attack"): (.53, .9),
         ("Pearl", "defend"): (.56, .09), ("Breeze", "defend"): (.6, .16), ("Bind", "attack"): (.59, .9)}  # where the API has the spawn in the wrong place, as a share of the image


def download():
    RAW.mkdir(parents=True, exist_ok=True)
    api = RAW / "maps.json"
    get = lambda url, to: subprocess.run(["curl", "-sS", "--compressed", "-m", "240", "--retry", "3", "-o", str(to), url], check=True)
    if not api.exists():
        get("https://valorant-api.com/v1/maps", api)
    out = {m["displayName"]: m for m in json.loads(api.read_text(encoding="utf-8"))["data"] if m["xMultiplier"]}  # only the 5v5 maps
    for name, m in out.items():
        if not (RAW / f"{name}.png").exists():
            get(m["displayIcon"], RAW / f"{name}.png")
    return out


def spot(m, x, y):
    """A game position as a share of the minimap image, from the left and from the top."""
    return y * m["xMultiplier"] + m["xScalarToAdd"], x * m["yMultiplier"] + m["yScalarToAdd"]


def layers(im):
    """Which pixels are floor, box and bomb site."""
    r, g, b, a = (np.asarray(im)[..., k].astype(int) for k in range(4))
    low, high = np.minimum(np.minimum(r, g), b), np.maximum(np.maximum(r, g), b)
    teal, white = (g - r > 60), (low > 225)
    floor = (a > 128) & ~teal & ~white
    site = floor & (r - b > 15) & (abs(r - g) < 8)
    line = floor & (low > 185) & (high - low < 12)  # the thin outlines of boxes and ledges
    parts, n = ndimage.label(floor & ~line)
    size = np.bincount(parts.ravel())
    small = size < BOX
    small[0] = False
    box = ndimage.binary_dilation(small[parts], iterations=2) & floor
    return floor, box & ~(site & ~small[parts] & ~line), site


def plan(name, m):
    im = Image.open(RAW / f"{name}.png").convert("RGBA")
    floor, box, site = layers(im)
    n = im.width // CELL
    share = lambda x: x[:n * CELL, :n * CELL].reshape(n, CELL, n, CELL).mean(axis=(1, 3))
    grid = np.where(share(floor) >= .5, np.where(share(box) >= .5, "o", "."), "#")
    at = lambda u, v: (u * im.width / CELL, v * im.height / CELL)
    spawn, sites = {}, {}
    for c in m["callouts"]:
        p = at(*spot(m, c["location"]["x"], c["location"]["y"]))
        if c["regionName"] == "Site":
            sites[c["superRegionName"]] = p
        elif c["regionName"] == "Spawn":
            spawn["attack" if c["superRegionName"].startswith("Att") else "defend"] = p
    for (where, side), p in SPAWN.items():
        if where == name:
            spawn[side] = at(*p)
    # each yellow patch is a bomb site: it belongs to the nearest site callout
    blobs, k = ndimage.label(ndimage.binary_closing(share(site) >= .4))
    for i in range(1, k + 1):
        ys, xs = np.nonzero(blobs == i)
        if len(ys) >= 12:
            letter = min(sites, key=lambda s: (sites[s][0] - xs.mean()) ** 2 + (sites[s][1] - ys.mean()) ** 2)
            for y, x in zip(ys, xs):
                if grid[y, x] == ".":
                    grid[y, x] = letter
    # only the part you can walk to from the attackers' spawn counts as floor
    walk = (grid != "#") & (grid != "o")
    snap = lambda p: min(zip(*np.nonzero(walk)), key=lambda q: (q[1] + .5 - p[0]) ** 2 + (q[0] + .5 - p[1]) ** 2)
    parts, _ = ndimage.label(walk)
    main = np.argmax(np.bincount(parts.ravel())[1:]) + 1
    lost = {s for s in "ABC" if (grid == s).any() and not ((grid == s) & (parts == main)).any()}
    grid[walk & (parts != main)] = "#"
    walk = parts == main
    grid[(grid == "o") & ~ndimage.binary_dilation(walk, iterations=3)] = "#"
    starts = {side: snap(p) for side, p in spawn.items()}
    # game position -> cell: x = a * gameX + b * gameY + c, and the same for y
    game = np.array([[0, m["xMultiplier"] * n, m["xScalarToAdd"] * n], [m["yMultiplier"] * n, 0, m["yScalarToAdd"] * n]])
    # quarter turns until attackers start at the bottom
    dy, dx = np.subtract(starts["attack"], starts["defend"])
    for _ in range(max(range(4), key=lambda k: [dy, dx, -dy, -dx][k])):
        grid, im = np.rot90(grid, -1), im.transpose(Image.Transpose.ROTATE_270)
        starts = {side: (x, n - 1 - y) for side, (y, x) in starts.items()}
        game = np.array([[0, 0, n] - game[1], game[0]])
    left, top, right, bottom = im.getchannel("A").point(lambda v: 255 * (v > 20)).getbbox()
    x0, y0, x1, y1 = left // CELL, top // CELL, min(-(-right // CELL), n), min(-(-bottom // CELL), n)
    cut = grid[y0:y1, x0:x1]
    game[:, 2] -= x0, y0
    names = []
    for c in m["callouts"]:
        if c["regionName"] in ("Site", "Spawn"):
            continue
        x, y = game @ [c["location"]["x"], c["location"]["y"], 1]
        names.append([c["regionName"] if len(c["superRegionName"]) > 3 else f"{c['superRegionName']} {c['regionName']}", round(x, 1), round(y, 1)])
    print(f"{name:9} {x1 - x0}x{y1 - y0}  sites {''.join(s for s in 'ABC' if (cut == s).any())}" + (f"  NOT REACHED {lost}" if lost else ""))
    return {"w": int(x1 - x0), "h": int(y1 - y0), "rows": "".join(f"{len(list(g))}{ch}" for ch, g in itertools.groupby("".join(cut.ravel()))),
            **{side: [int(p[1] - x0), int(p[0] - y0)] for side, p in starts.items()},
            "game": [[round(float(v), 6) for v in row] for row in game], "names": names}, im.crop((x0 * CELL, y0 * CELL, x1 * CELL, y1 * CELL))


def agents():
    """{agent as GRID spells it, without "/": [its name, its role]}, with the portraits saved for the page."""
    FACES.mkdir(parents=True, exist_ok=True)
    api = FACES / "agents.json"
    get = lambda url, to: subprocess.run(["curl", "-sS", "--compressed", "-m", "240", "--retry", "3", "-o", str(to), url], check=True)
    if not api.exists():
        get("https://valorant-api.com/v1/agents?isPlayableCharacter=true", api)
    out, folder = {}, WEB / "agents"
    folder.mkdir(exist_ok=True)
    for a in json.loads(api.read_text(encoding="utf-8"))["data"]:
        slug = a["displayName"].lower().replace("/", "")
        out[slug] = [a["displayName"], a["role"]["displayName"].lower()]
        raw = FACES / f"{slug}.png"
        if not raw.exists():
            get(a["displayIcon"], raw)
        Image.open(raw).convert("RGBA").resize((FACE, FACE), Image.Resampling.LANCZOS).save(folder / f"{slug}.webp", quality=88)
    return dict(sorted(out.items()))


if __name__ == "__main__":
    folder = WEB / "maps"
    folder.mkdir(exist_ok=True)
    plans = {}
    for name, m in sorted(download().items()):
        plans[name], picture = plan(name, m)
        picture.save(folder / f"{name}.webp", quality=92)
    text = json.dumps(plans, separators=(",", ":"))
    (WEB / "maps.js").write_text("// The real maps as floor plans, made by maps.py. # wall, o box, . floor, A B C bomb sites\n"
                                 f"const ARENA_MAPS = {text};\nconst ARENA_AGENTS = {json.dumps(agents(), separators=(',', ':'))};\n"
                                 'if (typeof module !== "undefined") module.exports = { ARENA_MAPS, ARENA_AGENTS };\n', encoding="utf-8")
    print(f"web/maps.js: {len(plans)} maps, {len(text) // 1024} KB")
