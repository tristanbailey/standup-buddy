"""Print the tokens Claude Code used in this project since the last commit.

Reads usage from the newest session transcript in
~/.claude/projects/<this project>/ and counts assistant messages written after
the time of HEAD's commit. Prints one line for the commit message, e.g.

    Tokens: 1,234 in, 56,789 cache read, 2,345 cache write, 3,456 out

Usage: python3 scripts/tokens.py [--all]   (--all: whole session, ignore HEAD)
"""
import json, subprocess, sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
proj = Path.home() / ".claude" / "projects" / str(ROOT).replace("/", "-")
files = sorted(proj.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
if not files:
    sys.exit("Tokens: unknown (no session transcript found)")

since = None
if "--all" not in sys.argv:
    out = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%cI"],
                         capture_output=True, text=True).stdout.strip()
    since = datetime.fromisoformat(out) if out else None

usage = {}  # message id -> usage; streamed messages repeat, the last copy wins
for line in files[-1].open():
    try:
        d = json.loads(line)
    except ValueError:
        continue
    if d.get("type") != "assistant" or "usage" not in d.get("message", {}):
        continue
    ts = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00"))
    if since and ts <= since:
        continue
    usage[d["message"].get("id") or d.get("uuid")] = d["message"]["usage"]

tot = {k: sum(u.get(k, 0) or 0 for u in usage.values()) for k in
       ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")}
print(f"Tokens: {tot['input_tokens']:,} in, {tot['cache_read_input_tokens']:,} cache read, "
      f"{tot['cache_creation_input_tokens']:,} cache write, {tot['output_tokens']:,} out")
