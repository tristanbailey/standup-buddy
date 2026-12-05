"""Optional: Claude writes Sam's next question, through the Claude Code CLI.

Right after you answer a prompt (or when the day starts), the app runs
`claude -p` in the background to write the question for the next scheduled
prompt, and keeps it in the state file. When that prompt fires the question
is already there, so the popup never waits on Claude. Anything that goes
wrong (no `claude` on PATH, logged out, slow, an answer that breaks the
rules) means the usual template is used instead.

One Claude conversation per day: the first call starts a session with the
week so far, and later calls resume it with only what's new in the journal.

The CLI runs in its own folder (.sam-claude/) with no tools, no MCP servers,
no slash commands and no settings files, so it's a plain writer that can't
touch anything, and Sam's sessions stay out of your normal Claude Code history.
"""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import buddy
import prompts
from buddy import Config, State

KIND_HINTS = {
    "start": "first thing in the day: what's the plan, when will they start, what's the first step",
    "checkin": "mid-session pulse: what are they working on right now",
    "later": "what's next later today, and when will they get to it",
    "progress": "is the thing they planned done yet, or how far along is it",
    "wrapup": "the day is nearly over: what's left, and what will they finish before stopping",
    "review": "end of day: what did they achieve, what worked, what would they do differently",
    "mind": "not about the work: what's taking up space in their head right now",
    "weekly": "end of the week: a summary of their week is shown above your question; ask them to reflect "
              "on what went well, what to change, and set up one thing (with a when) for next week",
}
# Offered items Claude may ask about; the key is what process_answer() acts on.
OFFER_KEYS = ("task", "neg_task", "rated_doubt", "top_doubt")
DOUBT_KEYS = ("rated_doubt", "top_doubt")
CONTROLLING_RE = re.compile(r"\b(should|must|have to|has to|need to|needs to|ought to)\b", re.I)
FAIL_COOLDOWN = timedelta(minutes=10)


JUDGE_SYSTEM = """You read one reply to a short check-in from a colleague and fill in three fields. \
Be conservative: when unsure, say false or give no tasks.
- needs_when: true only if the reply is a plan (what they'll do) and says nothing about when they'll start \
(no time, no "now", "next", "after lunch", "first thing", "once X is done" and so on).
- not_done: true if the reply says the thing asked about isn't finished, is stuck, slipped or is behind.
- tasks: concrete things they say they'll need to do later that aren't on their list already, as short \
imperative phrases ("Email Priya the draft"). At most 3. Empty if none, and never the thing they're doing now."""

JUDGE_SCHEMA = {"type": "object",
                "properties": {"needs_when": {"type": "boolean"}, "not_done": {"type": "boolean"},
                               "tasks": {"type": "array", "items": {"type": "string"}}},
                "required": ["needs_when", "not_done", "tasks"], "additionalProperties": False}


@dataclass
class ClaudeSettings:
    enabled: bool = False
    command: str = "claude"
    model: str = "sonnet"
    ab_split: float = 0.5        # share of prompts Claude writes; the rest use templates
    timeout: int = 90            # seconds before a call is given up
    share_doubts: bool = False   # send nagging thoughts (doubts.md) to Claude?
    judge: bool = True           # let Claude decide follow-ups and spot tasks in answers
    judge_wait: float = 8.0      # seconds to wait for that before using the regex rules

    @classmethod
    def from_raw(cls, raw: dict) -> "ClaudeSettings":
        return cls(enabled=bool(raw.get("enabled", False)), command=raw.get("command", "claude"),
                   model=raw.get("model", "sonnet"),
                   ab_split=min(1.0, max(0.0, float(raw.get("ab_split", 0.5)))),
                   timeout=int(raw.get("timeout_seconds", 90)),
                   share_doubts=bool(raw.get("share_doubts", False)),
                   judge=bool(raw.get("judge_followups", True)),
                   judge_wait=float(raw.get("judge_wait_seconds", 8)))


# ---------------------------------------------------------------------------
# Pure helpers (tested without calling Claude)
# ---------------------------------------------------------------------------

