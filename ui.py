"""The popup: Sam's questions, follow-ups, and the on-my-mind form.

Everything runs on the Tk main thread (required on macOS). The background
loop polls the schedule with root.after.
"""

from __future__ import annotations

import os
import random
import tkinter as tk
from datetime import datetime, timedelta

import prompts
from buddy import (KIND_LABEL, TASK_PREFIX_RE, current_summary, new_task_lines, open_file, open_tasks, update_tasks, week_summary, Config, Doubts, State, append_entry, build_context,
                   add_tasks, default_park_time, log_event, parse_clock, plain_text, process_answer,
                   ready_to_ask, rename_task, snippet)
from claude_writer import ClaudeSettings, ClaudeWriter
import subprocess
import sys
from pathlib import Path

from buddy import BreakSignals, cancel_rest_of_day, ensure_tasks_file, next_checkin, repo_heads, take_commands
from idle import frontmost_app, idle_seconds

FONT = "TkDefaultFont"


def wheel_units(delta: int, tk_version: float = tk.TkVersion, platform: str = sys.platform) -> int:
    """Lines to scroll for one <MouseWheel> event. Tk 8.6 on macOS sends
    small raw deltas; Windows, and every platform from Tk 8.7 (TIP 474),
    send multiples of 120 per notch. At least one line, in the right direction."""
    if delta == 0:
        return 0
    raw = platform == "darwin" and tk_version < 8.7
    step = -delta if raw else -round(delta / 120)
    return step or (-1 if delta > 0 else 1)


