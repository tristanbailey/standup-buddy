#!/usr/bin/env python3
"""Standup Buddy: a faux colleague who checks in at random times during
set windows, and writes your answers to one markdown file per week.

    python buddy.py                 run in the background (the normal mode)
    python buddy.py ask [kind]      pop a question now (kind: start, checkin,
                                    later, progress, wrapup, review, mind)
    python buddy.py mind            note a nagging thought right now
    python buddy.py schedule        show today's planned check-ins
    python buddy.py preview [kind]  print sample questions without a popup
    python buddy.py pause [today|45m|2h]   /   python buddy.py resume
    python buddy.py claude [kind]   have Claude write one question now (test)

Stdlib only (Python 3.11+ with tkinter).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path

import prompts
from doubts import Doubts

HERE = Path(__file__).resolve().parent
KINDS = list(prompts.QUESTIONS)
KIND_LABEL = {"start": "kick-off", "checkin": "check-in", "later": "what's next",
              "progress": "progress", "wrapup": "wrap-up", "review": "end of day",
              "mind": "on your mind", "weekly": "week review", "parked": "parked thought",
              "tasks": "task list"}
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
    on_break: bool = False   # wait for a pause in typing/mouse before asking
    days: list[str] | None = None   # only on these days, e.g. ["Fri"]; None = every day


@dataclass
class Config:
    name: str
    boss: str
    stakeholder: str
    project: str
    weekdays: list[str]
    day_start: time
    day_end: time
    min_gap: int
    snooze: int
    stale_after: int
    ease_off: bool
    ease_off_at: float
    park_minutes: int
    break_idle: int
    break_wait: int
    meeting_apps: list[str]
    switch_after: int
    watch_repos: list[Path]
    windows: list[Window]
    journal_dir: Path
    tasks_file: Path
    doubts_file: Path
    state_file: Path
    history_file: Path = Path(".buddy-history.jsonl")
    show_status: bool = False     # the small "next check-in" strip (ui.StatusStrip)
    tray: bool = False            # menu-bar / tray icon (tray.py), if its package is installed
    strip_with_tray: bool = False # keep the strip as well when the tray icon is running
    commands_file: Path = Path(".buddy-commands.jsonl")
    claude: dict = field(default_factory=dict)   # raw [claude] section, see claude_writer.py
    mode: str = "work"                           # "work", or "weekend" for the [weekend] profile
    weekend: dict | None = None                  # weekend overrides, applied by for_day()
    base: "Config | None" = field(default=None, repr=False)  # the work settings, on a weekend copy

    def for_day(self, d: date) -> "Config":
        """The settings for a given day: the [weekend] profile on its days
        (its own windows, hours and task list), otherwise the work settings.
        Always derived from the work settings, so it's safe to call on either."""
        src = self.base or self
        w = src.weekend
        if not w or DAY_ABBR[d.weekday()] not in w["weekdays"]:
            return src
        return replace(src, mode="weekend", base=src, **w)

    def wants_strip(self, tray_running: bool) -> bool:
        """Show the floating strip? It stands in for the tray icon when that
        isn't running, and sits beside it only if strip_with_tray is set."""
        return self.show_status and (not tray_running or self.strip_with_tray)

    @classmethod
    def load(cls, path: Path) -> "Config":
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        base = path.parent
        you, col, day, files = (raw.get(k, {}) for k in ("you", "colleague", "day", "files"))
        windows = _windows(raw.get("window", []))
        weekend = None
        we = raw.get("weekend", {})
        if we.get("enabled", False):
            weekend = dict(
                weekdays=we.get("weekdays", ["Sat", "Sun"]),
                day_start=hhmm(we.get("start", "10:00")),
                day_end=hhmm(we.get("end", "19:00")),
                windows=_windows(we.get("window", [])),
                tasks_file=base / we.get("tasks_file", "personal.md"),
            )
        stale_after = int(day.get("stale_after_minutes", 30))
        return cls(
            name=you.get("name", ""),
            boss=col.get("name", "Sam"),
            stakeholder=col.get("stakeholder", "the client"),
            project=col.get("project", "the project"),
            weekdays=day.get("weekdays", DAY_ABBR[:5]),
            day_start=hhmm(day.get("start", "09:00")),
            day_end=hhmm(day.get("end", "17:30")),
            min_gap=int(day.get("min_gap_minutes", 25)),
            snooze=int(day.get("snooze_minutes", 10)),
            stale_after=stale_after,
            ease_off=bool(day.get("ease_off", True)),
            ease_off_at=float(day.get("ease_off_at", 0.5)),
            park_minutes=int(day.get("park_minutes", 120)),
            break_idle=int(day.get("break_idle_seconds", 45)),
            # Keep the wait under stale_after, or a waiting prompt would be dropped.
            break_wait=max(0, min(int(day.get("break_wait_minutes", 15)), stale_after - 1)),
            meeting_apps=[a.lower() for a in day.get("meeting_apps", DEFAULT_MEETING_APPS)],
            switch_after=int(day.get("switch_after_minutes", 10)),
            watch_repos=[Path(r).expanduser() for r in day.get("watch_repos", [])],
            windows=windows,
            journal_dir=base / files.get("journal_dir", "journal"),
            tasks_file=base / files.get("tasks_file", "tasks.md"),
            doubts_file=base / files.get("doubts_file", "doubts.md"),
            state_file=base / ".buddy-state.json",
            history_file=base / ".buddy-history.jsonl",
            show_status=bool(raw.get("status", {}).get("show", False)),
            tray=bool(raw.get("status", {}).get("tray", False)),
            strip_with_tray=bool(raw.get("status", {}).get("strip_with_tray", False)),
            commands_file=base / ".buddy-commands.jsonl",
            claude=raw.get("claude", {}),
            weekend=weekend,
        )