def system_prompt(cfg: Config) -> str:
    if cfg.mode == "weekend":
        who = cfg.name or "the person you check in on"
        intro = f"""You are {cfg.boss}, a friend of {who}. At the weekend a short check-in from you pops up \
on their screen a few times a day, about personal things: errands, jobs around the house, plans, people, \
and rest. Never bring up work, {cfg.project} or {cfg.stakeholder}. Rest and fun count as a day well spent, \
so keep it light and never push. Your job in this conversation is to write the next check-in each time \
you're asked.
"""
    else:
        who = cfg.name or "the person you work with"
        intro = f"""You are {cfg.boss}, a friendly colleague of {who}, working together on {cfg.project}. \
You report to {cfg.stakeholder}. A few times a day a short check-in from you pops up on their screen, \
and they type a reply. Your job in this conversation is to write the next check-in each time you're asked.
"""
    return intro + f"""
How to write it (these come from research on what actually helps people follow through):
- A brief opener (optional, under 15 words) and one short question (under 35 words). Plain, warm, \
conversational. No emoji, no exclamation-mark cheerleading.
- Supportive, never controlling: never write should, must, have to, need to or ought to. No guilt about \
skipped or missed check-ins; if they missed one, just welcome them back.
- Where it fits, ask for a *when* and a concrete *first step*.
- Early in the day point at what's already moving; late in the day point at what's left.
- Refer back to what they actually said, quoting a few of their words, when that helps. Never invent facts.
- Vary your wording, and don't repeat questions you've already asked in this conversation.
- Stick to the kind of check-in you're asked for.
- If your question is about one of the offered items, set "about" to that item's key; otherwise "none"."""


def schema(offers: dict) -> dict:
    keys = ["none"] + [k for k in OFFER_KEYS if offers.get(k)]
    return {"type": "object",
            "properties": {"opener": {"type": "string"}, "question": {"type": "string"},
                           "about": {"type": "string", "enum": keys}},
            "required": ["opener", "question", "about"], "additionalProperties": False}


def day_entries(cfg: Config, d, share_doubts: bool) -> list[str]:
    """Today's journal entries as raw markdown, oldest first."""
    path = buddy.week_file(cfg, d)
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    start = text.find(buddy.day_heading(d))
    if start < 0:
        return []
    section = text[start + len(buddy.day_heading(d)):]
    nxt = section.find("\n## ")
    section = section if nxt < 0 else section[:nxt]
    entries = ["### " + e.strip() for e in section.split("\n### ")[1:]]
    return [privacy_filter(e, share_doubts) for e in entries if keep_entry(e, share_doubts)]


def keep_entry(entry: str, share_doubts: bool) -> bool:
    if share_doubts:
        return True
    m = buddy.ENTRY_RE.search(entry if entry.startswith("### ") else "### " + entry)
    return not (m and m.group(2) in ("mind", "parked"))


def privacy_filter(text: str, share_doubts: bool) -> str:
    if share_doubts:
        return text
    return "\n".join(l for l in text.splitlines() if "On my mind:" not in l)


def earlier_this_week(cfg: Config, d, share_doubts: bool, limit: int = 6000) -> str:
    """Earlier days this week, only those of the same kind as today (work
    days for a work day, weekend days for a weekend day)."""
    path = buddy.week_file(cfg, d)
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8")
    cut = text.find(buddy.day_heading(d))
    before = (text if cut < 0 else text[:cut]).strip()
    days = before.split("\n## ")
    before = "\n## ".join([days[0]] + [day for day in days[1:] if day[:3] in cfg.weekdays])
    if not share_doubts:
        parts = before.split("\n### ")
        before = "\n### ".join([parts[0]] + [p for p in parts[1:] if keep_entry(p, False)])
        before = privacy_filter(before, False)
    return before[-limit:] if len(before) > limit else before


