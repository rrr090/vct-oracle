"""Put the built page online: uv run python publish.py (after page.py).

Copies the built files from web/ to the gh-pages branch, which GitHub Pages serves at
https://rrr090.github.io/vct-oracle/. The branch holds only the newest copy.
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent
WEB = ROOT / "web"
FILES = ["index.html", "guide.html", "maps.js", "arena.js", "arena-view.js"]
FOLDERS = ["maps", "agents", "logos"]


def git(*args, cwd=ROOT):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def keys():
    env = ROOT / ".env"
    rows = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    values = [r.split("=", 1)[1].strip().strip("\"'") for r in rows if "=" in r and not r.startswith("#")]
    return [v.encode() for v in values if len(v) > 8]


def copy(out):
    for name in FILES:
        shutil.copy2(WEB / name, out / name)
    for name in FOLDERS:
        shutil.copytree(WEB / name, out / name, ignore=shutil.ignore_patterns("*.tmp", "*.json"))
    (out / ".nojekyll").touch()
    secret = keys()
    for f in out.rglob("*"):
        if f.is_file() and any(k in f.read_bytes() for k in secret):
            raise SystemExit(f"Stopped: {f.name} contains a key from .env")


if __name__ == "__main__":
    url, name, email = git("remote", "get-url", "origin"), git("config", "user.name"), git("config", "user.email")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        out = Path(tmp) / "site"
        out.mkdir()
        copy(out)
        git("init", "-q", "-b", "gh-pages", cwd=out)
        git("config", "core.autocrlf", "false", cwd=out)
        git("add", "-A", cwd=out)
        git("-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "-q", "-m", "Publish site", cwd=out)
        git("push", "-q", "--force", url, "gh-pages", cwd=out)
    print("Published. https://rrr090.github.io/vct-oracle/ updates in a minute or two.")