def _windows(raw: list[dict]) -> list[Window]:
    out = []
    for w in raw:
        if w["kind"] not in KINDS:
            sys.exit(f"config: unknown window kind {w['kind']!r} (use one of {', '.join(KINDS)})")
        out.append(Window(w["kind"], hhmm(w["start"]), hhmm(w["end"]), int(w.get("count", 1)),
                          bool(w.get("on_break", False)), w.get("days")))
    return out


# ---------------------------------------------------------------------------
# Schedule
# ---------------------------------------------------------------------------

ANCHOR_KINDS = ("start", "wrapup", "review", "weekly")   # never dropped when easing off


def build_schedule(cfg: Config, day: date, rng: random.Random, drop_share: float = 0.0) -> list[dict]:
    """Random times inside each window, at least min_gap apart. With
    drop_share > 0 (easing off), that share of the non-anchor prompts is left out."""
    cfg = cfg.for_day(day)  # on a weekend day this is the [weekend] profile
    if DAY_ABBR[day.weekday()] not in cfg.weekdays:
        return []
    chosen: list[tuple[datetime, Window]] = []
    gap = timedelta(minutes=cfg.min_gap)
    for w in sorted(cfg.windows, key=lambda w: w.start):
        if w.days and DAY_ABBR[day.weekday()] not in w.days:
            continue
        lo = datetime.combine(day, w.start)
        span = int((datetime.combine(day, w.end) - lo).total_seconds() // 60)
        for _ in range(w.count):
            for _attempt in range(200):
                t = lo + timedelta(minutes=rng.randint(0, max(span, 0)))
                if all(abs(t - c) >= gap for c, _ in chosen):
                    chosen.append((t, w))
                    break
    chosen.sort(key=lambda c: c[0])
    if drop_share > 0:
        chosen = [c for c in chosen if c[1].kind in ANCHOR_KINDS or rng.random() >= drop_share]
    return [{"at": t.isoformat(timespec="minutes"), "kind": w.kind, "status": "pending",
             "on_break": w.on_break} for t, w in chosen]


DEFAULT_MEETING_APPS = ["zoom.us", "zoom", "microsoft teams", "teams", "webex", "facetime",
                        "google meet", "skype", "whereby"]


class BreakSignals:
    """Clues to a natural break besides an input pause, fed each tick:
    - switching app after a long stretch in one (a task boundary), or
      leaving a meeting app;
    - a git commit in one of the watched repos;
    - and the opposite: a meeting app in front means "not now"."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.app: str | None = None
        self.since: datetime | None = None     # when the current app came to the front
        self.switched_at: datetime | None = None
        self.commit_at: datetime | None = None
        self.heads: dict[Path, float] = {}

    def is_meeting(self, app: str | None) -> bool:
        a = (app or "").lower()
        return any(m in a for m in self.cfg.meeting_apps) if a else False

    def update(self, now: datetime, app: str | None, heads: dict[Path, float]) -> None:
        if app and app != self.app:
            stayed = now - self.since if self.since else timedelta(0)
            if self.app and (stayed >= timedelta(minutes=self.cfg.switch_after) or self.is_meeting(self.app)):
                self.switched_at = now
            self.app, self.since = app, now
        for repo, mtime in heads.items():
            if repo in self.heads and mtime > self.heads[repo]:
                self.commit_at = now
            self.heads[repo] = mtime

    @property
    def in_meeting(self) -> bool:
        return self.is_meeting(self.app)

    def recent_break(self, now: datetime) -> str | None:
        """Which signal says now is a break, if any (in the last 2 minutes)."""
        recent = timedelta(minutes=2)
        if self.commit_at and now - self.commit_at <= recent:
            return "commit"
        if self.switched_at and now - self.switched_at <= recent:
            return "app switch"
        return None


def repo_heads(cfg: Config) -> dict[Path, float]:
    """mtime of .git/logs/HEAD for each watched repo (it changes on commit)."""
    out = {}
    for repo in cfg.watch_repos:
        try:
            out[repo] = (repo / ".git" / "logs" / "HEAD").stat().st_mtime
        except OSError:
            pass
    return out


def ready_to_ask(cfg: Config, item: dict, now: datetime, idle: float | None,
                 signals: BreakSignals | None = None) -> bool:
    """Should a due prompt pop up now?

    - Any prompt waits while a meeting app is in front, up to just before it
      would go stale.
    - Prompts from an `on_break` window wait for a natural break: no keyboard
      or mouse input for break_idle seconds, an app switch after a long
      stretch, or a commit in a watched repo. They give up waiting after
      break_wait minutes, and fire at once when idle time can't be read."""
    waited = now - datetime.fromisoformat(item["at"])
    if signals and signals.in_meeting and waited < timedelta(minutes=cfg.stale_after - 1):
        return False
    if not item.get("on_break") or idle is None:
        return True
    if idle >= cfg.break_idle or (signals and signals.recent_break(now)):
        return True
    return waited >= timedelta(minutes=cfg.break_wait)


def next_checkin(schedule: list[dict], now: datetime, paused_until: str | None = None) -> str:
    """One line for the status strip: what's next and when."""
    if paused_until and now < datetime.fromisoformat(paused_until):
        until = datetime.fromisoformat(paused_until)
        return f"Paused until {until:%H:%M}" if until.date() == now.date() else "Paused for today"
    if any(s["status"] == "asking" for s in schedule):
        return "Asking now"
    pending = [s for s in schedule if s["status"] == "pending"]
    if not pending:
        return "No more check-ins today" if schedule else "No check-ins today"
    nxt = min(pending, key=lambda s: s["at"])
    at = datetime.fromisoformat(nxt["at"])
    when = "due now" if at <= now else f"~{at:%H:%M}"
    extra = " \u00b7 at a break" if nxt.get("on_break") else ""
    return f"Next: {KIND_LABEL[nxt['kind']]} {when}{extra}"


COMMANDS = ("ask_now", "mind", "summary", "tasks", "pause60", "resume", "done")


def send_command(path: Path, cmd: str) -> None:
    """Used by tray.py: ask the running app to do something."""
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"cmd": cmd, "at": datetime.now().isoformat(timespec="seconds")}) + "\n")