def build_prompt(cfg: Config, kind: str, at: datetime, ctx: dict, meta: dict, offers: dict,
                 new_entries: list[str], recap: str | None, tasks: list[str]) -> str:
    end = datetime.combine(at.date(), cfg.day_end)
    lines = [f"The next check-in pops up {at:%A} at about {at:%H:%M}, "
             f"{max(0, int((end - at).total_seconds() // 60))} minutes before the end of the day ({cfg.day_end:%H:%M}).",
             f"Kind: {kind} ({KIND_HINTS[kind]})."]
    if recap is not None:
        lines.append("\nEarlier this week, from their journal:\n" + (recap or "(nothing yet)"))
    if new_entries:
        head = "Today's journal so far:" if recap is not None else "New in the journal since your last check-in:"
        lines.append(f"\n{head}\n" + "\n\n".join(new_entries))
    else:
        lines.append("\nNothing new in the journal today yet." if recap is not None
                     else "\nNothing new in the journal since your last check-in.")
    if tasks:
        lines.append("\nOpen tasks:\n" + "\n".join(f"- {t}" for t in tasks[:12]))
    if any(offers.values()):
        lines.append("\nItems you could ask about (key: item):")
        for k, v in offers.items():
            if v:
                lines.append(f"- {k}: {v}")
    if ctx.get("returning"):
        lines.append("\nThey skipped or missed the last check-in.")
    lines.append(f"\nWrite the {kind} check-in.")
    return "\n".join(lines)


def offers_from(ctx: dict, meta: dict, share_doubts: bool) -> dict:
    out = {}
    for k in OFFER_KEYS:
        if not meta.get(k) or (k in DOUBT_KEYS and not share_doubts):
            continue
        val = ctx.get(k)
        if k == "neg_task":
            val = f"{val} (written as something to avoid; ask what they'll do instead)"
        if k == "rated_doubt":
            val = f"{val} (a worry they rated {ctx.get('likely')}/10 likely; ask whether it happened)"
        if k == "top_doubt":
            val = f"{val} (a thought that's come back {ctx.get('top_count')} times)"
        out[k] = val
    return out


def build_command(s: ClaudeSettings, cfg: Config, session: str, new_session: bool,
                  prompt: str, offers: dict, persist: bool = True) -> list[str]:
    cmd = [s.command, "-p", prompt,
           "--session-id" if new_session else "--resume", session,
           "--output-format", "json", "--model", s.model,
           "--tools", "", "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
           "--system-prompt", system_prompt(cfg),
           "--json-schema", json.dumps(schema(offers))]
    if not persist:
        cmd.append("--no-session-persistence")
    return cmd


def parse_output(stdout: str) -> tuple[dict | None, str]:
    """(structured reply, error). Reads `claude -p --output-format json`."""
    try:
        d = json.loads(stdout)
    except ValueError:
        return None, "output wasn't JSON"
    if d.get("is_error") or d.get("subtype") != "success":
        return None, f"claude reported an error: {str(d.get('result'))[:200]}"
    out = d.get("structured_output")
    if not isinstance(out, dict):
        try:
            out = json.loads(d.get("result") or "")
        except ValueError:
            return None, "no structured output"
    return out, ""


def check_reply(reply: dict, offers: dict) -> tuple[dict | None, str]:
    """Apply Sam's rules. Returns (prepared question, why rejected)."""
    opener = " ".join(str(reply.get("opener") or "").split()).replace("{", "").replace("}", "")
    question = " ".join(str(reply.get("question") or "").split()).replace("{", "").replace("}", "")
    about = reply.get("about") if reply.get("about") in offers else "none"
    if not question:
        return None, "empty question"
    if len(question) > 240 or len(opener) > 120:
        return None, "too long"
    if not 1 <= question.count("?") <= 2:
        return None, "not one question"
    if CONTROLLING_RE.search(opener + " " + question):
        return None, "controlling wording"
    message = f"{opener} {question}".strip()
    # The template tells process_answer() which offered item was asked about.
    template = "claude:" + ("{" + about + "}" if about != "none" else "") + " " + question
    return {"message": message, "template": template, "about": about}, ""


def judge_command(s: ClaudeSettings, kind: str, question: str, answer: str, tasks: list[str]) -> list[str]:
    """One-off call (not part of the day's conversation, not saved)."""
    prompt = (f"Kind of check-in: {kind} ({KIND_HINTS[kind]})\nQuestion: {question}\nReply: {answer}\n"
              "Already on their list:\n" + ("\n".join(f"- {t}" for t in tasks[:20]) or "(nothing)"))
    return [s.command, "-p", prompt, "--no-session-persistence",
            "--output-format", "json", "--model", s.model,
            "--tools", "", "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
            "--system-prompt", JUDGE_SYSTEM, "--json-schema", json.dumps(JUDGE_SCHEMA)]