class Card:
    """One popup window whose content is swapped between stages."""

    def __init__(self, app: "App", title: str):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title(title)
        self.win.attributes("-topmost", True)
        self.body = tk.Frame(self.win)
        self.body.pack(fill="both", expand=True, padx=14, pady=10)
        self.box: tk.Text | None = None
        self._placed = False
        # The title-bar close button does what Escape does in the current stage
        # (snooze, skip, park again, cancel). Without this the window just
        # vanished, its callbacks never ran and the app stayed busy for good.
        self._dismiss = None
        self.win.protocol("WM_DELETE_WINDOW", self._close_button)

    def _close_button(self) -> None:
        if self._dismiss:   # none while waiting on Claude: that only takes seconds
            self._dismiss()

    # -- helpers ----------------------------------------------------------
    def clear(self) -> None:
        self._dismiss = None
        for w in self.body.winfo_children():
            w.destroy()
        for seq in ("<Control-Return>", "<Command-Return>", "<Escape>"):
            try:
                self.win.unbind(seq)
            except tk.TclError:
                pass

    def text(self) -> str:
        return self.box.get("1.0", "end").strip() if self.box else ""

    def _bind_primary(self, fn) -> None:
        for seq in ("<Control-Return>", "<Command-Return>"):
            try:
                self.win.bind(seq, lambda _e: (fn(), "break")[1])
            except tk.TclError:
                pass

    def _show(self) -> None:
        self.win.update_idletasks()
        if not self._placed:
            x = self.win.winfo_screenwidth() - self.win.winfo_reqwidth() - 40
            self.win.geometry(f"+{max(x, 0)}+60")
            self.win.bell()
            self._placed = True
        self.win.lift()
        self.win.focus_force()

    def close(self) -> None:
        self.win.destroy()

    def waiting(self, message: str) -> None:
        self.clear()
        tk.Label(self.body, text=message, fg="#666", font=(FONT, 12), anchor="w").pack(fill="x", pady=20)
        self._show()

    # -- a question with a text box ---------------------------------------
    def question(self, message: str, buttons: list[tuple[str, object]], *,
                 left: list[tuple[str, object]] = (), prefill: str = "",
                 hint: str = "Ctrl/⌘+Enter to send  ·  + new task  ·  ? something on your mind",
                 on_escape=None, summary: str = "") -> None:
        self.clear()
        tk.Label(self.body, text=f"{self.app.cfg.boss}  ·  {datetime.now():%H:%M}",
                 font=(FONT, 10, "bold"), fg="#666", anchor="w").pack(fill="x")
        if summary:  # e.g. the week read back, above the question
            tk.Label(self.body, text=summary, wraplength=600, justify="left", anchor="w",
                     font=(FONT, 11), bg="#f3f3f3", padx=8, pady=6).pack(fill="x", pady=(4, 2))
        tk.Label(self.body, text=message, wraplength=600, justify="left", anchor="w",
                 font=(FONT, 13)).pack(fill="x", pady=(2, 10))
        self.box = tk.Text(self.body, width=62, height=6, wrap="word", font=(FONT, 12),
                           relief="solid", borderwidth=1)
        self.box.pack(fill="both", expand=True)
        if prefill:
            self.box.insert("1.0", prefill)
        if hint:
            tk.Label(self.body, text=hint, fg="#888", font=(FONT, 9), anchor="w").pack(fill="x", pady=(4, 0))
        row = tk.Frame(self.body)
        row.pack(fill="x", pady=(12, 2))
        for i, (label, fn) in enumerate(buttons):
            tk.Button(row, text=label, command=fn, default="active" if i == 0 else "normal",
                      width=8 if i == 0 else 0).pack(side="right", padx=(6, 0))
        for label, fn in left:
            tk.Button(row, text=label, command=fn).pack(side="left", padx=(0, 6))
        self._bind_primary(buttons[0][1])
        if on_escape:
            self.win.bind("<Escape>", lambda _e: on_escape())
        self._dismiss = on_escape
        self._show()
        self.box.focus_set()

    # -- something to read, nothing to answer -----------------------------
    def info(self, text: str, on_close) -> None:
        self.clear()
        tk.Label(self.body, text=f"{self.app.cfg.boss}  \u00b7  {datetime.now():%H:%M}",
                 font=(FONT, 10, "bold"), fg="#666", anchor="w").pack(fill="x")
        height = min(max(text.count("\n") + 2, 6), 26)
        box = tk.Text(self.body, width=72, height=height, wrap="word", font=(FONT, 12),
                      relief="flat", bg="#f3f3f3", padx=8, pady=6)
        box.insert("1.0", text)
        box.config(state="disabled")   # read-only, but still selectable for copying
        box.pack(fill="both", expand=True, pady=(4, 0))
        row = tk.Frame(self.body)
        row.pack(fill="x", pady=(12, 2))
        tk.Button(row, text="Close", width=8, default="active", command=on_close).pack(side="right")
        self._bind_primary(on_close)
        self.win.bind("<Return>", lambda _e: on_close())
        self.win.bind("<Escape>", lambda _e: on_close())
        self._dismiss = on_close
        self._show()

    # -- the task list, to tick off and add to ----------------------------
    def task_list(self, title: str, tasks: list[str], on_save, on_open, on_close,
                  saved: str = "", prefill: str = "", saved_ok: bool = True) -> None:
        """on_save(ticked, text): the ticked tasks and the add box's text.
        The card stays open after Save (redrawn by the caller) until Close."""
        self.clear()
        bg = self.win.cget("bg")
        tk.Label(self.body, text=title, font=(FONT, 13), anchor="w").pack(fill="x")
        if saved:
            tk.Label(self.body, text=saved, fg="#2a7a2a" if saved_ok else "#a06000",
                     wraplength=600, justify="left", anchor="w").pack(fill="x")
        checks: list[tuple[str, tk.IntVar]] = []
        if tasks:
            # A scrolling list: a canvas holding a frame of checkboxes, as tall
            # as the list needs, up to about half the screen.
            frame = tk.Frame(self.body)
            frame.pack(fill="both", expand=True, pady=(6, 0))
            canvas = tk.Canvas(frame, width=600, highlightthickness=0, bg=bg)
            inner = tk.Frame(canvas, bg=bg)
            canvas.create_window((0, 0), window=inner, anchor="nw")
            for t in tasks:
                var = tk.IntVar(value=0)
                tk.Checkbutton(inner, text=t, variable=var, anchor="w", font=(FONT, 12), bg=bg,
                               wraplength=570, justify="left").pack(fill="x", anchor="w")
                checks.append((t, var))
            inner.update_idletasks()
            need = inner.winfo_reqheight()
            room = int(self.win.winfo_screenheight() * 0.5)
            canvas.config(height=min(need, room), scrollregion=(0, 0, 600, need))
            if need > room:
                bar = tk.Scrollbar(frame, command=canvas.yview)
                canvas.config(yscrollcommand=bar.set)
                bar.pack(side="right", fill="y")

                def wheel(e) -> str:
                    canvas.yview_scroll(wheel_units(e.delta), "units")
                    return "break"
                # Only over the list, so scrolling the add box doesn't move it.
                for w in (canvas, inner, *inner.winfo_children()):
                    w.bind("<MouseWheel>", wheel)
                    w.bind("<Button-4>", lambda _e: canvas.yview_scroll(-1, "units"))  # X11, Tk 8.6
                    w.bind("<Button-5>", lambda _e: canvas.yview_scroll(1, "units"))
            canvas.pack(side="left", fill="both", expand=True)
        else:
            tk.Label(self.body, text="Nothing open. Add some below.", fg="#666",
                     anchor="w").pack(fill="x", pady=(6, 0))
        tk.Label(self.body, text="Add tasks, one per line:", fg="#666",
                 anchor="w").pack(fill="x", pady=(10, 0))
        self.box = tk.Text(self.body, width=62, height=4, wrap="word", font=(FONT, 12),
                           relief="solid", borderwidth=1)
        self.box.pack(fill="x", pady=(2, 0))
        if prefill:
            self.box.insert("1.0", prefill)
        tk.Label(self.body, text="Ctrl/\u2318+Enter to save  \u00b7  a leading + is fine, like in answers",
                 fg="#888", font=(FONT, 9), anchor="w").pack(fill="x", pady=(4, 0))

        def save() -> None:
            on_save([t for t, v in checks if v.get()], self.text())

        row = tk.Frame(self.body)
        row.pack(fill="x", pady=(12, 2))
        tk.Button(row, text="Save", width=8, default="active", command=save).pack(side="right")
        tk.Button(row, text="Close", command=on_close).pack(side="right", padx=6)
        tk.Button(row, text="Open file", command=on_open).pack(side="left")
        self._bind_primary(save)
        self.win.bind("<Escape>", lambda _e: on_close())
        self._dismiss = on_close
        self._show()
        self.box.focus_set()

    # -- the on-my-mind form ----------------------------------------------
    def doubt_form(self, prefill: str, on_done) -> None:
        """on_done(result | None). result: text, same_id, mode, park_until,
        likely, impact, coping, reframe."""
        self.clear()
        app = self.app
        b = self.body
        tk.Label(b, text="What's on your mind?", font=(FONT, 13), anchor="w").pack(fill="x")
        thought = tk.Entry(b, width=62, font=(FONT, 12))
        thought.insert(0, prefill)
        thought.pack(fill="x", pady=(4, 8))

        same = tk.IntVar(value=0)
        existing = sorted(app.doubts.open(), key=lambda d: -d["count"])[:6]
        if existing:
            tk.Label(b, text="Same as one from before?", fg="#666", anchor="w").pack(fill="x")
            for d in [None] + existing:
                label = "No, it's new" if d is None else \
                    f"{snippet(d['text'], 50)}" + (f"  ({d['count']}×)" if d["count"] > 1 else "")
                tk.Radiobutton(b, text=label, variable=same, value=0 if d is None else d["id"],
                               anchor="w").pack(fill="x", padx=8)

        tk.Label(b, text="Take some of the power out of it. Pick one:", font=(FONT, 11, "bold"),
                 anchor="w").pack(fill="x", pady=(10, 2))
        mode = tk.StringVar(value="note")

        park_row = tk.Frame(b)
        park_row.pack(fill="x")
        tk.Radiobutton(park_row, text="Park it until", variable=mode, value="park").pack(side="left")
        park_at = tk.Entry(park_row, width=14)
        now = datetime.now()
        t = default_park_time(app.cfg, now)
        park_at.insert(0, f"{t:%H:%M}" if t.date() == now.date() else f"tomorrow {t:%H:%M}")
        park_at.pack(side="left", padx=4)
        tk.Label(park_row, text="and I'll bring it back then", fg="#888").pack(side="left")

        tk.Radiobutton(b, text="Count it: keep a tally each time it shows up", variable=mode,
                       value="count", anchor="w").pack(fill="x")
        rate_radio = tk.Radiobutton(b, text="Rate it: how likely, how bad, what would you do",
                                    variable=mode, value="rate", anchor="w")
        rate_radio.pack(fill="x")
        rate = tk.Frame(b)
        likely = tk.Spinbox(rate, from_=0, to=10, width=3)
        impact = tk.Spinbox(rate, from_=0, to=10, width=3)
        coping = tk.Entry(rate, width=40)
        for row, (text, w) in enumerate((("How likely, 0\u201310", likely),
                                         ("How bad if it did, 0\u201310", impact),
                                         ("If it did happen, I'd\u2026", coping))):
            tk.Label(rate, text=text, anchor="w").grid(row=row, column=0, sticky="w", pady=1)
            w.grid(row=row, column=1, sticky="we" if w is coping else "w", padx=(8, 0), pady=1)
        rate.columnconfigure(1, weight=1)
        tk.Radiobutton(b, text="Just note it", variable=mode, value="note", anchor="w").pack(fill="x")

        def toggle(*_):
            if mode.get() == "rate":
                rate.pack(fill="x", padx=28, pady=4, after=rate_radio)
            else:
                rate.pack_forget()
        mode.trace_add("write", toggle)

        tk.Label(b, text="Positive version: what will you do instead? (optional)", fg="#666",
                 anchor="w").pack(fill="x", pady=(10, 0))
        reframe = tk.Entry(b, width=62)
        reframe.pack(fill="x", pady=(2, 0))
        error = tk.Label(b, text="", fg="#b00", anchor="w")
        error.pack(fill="x")

        def save():
            text = thought.get().strip()
            if not text and not same.get():
                on_done(None)
                return
            res = {"text": text, "same_id": same.get() or None, "mode": mode.get(),
                   "reframe": reframe.get().strip(), "park_until": None,
                   "likely": None, "impact": None, "coping": ""}
            if res["mode"] == "park":
                when = parse_clock(park_at.get(), datetime.now())
                if not when:
                    error.config(text="Park until a time like 16:00, 4pm or tomorrow 9:30.")
                    return
                res["park_until"] = when
            if res["mode"] == "rate":
                try:
                    res["likely"] = max(0, min(10, int(likely.get())))
                    res["impact"] = max(0, min(10, int(impact.get())))
                except ValueError:
                    error.config(text="Likely and bad need a number from 0 to 10.")
                    return
                res["coping"] = coping.get().strip()
            on_done(res)

        row = tk.Frame(b)
        row.pack(fill="x", pady=(10, 2))
        tk.Button(row, text="Save", width=8, default="active", command=save).pack(side="right")
        tk.Button(row, text="Cancel", command=lambda: on_done(None)).pack(side="right", padx=6)
        self._bind_primary(save)
        self.win.bind("<Escape>", lambda _e: on_done(None))
        self._dismiss = lambda: on_done(None)
        self._show()
        thought.focus_set()