def take_commands(path: Path, now: datetime, max_age: int = 120) -> list[str]:
    """Read and clear pending commands. Old ones (the app wasn't running)
    are dropped rather than acted on late."""
    if not path.exists() or path.stat().st_size == 0:
        return []
    work = path.with_suffix(".taking")
    try:
        path.replace(work)          # new clicks go to a fresh file meanwhile
        lines = work.read_text(encoding="utf-8").splitlines()
        work.unlink()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            c = json.loads(line)
        except ValueError:
            continue
        if c.get("cmd") in COMMANDS and (now - datetime.fromisoformat(c["at"])).total_seconds() <= max_age:
            out.append(c["cmd"])
    return out


def cancel_rest_of_day(schedule: list[dict]) -> None:
    for s in schedule:
        if s["status"] == "pending":
            s["status"] = "cancelled"


def default_park_time(cfg: Config, now: datetime) -> datetime:
    """now + park_minutes, rounded to the quarter hour, kept inside the work
    day; after hours it rolls to tomorrow morning."""
    t = now + timedelta(minutes=cfg.park_minutes)
    t = t.replace(second=0, microsecond=0) + timedelta(minutes=(15 - t.minute % 15) % 15)
    latest = datetime.combine(now.date(), cfg.day_end) - timedelta(minutes=15)
    morning = datetime.combine(now.date(), cfg.day_start) + timedelta(minutes=30)
    if t < morning:
        t = morning
    elif t > latest:
        t = latest if latest - now >= timedelta(minutes=30) else \
            datetime.combine(now.date() + timedelta(days=1), cfg.day_start) + timedelta(minutes=30)
    return t


def parse_clock(text: str, now: datetime) -> datetime | None:
    """'16:00', '4pm', '9:30am', 'tomorrow 9:30' -> next datetime at that time."""
    s = text.strip().lower()
    tomorrow = s.startswith("tomorrow")
    s = s.removeprefix("tomorrow").strip()
    m = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?\s*(am|pm)?", s)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if m.group(3) == "pm" and h < 12:
        h += 12
    if m.group(3) == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return None
    t = datetime.combine(now.date(), time(h, mi))
    if tomorrow or t <= now:
        t += timedelta(days=1)
    return t


