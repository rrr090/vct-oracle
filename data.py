"""Turn the Kaggle CSVs into one list of series, in the order each team played them."""
import pickle
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent / "data"
KEY = ["Tournament", "Stage", "Match Type", "Match Name"]
YEARS = range(2021, 2027)
STATS = {"rating": "Rating", "acs": "Average Combat Score", "kills": "Kills", "deaths": "Deaths", "assists": "Assists",
         "kast": "Kill, Assist, Trade, Survive %", "adr": "Average Damage Per Round", "hs": "Headshot %",
         "fk": "First Kills", "fd": "First Deaths"}


ACS = list(STATS).index("acs")


def stage_rank(stage):
    s = stage.lower()
    if "playoff" in s or "knockout" in s or "bracket" in s:
        return 2
    if "play-in" in s or "play in" in s or "main event" in s:
        return 1
    if "open" in s or "qualif" in s:
        return -1
    return 0  # groups, swiss, league weeks


def round_rank(match_type):
    """Match IDs follow the bracket drawing, not the calendar. Fix the rounds where that matters."""
    s = match_type.lower()
    for rank, start in [(-4, "knockout round"), (-4, "opening"), (-3, "winner's"), (-2, "elimination"),
                        (-1, "decider"), (1, "grand final")]:
        if s.startswith(start):
            return rank
    return 0


def load_year(year):
    r = ROOT / "raw" / f"vct_{year}"
    s = pd.read_csv(r / "matches/scores.csv").drop_duplicates(KEY)
    ids = pd.read_csv(r / "ids/tournaments_stages_matches_games_ids.csv").drop_duplicates(KEY)
    s = s.merge(ids[KEY + ["Match ID"]], on=KEY, how="left").dropna(subset=["Match ID"])
    s = s[s["Match Result"].astype(str).str.endswith(" won")]
    s = s[~s.Tournament.str.contains("showmatch", case=False) & ~s.Stage.str.contains("showmatch", case=False)]
    s = s[~s["Match Type"].astype(str).str.contains("showmatch", case=False)]

    maps = {}
    ms = pd.read_csv(r / "matches/maps_scores.csv")
    for row in ms[KEY + ["Map", "Team A", "Team A Score", "Team B Score"]].itertuples(index=False):
        if max(row[6], row[7]) >= 13 and row[6] != row[7]:
            maps.setdefault(row[:4], []).append((row[4], row[5], int(row[6]), int(row[7])))

    cols = KEY + ["Map", "Player", "Team", "Agents", "Side"] + list(STATS.values())
    o = pd.read_csv(r / "matches/overview.csv", usecols=cols, low_memory=False)
    o = o[(o.Side == "both") & (o.Map != "All Maps")]
    for short, col in STATS.items():
        o[short] = pd.to_numeric(o[col].astype(str).str.rstrip("%"), errors="coerce").astype("float32")
    lineups, stats, agents = {}, {}, {}
    for row in o[KEY + ["Map", "Team", "Player", "Agents"] + list(STATS)].itertuples(index=False):
        k = row[:4]
        team = lineups.setdefault((k, row[5]), {})
        team.setdefault(row[4], []).append(row[6])
        stats[(k, row[4], row[6])] = list(row[8:])
        agents[(k, row[4], row[6])] = row[7] if isinstance(row[7], str) else None

    out = []
    for row in s[KEY + ["Team A", "Team B", "Team A Score", "Team B Score", "Match ID"]].itertuples(index=False):
        k, (a, b, sa, sb, mid) = row[:4], row[4:]
        la, lb = lineups.get((k, a)), lineups.get((k, b))
        if not la or not lb or sa == sb or k not in maps:
            continue
        pa = sorted({str(p) for p in next(iter(la.values()))})  # first map: the announced five
        pb = sorted({str(p) for p in next(iter(lb.values()))})
        if len(pa) != 5 or len(pb) != 5:
            continue
        games = []
        for m, first, x, y in maps[k]:
            if first != a:
                x, y = y, x
            g = {"map": m, "a": x, "b": y}
            for side, five in (("a", pa), ("b", pb)):
                g["stats_" + side] = [stats.get((k, m, p)) for p in five]  # in the order of STATS, None if not on this map
                g["acs_" + side] = [s[ACS] if s else None for s in g["stats_" + side]]
                g["agents_" + side] = [agents.get((k, m, p)) for p in five]
            games.append(g)
        out.append({"year": year, "tournament": k[0], "stage": k[1], "type": str(k[2]), "a": a, "b": b,
                    "a_won": int(sa > sb), "wins_needed": int(max(sa, sb)) if max(sa, sb) <= 3 else 1, "id": int(mid),
                    "pa": pa, "pb": pb, "games": games})
    start = {}
    for m in out:
        start[m["tournament"]] = min(start.get(m["tournament"], 10**9), m["id"])
    out.sort(key=lambda m: (start[m["tournament"]], stage_rank(m["stage"]), round_rank(m["type"]), m["id"]))
    return out


def load(refresh=False):
    cache = ROOT / "series.pkl"
    if cache.exists() and not refresh:
        return pickle.loads(cache.read_bytes())
    series = [m for y in YEARS for m in load_year(y)]
    cache.write_bytes(pickle.dumps(series))
    return series


if __name__ == "__main__":
    from collections import Counter
    s = load(refresh=True)
    print(len(s), "series", Counter(m["year"] for m in s))
    print("team A won", sum(m["a_won"] for m in s) / len(s), Counter(m["wins_needed"] for m in s))