class App:
    def __init__(self, cfg: Config, state: State, doubts: Doubts):
        self.base_cfg, self.state, self.doubts = cfg, state, doubts
        doubts.rearm()  # a parked thought left unanswered last run comes back
        self.root = tk.Tk()
        self.root.withdraw()
        self.busy = False
        self.writer = ClaudeWriter(cfg, state, ClaudeSettings.from_raw(cfg.claude), doubts)
        self.signals = BreakSignals(cfg)
        self.strip: StatusStrip | None = None
        self.tray: subprocess.Popen | None = None
        self.side_cards: dict[str, Card] = {}   # summary / tasks cards that don't block check-ins

    @property
    def cfg(self) -> Config:
        """Today's settings: the [weekend] profile at weekends."""
        return self.base_cfg.for_day(datetime.now().date())

    # -- recording a thought ------------------------------------------------
    def record_doubt(self, res: dict) -> str:
        now = datetime.now()
        if res["same_id"]:
            d = self.doubts.bump(res["same_id"], now)
            if res["mode"] == "park":
                self.doubts.park(d["id"], res["park_until"])
            elif res["mode"] in ("count", "rate"):
                d["mode"] = res["mode"]
                if res["mode"] == "rate":
                    d.update(likely=res["likely"], impact=res["impact"], coping=res["coping"])
            if res["reframe"]:
                d["reframe"] = res["reframe"]
            self.doubts.save()
        else:
            d = self.doubts.add(res["text"], res["mode"], now, reframe=res["reframe"],
                                park_until=res["park_until"], likely=res["likely"],
                                impact=res["impact"], coping=res["coping"])
        desc = Doubts.describe(d)
        return f"On my mind: “{d['text']}”" + (f" · {desc}" if desc else " · noted")

    # -- a scheduled (or on-demand) question ----------------------------------
    def ask(self, kind: str, on_close=None, prepared: dict | None = None, scheduled: bool = False) -> None:
        self.busy = True
        now = datetime.now()
        rng = random.Random()
        ctx, meta = build_context(self.cfg, now, rng, self.doubts, self.state.returning())
        notes: list[str] = []
        if prepared:  # written ahead by Claude (claude_writer.py)
            message, template, meta = prepared["message"], prepared["template"], prepared["meta"]
        else:
            message, template = prompts.compose(kind, ctx, rng, self.state.data["recent"])
        card = Card(self, f"{self.cfg.boss} · {KIND_LABEL[kind]}")
        summary = week_summary(self.cfg, self.doubts, now.date()) if kind == "weekly" else ""
        pairs: list[tuple[str, str]] = []
        queue: list[tuple[str, str]] = []
        draft = {"text": ""}

        def record(status: str) -> None:
            """History for easing off and `buddy.py stats` (scheduled prompts only)."""
            if not scheduled:
                return
            has_when = None
            if status == "answered" and kind in ("start", "later") and pairs:
                has_when = not prompts.lacks_when(plain_text(pairs[0][1]))
            log_event(self.cfg, now, kind, "answered" if status == "out" else status,
                      "claude" if prepared else "template", has_when)

        def finish(status: str) -> None:
            record(status)
            self.state.remember(template)
            if status == "answered":  # the next prepared question is now out of date
                self.state.data["last_answer_at"] = datetime.now().isoformat(timespec="seconds")
            if prepared:
                notes.insert(0, "Question written by Claude")
            if pairs or notes:
                append_entry(self.cfg, now, kind, pairs, notes)
            card.close()
            self.busy = False
            if on_close:
                on_close(status)

        def main_stage() -> None:
            card.question(message, [("Send", send), (f"Snooze {self.cfg.snooze}m", snooze), ("Skip", skip)],
                          left=[("On my mind…", mind_button), ("Done for today", out_today)],
                          prefill=draft["text"], on_escape=snooze, summary=summary)

        def send() -> None:
            answer = card.text()
            pairs.append((message, answer))
            judge = self.writer.judge(kind, message, plain_text(answer))
            if judge is None:
                handle(answer, None)
                return
            card.waiting(f"{self.cfg.boss} is reading\u2026")

            def check() -> None:
                done, judged = judge.poll()
                if not done:
                    self.root.after(250, check)
                    return
                if judged:
                    notes.append("Follow-ups chosen by Claude")
                handle(answer, judged)
            self.root.after(250, check)

        def handle(answer: str, judged: dict | None) -> None:
            o = process_answer(self.cfg, self.doubts, kind, template, meta, answer, judged)
            notes.extend(o.notes)
            queue.extend(("followup", f) for f in o.followups)
            queue.extend(("reword", t) for t in o.rewords)
            if o.suggested:
                queue.append(("suggest", o.suggested))
            queue.extend(("thought", t) for t in o.thoughts)
            next_stage()

        def skip() -> None:
            pairs.append((message, ""))
            finish("skipped")

        def snooze() -> None:
            if notes:  # thoughts noted before snoozing are kept
                append_entry(self.cfg, now, "mind", [], notes)
            record("snoozed")
            if prepared:  # keep Claude's question for when the snooze ends
                self.writer.data["prepared"] = prepared
                self.state.save()
            card.close()
            self.busy = False
            if on_close:
                on_close("snoozed")

        def out_today() -> None:
            pairs.append((message, "_(out for the rest of the day)_"))
            finish("out")

        def mind_button() -> None:
            draft["text"] = card.text()

            def done(res):
                if res:
                    notes.append(self.record_doubt(res))
                main_stage()
            card.doubt_form("", done)

        def next_stage() -> None:
            if not queue:
                finish("answered")
                return
            what, arg = queue.pop(0)
            if what == "followup":
                q = prompts.followup(arg, ctx)

                def sent() -> None:
                    a = card.text()
                    pairs.append((q, a))
                    o = process_answer(self.cfg, self.doubts, "followup", "", {}, a)
                    notes.extend(o.notes)
                    queue.extend(("thought", t) for t in o.thoughts)
                    if arg == "obstacle" and not plain_text(a):
                        queue[:] = [x for x in queue if x != ("followup", "ifthen")]
                    next_stage()

                def skipped() -> None:
                    if arg == "obstacle":
                        queue[:] = [x for x in queue if x != ("followup", "ifthen")]
                    next_stage()
                card.question(q, [("Send", sent), ("Skip this", skipped)], on_escape=skipped)
            elif what == "reword":
                q = prompts.followup("reword", dict(ctx, task_text=f"“{arg}”"))

                def sent() -> None:
                    new, _neg = prompts.positive(card.text().splitlines()[0] if card.text() else "")
                    if new and new != arg and rename_task(self.cfg, arg, new):
                        notes.append(f"Reworded task: “{arg}” → “{new}”")
                    next_stage()
                card.question(q, [("Save", sent), ("Keep as is", next_stage)], prefill=arg,
                              hint="Say what you'll do, e.g. “Check Slack at 12 and 4” "
                                   "instead of “Stop checking Slack”.", on_escape=next_stage)
            elif what == "suggest":  # tasks Claude spotted in the answer
                def add() -> None:
                    items = [prompts.positive(l.strip(" -*\u2022"))[0] for l in card.text().splitlines()]
                    items = [i for i in items if i]
                    if items:
                        add_tasks(self.cfg, items)
                        notes.append("Added task" + ("s" if len(items) > 1 else "") + ": "
                                     + ", ".join(f"\u201c{t}\u201d" for t in items))
                    next_stage()
                card.question("Sounds like there's something for your list. Want to add it?",
                              [("Add", add), ("No thanks", next_stage)], prefill="\n".join(arg),
                              hint="One task per line. Edit or delete any you don't want.",
                              on_escape=next_stage)
            else:  # a thought from a "?" line or a mind question
                def done(res) -> None:
                    if res:
                        notes.append(self.record_doubt(res))
                    next_stage()
                card.doubt_form(arg, done)

        main_stage()

    # -- quick capture: python buddy.py mind ----------------------------------
    # -- "Show summary": today, then the week so far (read-only) --------------
    def show_summary(self) -> None:
        """Read-only, so it doesn't hold `busy`: check-ins still come while
        it's open. Only one at a time; asking again brings it to the front."""
        if self._raise("summary"):
            return
        card = Card(self, f"{self.cfg.boss} \u00b7 summary")
        self.side_cards["summary"] = card

        def close() -> None:
            self.side_cards.pop("summary", None)
            card.close()
        card.info(current_summary(self.cfg, self.doubts, datetime.now().date()), close)

    # -- "Show tasks": tick off and add; stays open until Close --------------
    def show_tasks(self) -> None:
        """Stays open until Close, so like the summary it doesn't hold `busy`
        (a forgotten card would otherwise block every check-in). Today's
        settings are read on each draw and save, so a card left open past
        midnight into the weekend moves to personal.md."""
        if self._raise("tasks"):
            return
        ensure_tasks_file(self.cfg)
        card = Card(self, f"{self.cfg.boss} \u00b7 tasks")
        self.side_cards["tasks"] = card

        def close() -> None:
            self.side_cards.pop("tasks", None)
            card.close()

        def save(ticked: list[str], text: str) -> None:
            cfg = self.cfg
            ensure_tasks_file(cfg)
            new = new_task_lines(cfg, text, ticked)
            notes = update_tasks(cfg, datetime.now(), ticked, new)
            typed = [l for l in text.splitlines() if TASK_PREFIX_RE.sub("", l.strip(), count=1).strip()]
            if typed and not new:   # every line was already on the list
                msg = "Already on the list, so nothing added." if not notes else \
                    "Saved: " + "; ".join(notes) + ". The rest was already on the list."
                draw(msg, prefill=text if not notes else "", ok=bool(notes))
            elif notes:
                draw("Saved: " + "; ".join(notes))
            else:
                draw("Nothing to save: tick a task or type one.", ok=False)

        def draw(saved: str = "", prefill: str = "", ok: bool = True) -> None:
            cfg = self.cfg
            card.task_list(f"Open tasks in {cfg.tasks_file.name}  \u00b7  tick what's done",
                           open_tasks(cfg), save, lambda: open_file(cfg.tasks_file), close,
                           saved, prefill, ok)
        draw()

    def _raise(self, name: str) -> bool:
        card = self.side_cards.get(name)
        if card is None:
            return False
        try:
            card.win.deiconify()
            card.win.lift()
            card.win.focus_force()
            return True
        except tk.TclError:   # closed some other way
            self.side_cards.pop(name, None)
            return False

    def mind(self, on_close=None) -> None:
        self.busy = True
        now = datetime.now()
        card = Card(self, f"{self.cfg.boss} · on your mind")

        def done(res) -> None:
            if res:
                note = self.record_doubt(res)
                append_entry(self.cfg, now, "mind", [], [note])
            card.close()
            self.busy = False
            if on_close:
                on_close("answered" if res else "cancelled")
        card.doubt_form("", done)

    # -- a parked thought comes back -----------------------------------------
    def parked(self, d: dict, on_close=None) -> None:
        self.busy = True
        now = datetime.now()
        self.doubts.mark_fired(d["id"])
        message = (f"You parked “{d['text']}” until now. Give it a few minutes: "
                   "what's one thing you can do about it, or can you let it go?")
        if d["reframe"]:
            message += f" (Your positive version was “{d['reframe']}”.)"
        card = Card(self, f"{self.cfg.boss} · parked thought")

        def close(status: str, note: str) -> None:
            append_entry(self.cfg, now, "parked", [(message, card.text())], [note])
            card.close()
            self.busy = False
            if on_close:
                on_close(status)

        def sorted_() -> None:
            self.doubts.settle(d["id"], "done", card.text())
            close("answered", "Sorted")

        def let_go() -> None:
            self.doubts.settle(d["id"], "let go", card.text())
            close("answered", "Let it go")

        def again() -> None:
            until = default_park_time(self.cfg, datetime.now())
            self.doubts.park(d["id"], until)
            close("answered", f"Parked again until {until:%a %H:%M}")

        card.question(message, [("Sorted", sorted_), ("Let it go", let_go), ("Park again", again)],
                      hint="Ctrl/⌘+Enter = Sorted", on_escape=again)

    # -- background loop --------------------------------------------------------
    def run(self) -> None:
        if self.base_cfg.tray:
            self.tray = self.start_tray()
        if self.base_cfg.wants_strip(bool(self.tray)):
            self.strip = StatusStrip(self)
        self.tick()
        self.poll_commands()
        try:
            self.root.mainloop()
        finally:
            if self.tray:
                self.tray.terminate()

    # -- the optional menu-bar / tray icon (tray.py, its own process) ------------
    def start_tray(self) -> subprocess.Popen | None:
        from tray import backend
        if not backend():
            print("Tray icon: no rumps (macOS) or pystray+pillow installed; using the status strip.", flush=True)
            return None
        script = Path(__file__).resolve().parent / "tray.py"
        try:
            return subprocess.Popen([sys.executable, str(script), "--state", str(self.base_cfg.state_file),
                                     "--commands", str(self.base_cfg.commands_file),
                                     "--boss", self.base_cfg.boss, "--parent", str(os.getpid())])
        except OSError as e:
            print(f"Tray icon: couldn't start ({e}); using the status strip.", flush=True)
            return None

    def poll_commands(self) -> None:
        """Menu clicks from the tray icon, checked every second."""
        try:
            for cmd in take_commands(self.base_cfg.commands_file, datetime.now()):
                self.run_command(cmd)
        finally:
            self.root.after(1000, self.poll_commands)

    def run_command(self, cmd: str) -> None:
        if cmd == "ask_now":
            self.ask_next_now()
        elif cmd == "mind" and not self.busy:
            self.mind()
        elif cmd == "summary":
            self.show_summary()
        elif cmd == "tasks":
            self.show_tasks()
        elif cmd == "pause60":
            self.pause_for(60)
        elif cmd == "resume":
            self.pause_for(None)
        elif cmd == "done":
            self.done_for_today()
        if self.strip:
            self.strip.refresh()

    def tick(self) -> None:
        try:
            self._tick()
        finally:
            if self.strip:
                self.strip.refresh()
            self.root.after(20_000, self.tick)

    # -- actions from the status strip's menu -----------------------------------
    def ask_next_now(self) -> None:
        now = datetime.now()
        pending = [s for s in self.state.today(now) if s["status"] == "pending"]
        if pending and not self.busy:
            nxt = min(pending, key=lambda s: s["at"])
            nxt["at"] = now.isoformat(timespec="minutes")
            nxt["on_break"] = False          # asked for: don't wait for a break
            self.state.save()
            self._tick()

    def pause_for(self, minutes: int | None) -> None:
        now = datetime.now()
        if minutes is None:
            self.state.data.pop("paused_until", None)
        else:
            self.state.data["paused_until"] = (now + timedelta(minutes=minutes)).isoformat(timespec="minutes")
        self.state.save()

    def done_for_today(self) -> None:
        cancel_rest_of_day(self.state.today(datetime.now()))
        self.state.save()

    def _tick(self) -> None:
        if self.busy:
            return
        now = datetime.now()
        self.signals.update(now, frontmost_app(), repo_heads(self.base_cfg))
        schedule = self.state.today(now)
        if self.state.paused(now):
            return
        self.writer.cfg = self.cfg
        self.writer.ensure(schedule, now)
        d = self.doubts.due_parked(now)
        if d:
            self.parked(d)
            return
        due = [s for s in schedule if s["status"] == "pending" and datetime.fromisoformat(s["at"]) <= now]
        if not due:
            return
        # Only fire the most recent one; anything older is dropped.
        for s in due[:-1]:
            s["status"] = "missed"
            log_event(self.cfg, datetime.fromisoformat(s["at"]), s["kind"], "missed")
        item = due[-1]
        if now - datetime.fromisoformat(item["at"]) > timedelta(minutes=self.cfg.stale_after):
            item["status"] = "missed"
            log_event(self.cfg, datetime.fromisoformat(item["at"]), item["kind"], "missed")
            self.state.set_last("missed")
            return
        if not ready_to_ask(self.cfg, item, now, idle_seconds() if item.get("on_break") else None,
                            self.signals):
            if len(due) > 1:
                self.state.save()  # keep the older ones marked missed
            return
        item["status"] = "asking"
        self.state.save()

        def closed(status: str) -> None:
            if status == "snoozed":
                item["status"] = "pending"
                item["at"] = (datetime.now() + timedelta(minutes=self.cfg.snooze)).isoformat(timespec="minutes")
            elif status == "out":
                item["status"] = "answered"
                cancel_rest_of_day(schedule)
            else:
                item["status"] = status
            if status != "snoozed":
                self.state.set_last(status)
            self.state.save()

        self.ask(item["kind"], closed, self.writer.take(schedule, item), scheduled=True)


