"""The real maps for the simulator: downloads each minimap once and turns it into a floor plan the bots can walk on.

Writes web/maps.js (floor plans, saved in git) and web/maps/<Map>.webp (the drawing, not in git, like the logos).
The minimaps are Riot's, served by valorant-api.com. Run again after a new map comes out.

uv run python maps.py
"""
import itertools
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

RAW, WEB = Path("data/maps"), Path("web")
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
    ys, xs = np.nonzero(grid != "#")
    y0, x0 = ys.min() - 1, xs.min() - 1
    y0, x0, y1, x1 = max(y0, 0), max(x0, 0), min(ys.max() + 2, n), min(xs.max() + 2, n)
    cut = grid[y0:y1, x0:x1]
    print(f"{name:9} {x1 - x0}x{y1 - y0}  sites {''.join(s for s in 'ABC' if (cut == s).any())}" + (f"  NOT REACHED {lost}" if lost else ""))
    return {"w": int(x1 - x0), "h": int(y1 - y0), "rows": "".join(f"{len(list(g))}{ch}" for ch, g in itertools.groupby("".join(cut.ravel()))),
            **{side: [int(p[1] - x0), int(p[0] - y0)] for side, p in starts.items()},
            # game position -> cell: x = ax * gameY + bx, y = ay * gameX + by
            "game": [round(v, 6) for v in (m["xMultiplier"] * n, m["xScalarToAdd"] * n - x0, m["yMultiplier"] * n, m["yScalarToAdd"] * n - y0)]}, \
        paint(im, floor, site).crop((x0 * CELL, y0 * CELL, x1 * CELL, y1 * CELL))


def paint(im, floor, site):
    """The minimap in the page's dark colours."""
    px = np.asarray(im).astype(float)
    light = px[..., :3].min(axis=-1)
    t = np.clip((light - 105) / 150, 0, 1)[..., None]
    out = np.array([30, 38, 52]) * (1 - t) + np.array([150, 165, 190]) * t
    out[site] = out[site] * .75 + np.array([150, 135, 60]) * .25
    teal = px[..., 1] - px[..., 0] > 60
    alpha = np.where(teal, 0, px[..., 3])
    return Image.fromarray(np.dstack([out, alpha]).astype("uint8"), "RGBA")


if __name__ == "__main__":
    folder = WEB / "maps"
    folder.mkdir(exist_ok=True)
    plans = {}
    for name, m in sorted(download().items()):
        plans[name], picture = plan(name, m)
        picture.save(folder / f"{name}.webp", quality=88)
    text = json.dumps(plans, separators=(",", ":"))
    (WEB / "maps.js").write_text("// The real maps as floor plans, made by maps.py. # wall, o box, . floor, A B C bomb sites\n"
                                 f"const ARENA_MAPS = {text};\nif (typeof module !== \"undefined\") module.exports = ARENA_MAPS;\n", encoding="utf-8")
    print(f"web/maps.js: {len(plans)} maps, {len(text) // 1024} KB")