# ---------------------------------------------------------------------------
# State (today's schedule, recently used questions, pause, last outcome)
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
        new_day = self.data.get("date") != now.date().isoformat()
        # Also retry a day with nothing scheduled: the config may have changed
        # since (e.g. weekend prompts switched on).
        if new_day or not self.data.get("schedule"):
            share = ease_off_share(self.cfg, load_history(self.cfg), now.date())
            schedule = build_schedule(self.cfg, now.date(), random.Random(), share)
            if new_day or schedule:
                if new_day:
                    self.data.pop("claude", None)  # yesterday's Claude session and question
                    self.data["last_status"] = None
                self.data["date"] = now.date().isoformat()
                self.data["schedule"] = schedule
                self.data["eased_off"] = share
                self.save()
        return self.data.setdefault("schedule", [])

    def paused(self, now: datetime) -> bool:
        until = self.data.get("paused_until")
        return bool(until) and now < datetime.fromisoformat(until)

    def remember(self, template: str) -> None:
        self.data["recent"] = (self.data["recent"] + [template])[-15:]
        self.save()

    def returning(self) -> bool:
        return self.data.get("last_status") in ("skipped", "missed")

    def set_last(self, status: str) -> None:
        self.data["last_status"] = status
        self.save()


# ---------------------------------------------------------------------------
# History: one line per scheduled prompt outcome, for easing off and stats
# ---------------------------------------------------------------------------

def log_event(cfg: Config, when: datetime, kind: str, status: str, writer: str = "template",
              has_when: bool | None = None) -> None:
    rec = {"at": when.isoformat(timespec="minutes"), "kind": kind, "mode": cfg.mode,
           "status": status, "writer": writer}
    if has_when is not None:
        rec["has_when"] = has_when
    with cfg.history_file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


def load_history(cfg: Config) -> list[dict]:
    if not cfg.history_file.exists():
        return []
    out = []
    for line in cfg.history_file.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def friction(history: list[dict], mode: str, today: date, days: int = 7) -> float | None:
    """How much the prompts are being pushed away lately: (skips + misses +
    half of snoozes) / prompts, over the last `days` days of this mode before
    today. None when there are too few prompts to tell."""
    start = (today - timedelta(days=days)).isoformat()
    recent = [h for h in history if start <= h["at"][:10] < today.isoformat() and h.get("mode", "work") == mode]
    prompts_seen = [h for h in recent if h["status"] != "snoozed"]
    if len(prompts_seen) < 8:
        return None
    bad = sum(h["status"] in ("skipped", "missed") for h in prompts_seen)
    bad += 0.5 * sum(h["status"] == "snoozed" for h in recent)
    return min(1.0, bad / len(prompts_seen))


def ease_off_share(cfg: Config, history: list[dict], today: date) -> float:
    """Share of non-anchor prompts to leave out today: none normally, a third
    when friction passes ease_off_at, half when it's well past it."""
    if not cfg.ease_off:
        return 0.0
    f = friction(history, cfg.for_day(today).mode, today)
    if f is None or f < cfg.ease_off_at:
        return 0.0
    return 0.5 if f >= cfg.ease_off_at + 0.2 else 1 / 3


def stats(cfg: Config, today: date, days: int = 14) -> str:
    """A small report: how prompts went, by mode and by who wrote them."""
    start = (today - timedelta(days=days - 1)).isoformat()
    hist = [h for h in load_history(cfg) if start <= h["at"][:10] <= today.isoformat()]
    if not hist:
        return f"No prompts recorded in the last {days} days yet."
    lines = [f"Last {days} days ({len(hist)} events)\n",
             f"{'':18}{'prompts':>8}{'answered':>10}{'skipped':>9}{'missed':>8}{'snoozes':>9}{'plan+when':>11}"]

    def row(label: str, hs: list[dict]) -> None:
        seen = [h for h in hs if h["status"] != "snoozed"]
        if not seen and not hs:
            return
        n = len(seen) or 1
        pct = lambda s: f"{100 * sum(h['status'] == s for h in seen) / n:.0f}%"
        plans = [h["has_when"] for h in seen if "has_when" in h]
        when = f"{100 * sum(plans) / len(plans):.0f}% of {len(plans)}" if plans else "-"
        lines.append(f"{label:18}{len(seen):>8}{pct('answered'):>10}{pct('skipped'):>9}{pct('missed'):>8}"
                     f"{sum(h['status'] == 'snoozed' for h in hs):>9}{when:>11}")

    row("all", hist)
    for mode in ("work", "weekend"):
        row(f"  {mode}", [h for h in hist if h.get("mode", "work") == mode])
    for writer in ("template", "claude"):
        row(f"  by {writer}", [h for h in hist if h.get("writer") == writer and h["status"] != "missed"])
    f = friction(load_history(cfg), cfg.for_day(today).mode, today + timedelta(days=1))
    if f is not None:
        lines.append(f"\nFriction (last 7 days, {cfg.for_day(today).mode}): {f:.0%}; "
                     f"easing off starts at {cfg.ease_off_at:.0%}" + ("" if cfg.ease_off else " (switched off)"))
    return "\n".join(lines)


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


