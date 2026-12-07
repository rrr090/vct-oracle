"""Test the API keys in .env without ever printing them.

uv run --env-file .env check_keys.py
"""
import json
import os
import urllib.error
import urllib.request


def call(url, headers, body=None):
    data = json.dumps(body).encode() if body else None
    headers = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"} | headers
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=40) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:200].decode(errors="replace")
    except Exception as e:
        return None, type(e).__name__


def pandascore(key):
    url = "https://api.pandascore.co/valorant/matches/upcoming?per_page=3"
    status, out = call(url, {"Authorization": f"Bearer {key}"})
    if status != 200:
        return f"failed ({status}): {out}"
    return "works. Next matches: " + "; ".join(f"{m['begin_at']} {m['name']}" for m in out)


def grid(key):
    url = "https://api-op.grid.gg/central-data/graphql"
    status, out = call(url, {"x-api-key": key}, {"query": "{ titles { id name } }"})
    if status != 200 or "errors" in out:
        return f"failed ({status}): {str(out)[:200]}"
    return "works. Games: " + ", ".join(t["name"] for t in out["data"]["titles"])


for name, var, test in [("PandaScore", "PANDASCORE_TOKEN", pandascore), ("GRID", "GRID_API_KEY", grid)]:
    key = os.environ.get(var, "").strip()
    print(f"{name}: {test(key) if key else 'no key in .env yet'}")