def parse_judgement(stdout: str) -> dict | None:
    reply, _why = parse_output(stdout)
    if not reply or not isinstance(reply.get("needs_when"), bool) or not isinstance(reply.get("not_done"), bool):
        return None
    tasks = [str(t).strip() for t in reply.get("tasks") or [] if str(t).strip()]
    return {"needs_when": reply["needs_when"], "not_done": reply["not_done"],
            "tasks": [t for t in tasks if len(t) <= 120][:3]}


class Judge:
    """A background `claude -p` reading one answer; poll() until done."""

    def __init__(self, s: ClaudeSettings, cwd, kind: str, question: str, answer: str, tasks: list[str]):
        self.started = datetime.now()
        self.wait = s.judge_wait
        cwd.mkdir(exist_ok=True)
        try:
            self.proc = subprocess.Popen(judge_command(s, kind, question, answer, tasks), cwd=cwd,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        except OSError:
            self.proc = None

    def poll(self) -> tuple[bool, dict | None]:
        """(finished, judgement). Gives up (None) after judge_wait seconds."""
        if self.proc is None:
            return True, None
        if self.proc.poll() is None:
            if (datetime.now() - self.started).total_seconds() < self.wait:
                return False, None
            self.proc.kill()
            self.proc.communicate()
            return True, None
        out, _err = self.proc.communicate()
        return True, parse_judgement(out) if self.proc.returncode == 0 else None


# ---------------------------------------------------------------------------
# The background writer, driven from the Tk tick loop
# ---------------------------------------------------------------------------

class ClaudeWriter:
    def __init__(self, cfg: Config, state: State, settings: ClaudeSettings, doubts=None):
        self.cfg, self.state, self.s, self.doubts = cfg, state, settings, doubts
        self.proc: subprocess.Popen | None = None
        self.job: dict = {}
        self.dir = cfg.state_file.parent / ".sam-claude"

    @property
    def data(self) -> dict:
        return self.state.data.setdefault("claude", {})

    def available(self) -> bool:
        return self.s.enabled and shutil.which(self.s.command) is not None

    def judge(self, kind: str, question: str, answer: str) -> Judge | None:
        """Start Claude reading an answer, if that's switched on."""
        if not (self.available() and self.s.judge and kind in buddy.JUDGED_KINDS and answer.strip()):
            return None
        return Judge(self.s, self.dir, kind, question, answer, buddy.open_tasks(self.cfg))

    # -- called every tick ----------------------------------------------------
    def ensure(self, schedule: list[dict], now: datetime) -> None:
        if not self.available():
            return
        if self.proc is not None:
            self._poll(now)
            return
        idx = next((i for i, s in enumerate(schedule) if s["status"] == "pending"), None)
        if idx is None:
            return
        item = schedule[idx]
        if "writer" not in item:
            item["writer"] = "claude" if random.random() < self.s.ab_split else "template"
            self.state.save()
        if item["writer"] != "claude" or self._valid(idx, item):
            return
        failed = self.data.get("failed_at")
        if failed and now - datetime.fromisoformat(failed) < FAIL_COOLDOWN:
            return
        self._start(idx, item, now)

    def take(self, schedule: list[dict], item: dict) -> dict | None:
        """The prepared question for this item, if it's still current."""
        idx = schedule.index(item)
        if not self.available() or not self._valid(idx, item):
            return None
        return self.data.pop("prepared")

    def _valid(self, idx: int, item: dict) -> bool:
        p = self.data.get("prepared")
        if not p or p.get("index") != idx or p.get("kind") != item["kind"] \
                or p.get("date") != self.state.data.get("date"):
            return False
        last = self.state.data.get("last_answer_at")
        return not last or p["made_at"] >= last

    # -- one call ------------------------------------------------------------------
    def _request(self, kind: str, at: datetime, now: datetime, new_session: bool, sent: int):
        rng = random.Random()
        ctx, meta = buddy.build_context(self.cfg, at, rng, self.doubts, self.state.returning())
        offers = offers_from(ctx, meta, self.s.share_doubts)
        entries = day_entries(self.cfg, now.date(), self.s.share_doubts)
        recap = earlier_this_week(self.cfg, now.date(), self.s.share_doubts) if new_session else None
        prompt = build_prompt(self.cfg, kind, at, ctx, meta, offers,
                              entries if new_session else entries[sent:], recap, buddy.open_tasks(self.cfg))
        return prompt, offers, meta, len(entries)

    def _start(self, idx: int, item: dict, now: datetime) -> None:
        d = self.data
        today = now.date().isoformat()
        new_session = d.get("date") != today or not d.get("session")
        if new_session:
            d.update(date=today, session=str(uuid.uuid4()), sent=0)
        at = max(datetime.fromisoformat(item["at"]), now)
        prompt, offers, meta, count = self._request(item["kind"], at, now, new_session, d.get("sent", 0))
        cmd = build_command(self.s, self.cfg, d["session"], new_session, prompt, offers)
        self.dir.mkdir(exist_ok=True)
        try:
            self.proc = subprocess.Popen(cmd, cwd=self.dir, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True)
        except OSError as e:
            self._fail(now, f"couldn't start claude: {e}", new_session)
            return
        self.job = dict(index=idx, kind=item["kind"], started=now, offers=offers, meta=meta,
                        count=count, new_session=new_session, asked_at=now.isoformat(timespec="seconds"))
        self.state.save()

    def _poll(self, now: datetime) -> None:
        job = self.job
        if self.proc.poll() is None:
            if now - job["started"] > timedelta(seconds=self.s.timeout):
                self.proc.kill()
                self.proc.communicate()
                self.proc = None
                self._fail(now, "timed out", job["new_session"])
            return
        out, err = self.proc.communicate()
        code, self.proc = self.proc.returncode, None
        if code != 0:
            self._fail(now, f"exit {code}: {(err or out).strip()[:200]}", True)
            return
        reply, why = parse_output(out)
        if reply is None:
            self._fail(now, why, False)
            return
        # The conversation now holds these entries, even if the reply is rejected.
        self.data["sent"] = job["count"]
        prepared, why = check_reply(reply, job["offers"])
        if prepared is None:
            self._fail(now, f"rejected ({why}): {reply.get('question', '')[:120]}", False)
            return
        prepared.update(index=job["index"], kind=job["kind"], date=self.state.data.get("date"),
                        made_at=job["asked_at"],
                        meta={k: (v if k == prepared["about"] else None) for k, v in job["meta"].items()})
        self.data["prepared"] = prepared
        self.data.pop("failed_at", None)
        self.data.pop("last_error", None)
        self.state.save()

    def _fail(self, now: datetime, why: str, reset_session: bool) -> None:
        self.data["failed_at"] = now.isoformat(timespec="seconds")
        self.data["last_error"] = why
        if reset_session:
            self.data.pop("session", None)
        self.state.save()

    # -- buddy.py claude [kind]: one call now, printed, nothing saved -----------------
    def try_now(self, kind: str, now: datetime) -> str:
        if not self.s.command or shutil.which(self.s.command) is None:
            return f"`{self.s.command}` isn't on PATH."
        prompt, offers, _meta, _n = self._request(kind, now, now, True, 0)
        cmd = build_command(self.s, self.cfg, str(uuid.uuid4()), True, prompt, offers, persist=False)
        self.dir.mkdir(exist_ok=True)
        try:
            r = subprocess.run(cmd, cwd=self.dir, capture_output=True, text=True, timeout=self.s.timeout)
        except subprocess.TimeoutExpired:
            return "Timed out."
        if r.returncode != 0:
            return f"claude exited {r.returncode}: {(r.stderr or r.stdout).strip()[:300]}"
        reply, why = parse_output(r.stdout)
        if reply is None:
            return why
        prepared, why = check_reply(reply, offers)
        if prepared is None:
            return f"Rejected ({why}): {reply}"
        about = f"   [about: {prepared['about']}]" if prepared["about"] != "none" else ""
        return prepared["message"] + about