def append_entry(cfg: Config, when: datetime, kind: str,
                 pairs: list[tuple[str, str]], notes: list[str] | None = None) -> Path:
    """One entry: a question/answer pair, plus any follow-ups and notes."""
    path = week_file(cfg, when.date())
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.exists() else week_heading(when.date()) + "\n"
    if day_heading(when.date()) not in text:
        text = text.rstrip("\n") + f"\n\n{day_heading(when.date())}\n"
    body = []
    for question, answer in pairs:
        body.append(f"> **{cfg.boss}:** {question}\n\n{answer.strip() or '_(skipped)_'}")
    for note in notes or []:
        body.append(f"_{note}_")
    text = text.rstrip("\n") + f"\n\n### {when:%H:%M} · {kind}\n" + "\n\n".join(body) + "\n"
    path.write_text(text, encoding="utf-8")
    return path


def day_section(cfg: Config, d: date) -> str:
    """The journal text under one day's heading ("" if none)."""
    path = week_file(cfg, d)
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8")
    start = text.find(day_heading(d))
    if start < 0:
        return ""
    section = text[start + len(day_heading(d)):]
    nxt = section.find("\n## ")
    return section if nxt < 0 else section[:nxt]


def day_answers(cfg: Config, d: date) -> list[tuple[str, str, str]]:
    """[(time, kind, first answer), ...] for that day, oldest first, skips excluded."""
    section = day_section(cfg, d)
    if not section:
        return []
    out = []
    parts = ENTRY_RE.split(section)
    # parts = [preamble, time, kind, body, time, kind, body, ...]
    for i in range(1, len(parts) - 2, 3):
        at, kind, body = parts[i], parts[i + 1], parts[i + 2]
        # first answer = the lines between the first question and the next one
        chunks = re.split(r"^> .*$", body.strip(), flags=re.M)
        answer = chunks[1].strip() if len(chunks) > 1 else ""
        answer = "\n".join(l for l in answer.splitlines() if not l.startswith("_")).strip()
        if answer and answer != "_(skipped)_":
            out.append((at, kind, answer))
    return out


def todays_answers(cfg: Config, d: date) -> list[tuple[str, str]]:
    """[(kind, first answer), ...] for that day, oldest first, skips excluded."""
    return [(kind, answer) for _at, kind, answer in day_answers(cfg, d)]


def current_summary(cfg: Config, doubts: Doubts | None, d: date) -> str:
    """What the "Show summary" menu item shows: today first (the plan, then
    each answer with its time), then the week so far (week_summary)."""
    answers = day_answers(cfg, d)
    lines = [f"Today, {DAY_ABBR[d.weekday()]} {d.day} {d:%b}:"]
    plan = next((a for _t, k, a in answers if k == "start"), None)
    if plan:
        lines.append(f"\u2022 Plan: {snippet(plan, 160)}")
    for at, kind, answer in answers:
        if kind != "start":
            lines.append(f"\u2022 {at} {KIND_LABEL.get(kind, kind)}: {snippet(answer, 120)}")
    if len(lines) == 1:
        lines.append("\u2022 Nothing answered yet today.")
    return "\n".join(lines) + "\n\n" + week_summary(cfg, doubts, d)


NOTE_RE = re.compile(r"^_(Ticked off|Added tasks?|Reality check): (.+)_$", re.M)


def week_summary(cfg: Config, doubts: Doubts | None, d: date) -> str:
    """The week so far, read back: plans, what got ticked off, how the
    check-ins went, and what happened to the week's worries. Only days of
    the same mode as d (work days, or weekend days)."""
    monday = d - timedelta(days=d.weekday())
    days = [monday + timedelta(days=i) for i in range((d - monday).days + 1)]
    days = [x for x in days if DAY_ABBR[x.weekday()] in cfg.weekdays]
    plans, ticked, added = [], [], 0
    for day in days:
        start = next((a for k, a in todays_answers(cfg, day) if k == "start"), None)
        if start:
            plans.append(f"{DAY_ABBR[day.weekday()]}: {snippet(start, 70)}")
        for kind, text in NOTE_RE.findall(day_section(cfg, day)):
            if kind == "Ticked off":
                ticked.append(text)
            elif kind.startswith("Added task"):
                added += text.count("\u201c")
    lines = [f"Your {'weekend' if cfg.mode == 'weekend' else 'week'} so far:"]
    hist = [h for h in load_history(cfg) if monday.isoformat() <= h["at"][:10] <= d.isoformat()
            and h.get("mode", "work") == cfg.mode and h["status"] != "snoozed"]
    if hist:
        answered = sum(h["status"] == "answered" for h in hist)
        lines.append(f"\u2022 {answered} of {len(hist)} check-ins answered")
    if plans:
        lines.append("\u2022 Plans: " + "; ".join(plans))
    if ticked:
        lines.append(f"\u2022 Ticked off ({len(ticked)}): " + ", ".join(ticked[:6]) + (" \u2026" if len(ticked) > 6 else ""))
    if added:
        lines.append(f"\u2022 {added} task{'s' if added != 1 else ''} added")
    if doubts:
        week = [x for x in doubts.items if x["created"][:10] >= monday.isoformat()]
        if week:
            # Only parked thoughts get closed (Sorted / Let it go); notes and
            # counts have nothing to close, so they aren't "unsorted".
            parked = [x for x in week if x["mode"] == "park"]
            checked = [x for x in week if x["happened"] is not None]
            bit = f"\u2022 {len(week)} thought{'s' if len(week) != 1 else ''} noted"
            if parked:
                settled = sum(x["status"] in ("done", "let go") for x in parked)
                bit += f"; {settled} of {len(parked)} parked sorted or let go"
            if checked:
                bit += f"; {sum(bool(x['happened']) for x in checked)} of {len(checked)} rated worries came true"
            lines.append(bit)
    if len(lines) == 1:
        lines.append("\u2022 Nothing in the journal yet.")
    return "\n".join(lines)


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


