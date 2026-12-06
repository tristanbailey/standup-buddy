"""Intrusive thoughts, doubts and worries: what's pulling at your attention.

Each thought gets one of four treatments, chosen by you:

    park   give it a time. Sam brings it back then, so you can stop
           carrying it until then (worry postponement).
    count  keep a tally each time it shows up. Seeing "5x" turns a vague
           pull into a number (self-monitoring).
    rate   how likely is it (0-10), how bad would it be (0-10), and what
           would you do if it happened. At the end of the day Sam asks
           what actually happened (a reality check).
    note   just write it down and move on (naming it is often enough).

You can also add a positive version: what you'll do instead.

The data lives in .doubts.json; doubts.md is a readable copy rewritten on
every change.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

MODES = {"park": "parked", "count": "counting", "rate": "rated", "note": "noted"}


class Doubts:
    def __init__(self, md_path: Path):
        self.md_path = md_path
        self.data_path = md_path.with_name(".doubts.json")
        try:
            self.items: list[dict] = json.loads(self.data_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = []

    # -- storage ------------------------------------------------------------
    def save(self) -> None:
        self.data_path.write_text(json.dumps(self.items, indent=1, ensure_ascii=False), encoding="utf-8")
        self.md_path.write_text(self.render(), encoding="utf-8")

    def get(self, did: int) -> dict:
        return next(d for d in self.items if d["id"] == did)

    # -- changes ------------------------------------------------------------
    def add(self, text: str, mode: str, now: datetime, *, reframe: str = "",
            park_until: datetime | None = None, likely: int | None = None,
            impact: int | None = None, coping: str = "") -> dict:
        d = {
            "id": max((x["id"] for x in self.items), default=0) + 1,
            "text": text.strip(), "mode": mode, "reframe": reframe.strip(),
            "created": now.isoformat(timespec="minutes"),
            "seen": [now.isoformat(timespec="minutes")], "count": 1,
            "park_until": park_until.isoformat(timespec="minutes") if park_until else None,
            "park_fired": False, "likely": likely, "impact": impact, "coping": coping.strip(),
            "status": "open", "outcome": None, "happened": None,
        }
        self.items.append(d)
        self.save()
        return d

    def bump(self, did: int, now: datetime) -> dict:
        d = self.get(did)
        d["count"] += 1
        d["seen"].append(now.isoformat(timespec="minutes"))
        self.save()
        return d

    def park(self, did: int, until: datetime) -> None:
        d = self.get(did)
        d["mode"], d["park_until"], d["park_fired"] = "park", until.isoformat(timespec="minutes"), False
        self.save()

    def settle(self, did: int, status: str, outcome: str = "", happened: bool | None = None) -> None:
        d = self.get(did)
        d["status"] = status  # "done", "let go" or "checked"
        d["outcome"] = outcome.strip() or d["outcome"]
        d["happened"] = happened if happened is not None else d["happened"]
        self.save()

    # -- queries ------------------------------------------------------------
    def open(self) -> list[dict]:
        return [d for d in self.items if d["status"] == "open"]

    def due_parked(self, now: datetime) -> dict | None:
        for d in self.open():
            if d["mode"] == "park" and not d["park_fired"] and d["park_until"] \
                    and datetime.fromisoformat(d["park_until"]) <= now:
                return d
        return None

    def mark_fired(self, did: int) -> None:
        self.get(did)["park_fired"] = True
        self.save()

    def rearm(self) -> int:
        """Parked thoughts that came back but were never answered (the app
        quit, or the popup was lost) come back again. Returns how many."""
        stuck = [d for d in self.open() if d["mode"] == "park" and d["park_fired"]]
        for d in stuck:
            d["park_fired"] = False
        if stuck:
            self.save()
        return len(stuck)

    def rated_to_check(self) -> list[dict]:
        return [d for d in self.open() if d["mode"] == "rate" and d["likely"] is not None]

    def most_counted(self) -> dict | None:
        counted = [d for d in self.open() if d["count"] >= 2]
        return max(counted, key=lambda d: d["count"]) if counted else None

    # -- markdown -----------------------------------------------------------
    @staticmethod
    def describe(d: dict) -> str:
        bits = []
        if d["count"] > 1:
            bits.append(f"{d['count']}×")
        if d["mode"] == "park" and d["park_until"]:
            bits.append(f"parked until {datetime.fromisoformat(d['park_until']):%a %H:%M}")
        elif d["mode"] == "count":
            bits.append("counting")
        if d["likely"] is not None:
            r = f"rated {d['likely']}/10 likely"
            if d["impact"] is not None:
                r += f", {d['impact']}/10 bad"
            bits.append(r)
        if d["coping"]:
            bits.append(f"if it happens: {d['coping']}")
        if d["reframe"]:
            bits.append(f"instead: {d['reframe']}")
        return " · ".join(bits)

    def render(self) -> str:
        out = ["# On my mind", "",
               "Thoughts that pulled at your attention, and what you chose to do with them.",
               "_Written by Standup Buddy from .doubts.json: edits here are overwritten._", ""]
        checked = [d for d in self.items if d["happened"] is not None]
        if checked:
            came_true = sum(1 for d in checked if d["happened"])
            out += [f"**Reality check so far:** {came_true} of {len(checked)} rated worries came true.", ""]
        out.append("## Open")
        opens = sorted(self.open(), key=lambda d: (-d["count"], d["created"]))
        if not opens:
            out.append("_Nothing open._")
        for d in opens:
            when = datetime.fromisoformat(d["created"])
            desc = self.describe(d)
            out.append(f"- **“{d['text']}”**" + (f" · {desc}" if desc else ""))
            out.append(f"  _first noted {when:%a %d %b %H:%M}_")
        settled = [d for d in self.items if d["status"] != "open"]
        if settled:
            out += ["", "## Settled"]
            for d in reversed(settled[-50:]):
                line = f"- ~~“{d['text']}”~~ · {d['status']}"
                if d["likely"] is not None:
                    line += f" · predicted {d['likely']}/10"
                if d["happened"] is not None:
                    line += " · **it happened**" if d["happened"] else " · **it didn't happen**"
                if d["outcome"]:
                    line += f" · {d['outcome']}"
                out.append(line)
        return "\n".join(out) + "\n"