class StatusStrip:
    """A small always-on-top strip in the top-right corner: the next
    check-in, and a menu on click. (A real menu-bar/tray icon needs a
    package outside the standard library; see T-13 in docs/PRD.md.)"""

    def __init__(self, app: App):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-alpha", 0.88)
        except tk.TclError:
            pass
        self.label = tk.Label(self.win, text="", font=(FONT, 11), bg="#222", fg="#eee", padx=10, pady=3,
                              cursor="hand2")
        self.label.pack()
        self.label.bind("<Button-1>", self.menu)
        self.label.bind("<Button-2>", self.menu)
        self.label.bind("<Button-3>", self.menu)
        self.hidden_on: str | None = None
        self.refresh()

    def refresh(self) -> None:
        now = datetime.now()
        if self.hidden_on == now.date().isoformat():
            return
        if self.hidden_on:
            self.hidden_on = None
            self.win.deiconify()
        text = f"{self.app.cfg.boss} \u00b7 " + next_checkin(self.app.state.today(now), now,
                                                              self.app.state.data.get("paused_until"))
        self.label.config(text=text)
        self.win.update_idletasks()
        x = self.win.winfo_screenwidth() - self.win.winfo_reqwidth() - 12
        self.win.geometry(f"+{max(x, 0)}+32")

    def menu(self, event) -> None:
        a = self.app
        m = tk.Menu(self.win, tearoff=0)
        m.add_command(label="Ask me now", command=lambda: self._do(a.ask_next_now))
        m.add_command(label="On my mind\u2026", command=lambda: None if a.busy else a.mind())
        m.add_command(label="Show summary", command=a.show_summary)
        m.add_command(label="Show tasks", command=a.show_tasks)
        m.add_separator()
        m.add_command(label="Pause 1 hour", command=lambda: self._do(lambda: a.pause_for(60)))
        if a.state.paused(datetime.now()):
            m.add_command(label="Resume", command=lambda: self._do(lambda: a.pause_for(None)))
        m.add_command(label="Done for today", command=lambda: self._do(a.done_for_today))
        m.add_separator()
        m.add_command(label="Hide until tomorrow", command=self.hide)
        m.tk_popup(event.x_root, event.y_root)

    def _do(self, fn) -> None:
        fn()
        self.refresh()

    def hide(self) -> None:
        self.hidden_on = datetime.now().date().isoformat()
        self.win.withdraw()