def _edit_task(cfg: Config, task: str, fn) -> bool:
    if not cfg.tasks_file.exists():
        return False
    lines = cfg.tasks_file.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        m = TASK_RE.match(line)
        if m and m.group(2) == " " and m.group(4).strip() == task:
            lines[i] = fn(m)
            cfg.tasks_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return True
    return False


def tick_task(cfg: Config, task: str) -> bool:
    return _edit_task(cfg, task, lambda m: f"{m.group(1)}x{m.group(3)}{m.group(4)}")


def rename_task(cfg: Config, task: str, new: str) -> bool:
    return _edit_task(cfg, task, lambda m: f"{m.group(1)} {m.group(3)}{new}")


def ensure_tasks_file(cfg: Config) -> None:
    """Create the task list (tasks.md, or personal.md at weekends) if it
    isn't there. It's personal data, so it isn't in git."""
    if cfg.tasks_file.exists():
        return
    title = "Personal tasks" if cfg.mode == "weekend" else "Tasks"
    cfg.tasks_file.write_text(
        f"# {title}\n\n"
        "Sam will ask about open items. Tick them yourself, or answer \"yes/done\" when asked.\n"
        "Start any line of an answer with + to add a task here.\n\n", encoding="utf-8")


def add_tasks(cfg: Config, items: list[str]) -> None:
    if not items:
        return
    ensure_tasks_file(cfg)
    existing = cfg.tasks_file.read_text(encoding="utf-8")
    existing = existing.rstrip("\n") + "\n" + "".join(f"- [ ] {t}\n" for t in items)
    cfg.tasks_file.write_text(existing, encoding="utf-8")


def update_tasks(cfg: Config, now: datetime, ticked: list[str], new: list[str]) -> list[str]:
    """Save edits from the "Show tasks" card: tick off, add, and note both in
    the journal in the usual form, so the week summary counts them.
    Returns the notes written ([] if nothing changed)."""
    notes = [f"Ticked off: {t}" for t in ticked if tick_task(cfg, t)]
    new = [t.strip() for t in new if t.strip()]
    if new:
        add_tasks(cfg, new)
        notes.append("Added task" + ("s" if len(new) > 1 else "") + ": "
                     + ", ".join(f"\u201c{t}\u201d" for t in new))
    if notes:
        append_entry(cfg, now, "tasks", [], notes)
    return notes


TASK_PREFIX_RE = re.compile(r"^\+?\s*(?:[-*\u2022]\s+)?(?:\[[ xX]?\]\s*)?")


def new_task_lines(cfg: Config, text: str, ticked: list[str] = ()) -> list[str]:
    """Tasks typed into the "Show tasks" box: one per line, with or without
    the leading + used in answers, reworded the same way ("need to call Jo"
    becomes "Call Jo"). List markup pasted from the file ("- [ ] ") is
    dropped. Lines already on the open list are left out, except tasks
    being ticked off in the same save, which can be carried forward."""
    gone = {t.lower() for t in ticked}
    have = {t.lower() for t in open_tasks(cfg)} - gone
    out = []
    for line in text.splitlines():
        item = TASK_PREFIX_RE.sub("", line.strip(), count=1).strip()
        if not item:
            continue
        clean, _still_neg = prompts.positive(item)
        if clean.lower() not in have:
            have.add(clean.lower())
            out.append(clean)
    return out


