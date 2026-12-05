#!/usr/bin/env python3
"""Standup Buddy: a faux colleague who checks in at random times during
set windows, and writes your answers to one markdown file per week.

    python buddy.py                 run in the background (the normal mode)
    python buddy.py ask [kind]      pop a question now (kind: start, checkin,
                                    later, progress, wrapup, review)
    python buddy.py schedule        show today's planned check-ins
    python buddy.py preview [kind]  print sample questions without a popup
    python buddy.py pause [today|45m|2h]   /   python buddy.py resume

Stdlib only (Python 3.11+ with tkinter).
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import tomllib
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

import prompts

HERE = Path(__file__).resolve().parent
KINDS = list(prompts.QUESTIONS)
KIND_LABEL = {"start": "kick-off", "checkin": "check-in", "later": "what's next",
              "progress": "progress", "wrapup": "wrap-up", "review": "end of day"}
DAY_ABBR = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def hhmm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


@dataclass
class Window:
    kind: str
    start: time
    end: time
    count: int = 1


@dataclass
class Config:
    name: str
    boss: str
    stakeholder: str
    project: str
    weekdays: list[str]
    day_end: time
    min_gap: int
    snooze: int
    stale_after: int
    windows: list[Window]
    journal_dir: Path
    tasks_file: Path
    state_file: Path

    @classmethod
    def load(cls, path: Path) -> "Config":
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        base = path.parent
        you, col, day, files = (raw.get(k, {}) for k in ("you", "colleague", "day", "files"))
        windows = []
        for w in raw.get("window", []):
            if w["kind"] not in KINDS:
                sys.exit(f"config: unknown window kind {w['kind']!r} (use one of {', '.join(KINDS)})")
            windows.append(Window(w["kind"], hhmm(w["start"]), hhmm(w["end"]), int(w.get("count", 1))))
        return cls(
            name=you.get("name", ""),
            boss=col.get("name", "Sam"),
            stakeholder=col.get("stakeholder", "the client"),
            project=col.get("project", "the project"),
            weekdays=day.get("weekdays", DAY_ABBR[:5]),
            day_end=hhmm(day.get("end", "17:30")),
            min_gap=int(day.get("min_gap_minutes", 25)),
            snooze=int(day.get("snooze_minutes", 10)),
            stale_after=int(day.get("stale_after_minutes", 30)),
            windows=windows,
            journal_dir=base / files.get("journal_dir", "journal"),
            tasks_file=base / files.get("tasks_file", "tasks.md"),
            state_file=base / ".buddy-state.json",
        )


# ---------------------------------------------------------------------------
# Schedule
# ---------------------------------------------------------------------------

def build_schedule(cfg: Config, day: date, rng: random.Random) -> list[dict]:
    """Random times inside each window, at least min_gap apart."""
    if DAY_ABBR[day.weekday()] not in cfg.weekdays:
        return []
    chosen: list[tuple[datetime, str]] = []
    gap = timedelta(minutes=cfg.min_gap)
    for w in sorted(cfg.windows, key=lambda w: w.start):
        lo = datetime.combine(day, w.start)
        span = int((datetime.combine(day, w.end) - lo).total_seconds() // 60)
        for _ in range(w.count):
            for _attempt in range(200):
                t = lo + timedelta(minutes=rng.randint(0, max(span, 0)))
                if all(abs(t - c) >= gap for c, _ in chosen):
                    chosen.append((t, w.kind))
                    break
    chosen.sort()
    return [{"at": t.isoformat(timespec="minutes"), "kind": k, "status": "pending"} for t, k in chosen]


# ---------------------------------------------------------------------------
# State (schedule for today, recently used questions, pause)
# ---------------------------------------------------------------------------

class State:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        try:
            self.data = json.loads(cfg.state_file.read_text())
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("recent", [])

    def save(self) -> None:
        self.cfg.state_file.write_text(json.dumps(self.data, indent=1))

    def today(self, now: datetime) -> list[dict]:
        if self.data.get("date") != now.date().isoformat():
            self.data["date"] = now.date().isoformat()
            self.data["schedule"] = build_schedule(self.cfg, now.date(), random.Random())
            self.save()
        return self.data["schedule"]

    def paused(self, now: datetime) -> bool:
        until = self.data.get("paused_until")
        return bool(until) and now < datetime.fromisoformat(until)

    def remember(self, template: str) -> None:
        self.data["recent"] = (self.data["recent"] + [template])[-15:]
        self.save()


# ---------------------------------------------------------------------------
# Journal: journal/2026-W49.md
# ---------------------------------------------------------------------------

ENTRY_RE = re.compile(r"^### (\d\d:\d\d) · (\S+)", re.M)


def week_file(cfg: Config, d: date) -> Path:
    y, w, _ = d.isocalendar()
    return cfg.journal_dir / f"{y}-W{w:02d}.md"


def day_heading(d: date) -> str:
    return f"## {d:%A} {d.day} {d:%B}"


def week_heading(d: date) -> str:
    monday = d - timedelta(days=d.weekday())
    sunday = monday + timedelta(days=6)
    y, w, _ = d.isocalendar()
    return f"# Week {w}, {y} · {monday.day} {monday:%b} – {sunday.day} {sunday:%b}"


def append_entry(cfg: Config, when: datetime, kind: str, question: str, answer: str) -> Path:
    path = week_file(cfg, when.date())
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.exists() else week_heading(when.date()) + "\n"
    if day_heading(when.date()) not in text:
        text = text.rstrip("\n") + f"\n\n{day_heading(when.date())}\n"
    body = answer.strip() or "_(skipped)_"
    text = text.rstrip("\n") + (
        f"\n\n### {when:%H:%M} · {kind}\n> **{cfg.boss}:** {question}\n\n{body}\n"
    )
    path.write_text(text, encoding="utf-8")
    return path


def todays_answers(cfg: Config, d: date) -> list[tuple[str, str]]:
    """[(kind, answer), ...] for today, oldest first, skips excluded."""
    path = week_file(cfg, d)
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    start = text.find(day_heading(d))
    if start < 0:
        return []
    section = text[start + len(day_heading(d)):]
    nxt = section.find("\n## ")
    section = section if nxt < 0 else section[:nxt]
    out = []
    parts = ENTRY_RE.split(section)
    # parts = [preamble, time, kind, body, time, kind, body, ...]
    for i in range(1, len(parts) - 2, 3):
        kind, body = parts[i + 1], parts[i + 2]
        lines = [l for l in body.strip().splitlines() if not l.startswith(">")]
        answer = "\n".join(lines).strip()
        if answer and answer != "_(skipped)_":
            out.append((kind, answer))
    return out


# ---------------------------------------------------------------------------
# Tasks: optional "- [ ] thing" checklist
# ---------------------------------------------------------------------------

TASK_RE = re.compile(r"^(\s*[-*] \[)( |x|X)(\]\s+)(.+)$")


def open_tasks(cfg: Config) -> list[str]:
    if not cfg.tasks_file.exists():
        return []
    out = []
    for line in cfg.tasks_file.read_text(encoding="utf-8").splitlines():
        m = TASK_RE.match(line)
        if m and m.group(2) == " ":
            out.append(m.group(4).strip())
    return out


def tick_task(cfg: Config, task: str) -> bool:
    if not cfg.tasks_file.exists():
        return False
    lines = cfg.tasks_file.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        m = TASK_RE.match(line)
        if m and m.group(2) == " " and m.group(4).strip() == task:
            lines[i] = f"{m.group(1)}x{m.group(3)}{m.group(4)}"
            cfg.tasks_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return True
    return False


def add_tasks(cfg: Config, items: list[str]) -> None:
    if not items:
        return
    existing = cfg.tasks_file.read_text(encoding="utf-8") if cfg.tasks_file.exists() else "# Tasks\n"
    existing = existing.rstrip("\n") + "\n" + "".join(f"- [ ] {t}\n" for t in items)
    cfg.tasks_file.write_text(existing, encoding="utf-8")


DONE_RE = re.compile(r"^\s*(y|yes|yep|yeah|yup|done|finished|complete|completed|shipped|landed)\b", re.I)


def new_tasks_in(answer: str) -> list[str]:
    """Lines starting with '+' in an answer become new tasks."""
    return [l.strip()[1:].strip() for l in answer.splitlines() if l.strip().startswith("+") and l.strip()[1:].strip()]


# ---------------------------------------------------------------------------
# Context for the prompt composer
# ---------------------------------------------------------------------------

def snippet(text: str, limit: int = 60) -> str:
    first = re.split(r"(?<=[.!?])\s|\n", text.strip(), maxsplit=1)[0].strip().rstrip(".!")
    if len(first) > limit:
        first = first[:limit].rsplit(" ", 1)[0].rstrip(",;:-") + "\u2026"
    return f"\u201c{first}\u201d"


def build_context(cfg: Config, now: datetime, rng: random.Random) -> tuple[dict, str | None]:
    answers = todays_answers(cfg, now.date())
    latest = {}
    for kind, ans in answers:
        latest[kind] = ans
    tasks = open_tasks(cfg)
    task = rng.choice(tasks) if tasks else None
    mins_left = int((datetime.combine(now.date(), cfg.day_end) - now).total_seconds() // 60)
    mins_left = max(5, round(mins_left / 5) * 5)
    ctx = {
        "name": cfg.name, "boss": cfg.boss, "stakeholder": cfg.stakeholder, "project": cfg.project,
        "day": f"{now:%A}", "period": "morning" if now.hour < 12 else "afternoon",
        "mins_left": mins_left,
        "plan": snippet(latest["start"]) if "start" in latest else None,
        "doing": snippet(latest["checkin"]) if "checkin" in latest else None,
        "later": snippet(latest["later"]) if "later" in latest else None,
        "task": f"\u201c{task}\u201d" if task else None,
    }
    return ctx, task


# ---------------------------------------------------------------------------
# The popup
# ---------------------------------------------------------------------------

class Asker:
    """Owns the Tk root. In run mode it polls the schedule with root.after so
    everything stays on the main thread (required on macOS)."""

    def __init__(self, cfg: Config, state: State):
        try:
            import tkinter as tk  # imported lazily so `preview`/`schedule` work headless
        except ImportError:
            v = f"{sys.version_info.major}.{sys.version_info.minor}"
            sys.exit(f"This Python ({sys.executable}) has no Tk support, which the popup needs.\n"
                     f"Homebrew users: brew install python-tk@{v}")
        self.tk = tk
        self.cfg, self.state = cfg, state
        self.root = tk.Tk()
        self.root.withdraw()
        self.open = False

    # -- one question ------------------------------------------------------
    def ask(self, kind: str, on_close=None) -> None:
        tk = self.tk
        now = datetime.now()
        rng = random.Random()
        ctx, task = build_context(self.cfg, now, rng)
        message, template = prompts.compose(kind, ctx, rng, self.state.data["recent"])
        asked_about_task = task if "{task}" in template else None
        self.open = True

        win = tk.Toplevel(self.root)
        win.title(f"{self.cfg.boss} · {KIND_LABEL[kind]}")
        win.attributes("-topmost", True)
        win.resizable(True, True)
        pad = {"padx": 14}

        tk.Label(win, text=f"{self.cfg.boss}  ·  {now:%H:%M}", font=("TkDefaultFont", 10, "bold"),
                 fg="#666", anchor="w").pack(fill="x", pady=(12, 2), **pad)
        tk.Label(win, text=message, wraplength=600, justify="left", anchor="w",
                 font=("TkDefaultFont", 13)).pack(fill="x", pady=(0, 10), **pad)
        box = tk.Text(win, width=56, height=6, wrap="word", font=("TkDefaultFont", 12),
                      relief="solid", borderwidth=1)
        box.pack(fill="both", expand=True, **pad)
        tk.Label(win, text="Ctrl/\u2318+Enter to send  \u00b7  start a line with + to add a task",
                 fg="#888", font=("TkDefaultFont", 9), anchor="w").pack(fill="x", pady=(4, 0), **pad)

        def finish(answer: str | None, status: str):
            self.state.remember(template)
            if answer is not None:
                append_entry(self.cfg, now, kind, message, answer)
                add_tasks(self.cfg, new_tasks_in(answer))
                if asked_about_task and DONE_RE.match(answer):
                    tick_task(self.cfg, asked_about_task)
            win.destroy()
            self.open = False
            if on_close:
                on_close(status)

        def send(_e=None):
            finish(box.get("1.0", "end").strip(), "answered")
            return "break"

        def skip():
            finish("", "skipped")

        def snooze():
            win.destroy()
            self.open = False
            if on_close:
                on_close("snoozed")

        def out_today():
            finish("_(out for the rest of the day)_", "out")

        row = tk.Frame(win)
        row.pack(fill="x", pady=12, **pad)
        tk.Button(row, text="Send", width=8, command=send, default="active").pack(side="right")
        tk.Button(row, text=f"Snooze {self.cfg.snooze}m", command=snooze).pack(side="right", padx=6)
        tk.Button(row, text="Skip", command=skip).pack(side="right")
        tk.Button(row, text="Done for today", command=out_today).pack(side="left")

        for seq in ("<Control-Return>", "<Command-Return>"):
            try:
                win.bind(seq, send)
            except tk.TclError:
                pass
        win.bind("<Escape>", lambda e: snooze())
        win.protocol("WM_DELETE_WINDOW", snooze)

        win.update_idletasks()
        x = win.winfo_screenwidth() - win.winfo_reqwidth() - 40
        win.geometry(f"+{max(x, 0)}+60")
        win.bell()
        win.lift()
        win.focus_force()
        box.focus_set()

    # -- background loop ---------------------------------------------------
    def run(self) -> None:
        self.tick()
        self.root.mainloop()

    def tick(self) -> None:
        try:
            self._tick()
        finally:
            self.root.after(20_000, self.tick)

    def _tick(self) -> None:
        if self.open:
            return
        now = datetime.now()
        schedule = self.state.today(now)
        if self.state.paused(now):
            return
        due = [s for s in schedule if s["status"] == "pending" and datetime.fromisoformat(s["at"]) <= now]
        if not due:
            return
        # Only fire the most recent one; anything older is dropped.
        for s in due[:-1]:
            s["status"] = "missed"
        item = due[-1]
        if now - datetime.fromisoformat(item["at"]) > timedelta(minutes=self.cfg.stale_after):
            item["status"] = "missed"
            self.state.save()
            return
        item["status"] = "asking"
        self.state.save()

        def closed(status: str):
            if status == "snoozed":
                item["status"] = "pending"
                item["at"] = (datetime.now() + timedelta(minutes=self.cfg.snooze)).isoformat(timespec="minutes")
            elif status == "out":
                item["status"] = "answered"
                for s in schedule:
                    if s["status"] == "pending":
                        s["status"] = "cancelled"
            else:
                item["status"] = status
            self.state.save()

        self.ask(item["kind"], closed)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_duration(s: str, now: datetime) -> datetime:
    if s == "today":
        return datetime.combine(now.date() + timedelta(days=1), time(0, 0))
    m = re.fullmatch(r"(\d+)\s*([mh])", s)
    if not m:
        sys.exit("pause: use 'today', e.g. '45m' or '2h'")
    n = int(m.group(1))
    return now + (timedelta(hours=n) if m.group(2) == "h" else timedelta(minutes=n))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=HERE / "config.toml")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("run")
    a = sub.add_parser("ask"); a.add_argument("kind", nargs="?", choices=KINDS, default="checkin")
    sub.add_parser("schedule")
    p = sub.add_parser("preview"); p.add_argument("kind", nargs="?", choices=KINDS)
    p.add_argument("-n", type=int, default=6)
    pa = sub.add_parser("pause"); pa.add_argument("duration", nargs="?", default="today")
    sub.add_parser("resume")
    args = ap.parse_args(argv)

    cfg = Config.load(args.config)
    state = State(cfg)
    now = datetime.now()

    if args.cmd == "schedule":
        sched = state.today(now)
        if not sched:
            print("No check-ins today (not a working day in config).")
        for s in sched:
            print(f"{s['at'][11:]}  {KIND_LABEL[s['kind']]:<12} {s['status']}")
        if state.paused(now):
            print(f"\nPaused until {state.data['paused_until'][11:16]}")
    elif args.cmd == "preview":
        rng = random.Random()
        recent: list[str] = []
        for kind in [args.kind] if args.kind else KINDS:
            print(f"\n[{kind}]")
            for _ in range(args.n):
                ctx, _task = build_context(cfg, now, rng)
                msg, tpl = prompts.compose(kind, ctx, rng, recent)
                recent = (recent + [tpl])[-8:]
                print(" -", msg)
    elif args.cmd == "pause":
        until = parse_duration(args.duration, now)
        state.data["paused_until"] = until.isoformat(timespec="minutes")
        state.save()
        print(f"Paused until {until:%a %H:%M}.")
    elif args.cmd == "resume":
        state.data.pop("paused_until", None)
        state.save()
        print("Resumed.")
    elif args.cmd == "ask":
        asker = Asker(cfg, state)
        asker.ask(args.kind, lambda _s: asker.root.quit())
        asker.root.mainloop()
    else:
        Asker(cfg, state).run()


if __name__ == "__main__":
    main()