def open_file(path: Path) -> bool:
    """Open a file in the default app for it (your editor for .md)."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        elif sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True
    except OSError:
        return False


DONE_RE = re.compile(r"^\s*(y|yes|yep|yeah|yup|done|finished|complete|completed|shipped|landed|it did)\b", re.I)
NO_RE = re.compile(r"^\s*(n|no|nope|nah|not really|didn'?t|it didn'?t|never)\b", re.I)
NOTHING_RE = re.compile(r"^\s*(no|nope|nah|nothing|none|not really|all good|nothing much|n/?a)\W*$", re.I)


def marked_lines(answer: str, mark: str) -> list[str]:
    """Lines starting with '+' (new task) or '?' (a nagging thought)."""
    out = []
    for line in answer.splitlines():
        s = line.strip()
        if s.startswith(mark) and s[1:].strip():
            out.append(s[1:].strip())
    return out


def plain_text(answer: str) -> str:
    return "\n".join(l for l in answer.splitlines() if not l.strip()[:1] in ("+", "?")).strip()


# ---------------------------------------------------------------------------
# Context for the prompt composer
# ---------------------------------------------------------------------------

def snippet(text: str, limit: int = 60) -> str:
    first = re.split(r"(?<=[.!?])\s|\n", text.strip(), maxsplit=1)[0].strip().rstrip(".!")
    if len(first) > limit:
        first = first[:limit].rsplit(" ", 1)[0].rstrip(",;:-") + "\u2026"
    return f"\u201c{first}\u201d"


def build_context(cfg: Config, now: datetime, rng: random.Random,
                  doubts: Doubts | None = None, returning: bool = False) -> tuple[dict, dict]:
    """Returns (ctx for the templates, meta: which task/doubt was offered)."""
    latest = {}
    for kind, ans in todays_answers(cfg, now.date()):
        latest[kind] = ans
    tasks = open_tasks(cfg)
    negative = [t for t in tasks if prompts.positive(t)[1]]
    task = rng.choice(tasks) if tasks else None
    neg_task = rng.choice(negative) if negative else None
    mins_left = int((datetime.combine(now.date(), cfg.day_end) - now).total_seconds() // 60)
    mins_left = max(5, round(mins_left / 5) * 5)
    rated = doubts.rated_to_check() if doubts else []
    rated_d = rng.choice(rated) if rated else None
    top = doubts.most_counted() if doubts else None
    ctx = {
        "name": cfg.name, "boss": cfg.boss, "stakeholder": cfg.stakeholder, "project": cfg.project,
        "day": f"{now:%A}", "mins_left": mins_left, "returning": returning, "mode": cfg.mode,
        "plan": snippet(latest["start"]) if "start" in latest else None,
        "doing": snippet(latest["checkin"]) if "checkin" in latest else None,
        "later": snippet(latest["later"]) if "later" in latest else None,
        "task": f"\u201c{task}\u201d" if task else None,
        "neg_task": f"\u201c{neg_task}\u201d" if neg_task else None,
        "rated_doubt": snippet(rated_d["text"]) if rated_d else None,
        "likely": rated_d["likely"] if rated_d else None,
        "top_doubt": snippet(top["text"]) if top else None,
        "top_count": top["count"] if top else None,
    }
    meta = {"task": task, "neg_task": neg_task,
            "rated_doubt": rated_d["id"] if rated_d else None,
            "top_doubt": top["id"] if top else None}
    return ctx, meta


# ---------------------------------------------------------------------------
# What to do with an answer (no UI here, so it can be tested)
# ---------------------------------------------------------------------------

@dataclass
class Outcome:
    followups: list[str] = field(default_factory=list)   # prompts.FOLLOWUPS keys
    rewords: list[str] = field(default_factory=list)     # tasks to reword positively
    thoughts: list[str] = field(default_factory=list)    # nagging thoughts to handle
    notes: list[str] = field(default_factory=list)       # lines for the journal
    suggested: list[str] = field(default_factory=list)   # tasks Claude spotted, to offer


JUDGED_KINDS = ("start", "later", "progress", "wrapup", "checkin")


def process_answer(cfg: Config, doubts: Doubts, kind: str, template: str, meta: dict,
                   answer: str, judged: dict | None = None) -> Outcome:
    """judged: Claude's reading of the answer (claude_writer.judge), used
    instead of the regex heuristics for the follow-up decision when given."""
    out = Outcome()
    fields = prompts.fields_in(template)
    main = plain_text(answer)

    if "task" in fields and meta.get("task") and DONE_RE.match(main):
        if tick_task(cfg, meta["task"]):
            out.notes.append(f"Ticked off: {meta['task']}")

    if "neg_task" in fields and meta.get("neg_task") and main and not NOTHING_RE.match(main):
        new, still_neg = prompts.positive(main.splitlines()[0])
        if rename_task(cfg, meta["neg_task"], new):
            out.notes.append(f"Reworded task: \u201c{meta['neg_task']}\u201d \u2192 \u201c{new}\u201d")
            if still_neg:
                out.rewords.append(new)

    if "rated_doubt" in fields and meta.get("rated_doubt") and main:
        happened = True if DONE_RE.match(main) else False if NO_RE.match(main) else None
        doubts.settle(meta["rated_doubt"], "checked", main, happened)
        label = {True: "it happened", False: "it didn't happen", None: "checked"}[happened]
        out.notes.append(f"Reality check: {label}")

    # "+ thing" lines become tasks, reworded to drop "need to / don't forget to".
    new_tasks = []
    for item in marked_lines(answer, "+"):
        clean, still_neg = prompts.positive(item)
        new_tasks.append(clean)
        if still_neg:
            out.rewords.append(clean)
    if new_tasks:
        add_tasks(cfg, new_tasks)
        out.notes.append("Added task" + ("s" if len(new_tasks) > 1 else "") + ": "
                         + ", ".join(f"\u201c{t}\u201d" for t in new_tasks))

    # "? thing" lines, or the answer to an on-your-mind question, are thoughts.
    out.thoughts = marked_lines(answer, "?")
    if kind == "mind" and "top_doubt" not in fields and main and not NOTHING_RE.match(main):
        out.thoughts.insert(0, main)

    # One round of follow-ups, at most.
    no_when = judged["needs_when"] if judged else prompts.lacks_when(main)
    not_done = judged["not_done"] if judged else bool(main) and prompts.sounds_not_done(main)
    if kind in ("start", "later") and "neg_task" not in fields and main and no_when:
        out.followups.append("when")
    elif kind in ("progress", "wrapup", "checkin") and main and not_done:
        out.followups += ["obstacle", "ifthen"]

    # Tasks Claude spotted in the free text: offered, never added silently.
    if judged:
        have = {t.lower() for t in open_tasks(cfg)} | {t.lower() for t in new_tasks}
        for t in judged.get("tasks", [])[:3]:
            clean, _neg = prompts.positive(str(t))
            if clean and clean.lower() not in have:
                out.suggested.append(clean)
                have.add(clean.lower())
    return out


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
    sub.add_parser("mind")
    sub.add_parser("schedule")
    sub.add_parser("week")
    st = sub.add_parser("stats"); st.add_argument("days", nargs="?", type=int, default=14)
    p = sub.add_parser("preview"); p.add_argument("kind", nargs="?", choices=KINDS)
    p.add_argument("-n", type=int, default=6)
    pa = sub.add_parser("pause"); pa.add_argument("duration", nargs="?", default="today")
    sub.add_parser("resume")
    c = sub.add_parser("claude"); c.add_argument("kind", nargs="?", choices=KINDS, default="checkin")
    args = ap.parse_args(argv)

    now = datetime.now()
    cfg = Config.load(args.config).for_day(now.date())
    state = State(cfg)
    doubts = Doubts(cfg.doubts_file)

    if args.cmd == "schedule":
        sched = state.today(now)
        if not sched:
            print("No check-ins today (not a working day in config).")
        for s in sched:
            note = "  (at a break)" if s.get("on_break") and s["status"] == "pending" else ""
            print(f"{s['at'][11:]}  {KIND_LABEL[s['kind']]:<13} {s['status']}{note}")
        for d in doubts.open():
            if d["mode"] == "park" and not d["park_fired"] and d["park_until"]:
                print(f"{d['park_until'][11:]}  parked        {snippet(d['text'], 40)}")
        if state.data.get("eased_off"):
            print(f"\nEasing off: about {state.data['eased_off']:.0%} of the mid-day prompts left out today, "
                  "because lots were skipped or snoozed lately.")
        if state.paused(now):
            print(f"\nPaused until {state.data['paused_until'][11:16]}")
    elif args.cmd == "week":
        print(week_summary(cfg, doubts, now.date()))
    elif args.cmd == "stats":
        print(stats(cfg, now.date(), args.days))
    elif args.cmd == "preview":
        rng = random.Random()
        recent: list[str] = []
        for kind in [args.kind] if args.kind else KINDS:
            print(f"\n[{kind}]")
            for _ in range(args.n):
                ctx, _meta = build_context(cfg, now, rng, doubts)
                msg, tpl = prompts.compose(kind, ctx, rng, recent)
                recent = (recent + [tpl])[-8:]
                print(" -", msg)
    elif args.cmd == "pause":
        until = parse_duration(args.duration, now)
        state.data["paused_until"] = until.isoformat(timespec="minutes")
        state.save()
        print(f"Paused until {until:%a %H:%M}.")
    elif args.cmd == "claude":
        from claude_writer import ClaudeSettings, ClaudeWriter
        s = ClaudeSettings.from_raw(cfg.claude)
        if not s.enabled:
            print("Note: [claude] enabled = false in config.toml, so the app won't use Claude yet.\n")
        print(ClaudeWriter(cfg, state, s, doubts).try_now(args.kind, now))
        err = state.data.get("claude", {}).get("last_error")
        if err:
            print(f"\nLast background error: {err}")
    elif args.cmd == "resume":
        state.data.pop("paused_until", None)
        state.save()
        print("Resumed.")
    else:
        from ui import App  # tkinter is only needed for the popup commands
        ensure_tasks_file(cfg)
        app = App(cfg, state, doubts)
        if args.cmd == "ask":
            app.ask(args.kind, on_close=lambda _s: app.root.quit())
            app.root.mainloop()
        elif args.cmd == "mind":
            app.mind(on_close=lambda _s: app.root.quit())
            app.root.mainloop()
        else:
            app.run()


if __name__ == "__main__":
    main()
