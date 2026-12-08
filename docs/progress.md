# Progress log

One entry for each task in [PRD.md](PRD.md) when it's finished, newest first.
The entry says what changed, but mostly *how* the change was made: the
approach, the choices and trade-offs, what was checked, and what to do
differently next time.

## Template

```markdown
## T-NN: title (YYYY-MM-DD)

**What changed:** the files and behaviour, briefly.

**How I approached it:** where I started, what I looked at, the plan.

**Decisions:** each choice made, the options passed over, and why.

**Checked:** tests, manual runs, and what was *not* verified.

**Reflection:** what went well, what was harder than expected, what I'd do differently.

**Follow-ups:** new tasks this created (add them to the PRD).
```

---

## T-15: "Show tasks" in the menus (2026-12-08)

**What changed:**
- `buddy.update_tasks(cfg, now, ticked, new)`: ticks tasks off, adds new ones, and writes a `tasks` journal entry with the usual "Ticked off" / "Added task" notes. Returns the notes, or `[]` when nothing changed (then nothing is written).
- `buddy.open_file`: opens the list in the default app (`open`, `os.startfile` or `xdg-open`).
- `Card.task_list`: a checkbox per open task, an "Add a task" field, and Save / Cancel / Open file.
- "Show tasks" in the tray menu (new `tasks` command) and the strip menu, both calling `App.show_tasks`. `KIND_LABEL` gains `tasks`.

**How I approached it:**
- Tristan wanted the list editable enough to mark things done, and asked to keep triage (Sam going through it with you) as a separate task, T-16, to compare the two.
- `tick_task` and `add_tasks` already existed for answers, so the new logic is the small wrapper that also writes the journal note. That keeps the card consistent with the rest of the app: a task ticked here counts in the week summary like one ticked by answering Sam.

**Decisions:**
- **Changes apply on Save, not on each click.** A mis-click can be undone before it touches the file, and there's no "untick" path to write.
- **One add field, not many.** Enter saves; for bigger edits there's "Open file".
  - *Revised the same day after Tristan tried it:* the list was too short and the single field meant reopening the card for each task. Now the list is a canvas as tall as it needs, up to half the screen, then it scrolls (wheel too). The add box takes many lines, a leading + optional, reworded like + lines in answers and de-duplicated against the list (`new_task_lines`). Save applies, shows what was saved and redraws the list; the card stays until Close.
- **Uses today's list**: `tasks.md` on work days, `personal.md` at weekends, created if missing (`ensure_tasks_file`).
- **Long lists scroll**: first a `Text` holding 16 rows, which turned out shorter than it looked, since a checkbox is taller than a text line; replaced by the canvas above.
- **Not logged as a check-in**, like the summary.
- *After a `/code-review` of the revision, seven fixes:*
  - **The summary and task cards no longer hold `busy`.** Once the task card stayed open after Save, a forgotten card blocked every check-in, which then went stale and counted as missed (pushing easing-off). They're now "side cards" in `App.side_cards`: one of each, a second click brings it to the front, and check-ins pop up beside them.
  - **Mouse wheel scaled for Tk 9** (`ui.wheel_units`): this Mac runs Tk 9.1, which sends 120 per notch on every platform, so the raw delta jumped the whole list. Bound only on the list, so scrolling the add box leaves it alone; X11 buttons 4/5 too.
  - **Nothing saved is said, and the text kept** ("Already on the list").
  - **Pasted markup dropped** (`- [ ] `, `* `, `•`), and only one leading + removed, so "++1 on Jo's PR" keeps its "+1".
  - **Tick and re-add in one save** carries a task forward instead of being dropped as a duplicate.
  - **Today's settings re-read on each draw and save**, so a card left open into Saturday writes to `personal.md`.

**Checked:**
- New unit test: ticking a real task and ignoring a missing one, adding one while dropping a blank, the journal note feeding the week summary, and that "nothing changed" writes nothing.
- Restarted the background app and sent `tasks` through the command file: it was taken and the log has no errors. I couldn't see the screen, so the card's look and the Open file button were left for Tristan to check.

**Reflection:** the earlier choice to route everything through `process_answer`-style notes paid off: the new card needed no new journal format.

**Follow-ups:** T-16 (triage) to compare against this. If ticked items should be undoable later, an "untick" helper would be needed.

---

## T-14: "Show summary" in the menus (2026-12-08)

**What changed:**
- `buddy.current_summary(cfg, doubts, d)`: today first (the start-of-day plan, then each answer with its time and kind), then the existing `week_summary` below it.
- `buddy.day_answers` returns `(time, kind, answer)`; `todays_answers` is now a thin wrapper over it, so the week summary and the Claude writer are unchanged.
- `Card.info`: a read-only card (a disabled `Text`, so it can still be selected and copied) with one Close button; Enter, Escape and the title-bar button all close it.
- "Show summary" in the tray menu (new `summary` command) and the strip menu, both calling `App.show_summary`.

**How I approached it:**
- Tristan asked for today, then the week so far, read-only. The week half already existed for the Friday review, so the work was the "today" half and a card that isn't a question.
- The journal already has each entry's time in its `### HH:MM · kind` heading, but `todays_answers` threw it away. I widened the parser rather than writing a second one, so there's still one place that reads entries.

**Decisions:**
- **Ignored while another popup is open**, the same as "On my mind…" from the strip. Queuing it would pop a summary up minutes after you asked, which feels random.
- **Not logged as a check-in**: it's something you ask for, so it stays out of the history that drives easing off and `stats`.
- **Answers are clipped** (160 chars for the plan, 120 for others), so a long wrap-up doesn't turn the card into a wall; the journal has the full text.
- **Uses today's profile** (`App.cfg`), so at weekends it shows the weekend journal days and "Your weekend so far".

**Checked:**
- New unit test: plan, a timed answer, a skipped entry left out, the empty-day line, and that the week summary follows.
- Printed the real summary from this week's journal: today's entries, then the week block.
- Restarted the background app and sent `summary` the way the tray does: the app took the command and the log has no errors. I couldn't see the screen, so the card's look was left for Tristan to check.

**Reflection:** reusing `week_summary` made this small. Splitting "today" from "this week" in the text with a blank line keeps it easy to scan.

**Follow-ups:** T-15 (task list) adds the second menu item; T-16 (task triage) is added to the PRD.

---

## T-13: Menu-bar / tray icon as an optional extra (2026-12-05)

**What changed:**
- New `tray.py`: a menu-bar icon (`rumps`, macOS) or tray icon (`pystray` + `pillow`, Windows/Linux).
  - It shows "Sam 14:36" (or "Sam ⏸" when paused), with the full status line and the strip's menu: ask now, on my mind, pause 1 hour, resume, done for today.
  - It runs as its own process, reads `.buddy-state.json` every 5 s, and quits when the app's PID goes away.
- `buddy.send_command` / `take_commands`: a one-way channel through `.buddy-commands.jsonl` (git-ignored). The app picks commands up every second (`App.poll_commands`) and drops any older than 2 minutes or not on the allowed list.
- `App.run` starts the icon when `[status] tray = true` and a backend is installed. Otherwise it shows the T-09 strip and logs why.
- R12 is amended in the PRD: optional extras are allowed if the app works fully without them.

**How I approached it:**
- Tristan chose "optional extra", the same pattern as the Claude mode.
- The real design question was the event loop. On macOS, AppKit (rumps) and Tk both need the main thread. Running both in one process means fragile hacks. A **separate process** sidesteps it completely: Tk keeps its loop, rumps gets its own, and they talk through files the app already uses (the state file for reading, plus one new commands file).
- I checked first: none of `rumps`, `pystray` or `pillow` is installed on this Mac, and I didn't install them without asking. So the backend code is written against their documented APIs but **not yet run**. Everything around it is tested and was checked live.

**Decisions:**
- **Commands as JSON lines, taken by rename** (`path.replace(work)`), so a click landing mid-read goes to a fresh file instead of being lost.
- **Only listed commands are accepted, and stale ones are dropped.** If the app was down, a "done for today" clicked an hour ago shouldn't fire on restart.
- **The icon's status comes from the same `next_checkin()`** as the strip, but ignores a schedule whose `date` isn't today.
- **No off-main-thread UI updates** in the rumps backend. I first had a `threading.Timer` refresh after a click, which AppKit doesn't allow, and replaced it with a 5 s `rumps.timer` re-read.
- **The parent-PID check** stops orphaned icons if the launch agent restarts the app.

**Checked:**
- 29 tests pass. The new `tests/test_tray.py` covers the command round trip (invalid, unknown and stale commands dropped, file cleared), the status text for empty, next, paused and yesterday, and a backend that's optional.
- Live, with the launch agent:
  - It logged "no rumps … using the status strip" and showed the strip.
  - `pause60` then `resume` sent through the commands file set and cleared `paused_until` in the running app within 2.5 s.
- *Not verified:* the rumps and pystray icons themselves. The packages aren't installed.

**Reflection:**
- Splitting the icon into its own process turned a risky integration into ~150 lines with a testable seam, the commands file. That's the same lesson as the Claude writer: a subprocess plus a file beats sharing a loop.
- The fallback message didn't show in the launchd log at first, because stdout to a file is block-buffered. `flush=True` fixed it. Worth remembering for any background logging.

**Follow-ups:**
- Install `rumps` and check the icon, menu and quit-with-parent on this Mac.
- Possibly show the icon in amber while easing off (T-07) or during a meeting hold (T-08).

---

## T-09: Show the next check-in on screen (2026-12-05)

**What changed:**
- New `StatusStrip` in `ui.py`: a borderless, always-on-top, slightly see-through strip in the top-right corner. It shows `next_checkin()` from `buddy.py` ("Sam · Next: progress ~14:36 · at a break", "Paused until 15:00", "No more check-ins today") and refreshes each tick.
- Clicking it opens a menu: ask me now, on my mind, pause 1 hour / resume, done for today, hide until tomorrow.
- New `cancel_rest_of_day()`, shared with the popup's "Done for today".
- New config section `[status] show = true`.

**How I approached it:**
- First a feasibility check against R12 (standard library only). tkinter has no system-tray or macOS menu-bar API. The options are PyObjC/`rumps` (macOS) or `pystray`. Both are pip packages, and `rumps` also wants to own the main thread's run loop, which Tk already owns. So a literal tray icon would break R12 and risk the event loop.
- I built the closest thing that keeps R12, and recorded the real icon as **T-13**, because adding a dependency is Tristan's call, not one to make inside an autonomous loop.

**Decisions:**
- **A strip, not a window.** `overrideredirect` (no title bar), topmost, 88% opacity, top-right just under the menu bar where a tray icon would be. It stays out of the way, but you can glance at it.
- **The menu does what you'd reach a tray icon for.**
  - "Ask me now" moves the next pending prompt to now and clears its `on_break`, since you asked for it.
  - Pause and done-for-today reuse the existing state fields.
  - "Hide until tomorrow" for when it's in the way.
- **The text logic is pure** (`next_checkin` in `buddy.py`) and tested. `StatusStrip` only displays it.
- **On by default in this config,** because the task asked for the time to be visible. `show = false` turns it off. The code default (no `[status]` section) is off.

**Checked:**
- 26 tests pass. The new `test_next_checkin_line` covers the next prompt by time, due now, paused today vs for the day, an expired pause, asking now, the break marker, the rest cancelled, and nothing scheduled.
- The launch agent restarted with the strip and logged no errors.
- *Not verified by me:* how it looks and behaves on screen (position under the menu bar, the click menu, behaviour on a second monitor). I can't see the screen from here.

**Reflection:**
- This is the one task in the loop I couldn't complete as written. Saying so, and splitting out T-13, is better than quietly calling a floating label a "tray icon".
- Pulling `cancel_rest_of_day` out of the popup code, now that two places need it, was a small win.

**Follow-ups:**
- T-13: decide whether an optional `rumps`/`pystray` extra is acceptable.
- Possibly let the strip be dragged to another corner and remember the position.

---

## T-08: Better break detection (2026-12-05)

**What changed:**
- `idle.frontmost_app()` reads the app in front: `lsappinfo` on macOS, the foreground window title on Windows, `xdotool` on Linux. Unknown returns None.
- `buddy.BreakSignals` is fed each tick with the front app and the mtimes of watched repos' `.git/logs/HEAD`. It reports:
  - an **app switch** after `switch_after_minutes` (10) in one app, or leaving a meeting app;
  - a **commit** in a watched repo;
  - being **in a meeting**.
- `ready_to_ask()` takes the signals:
  - A meeting holds *every* prompt until a minute before it would go stale.
  - For `on_break` prompts, a recent switch or commit counts as a break, alongside the input pause.
- New config settings: `switch_after_minutes`, `watch_repos` (empty by default), and `meeting_apps` (optional override).

**How I approached it:**
- I checked what this Mac exposes *without permission prompts*. AppleScript's System Events would trigger an Accessibility/Automation prompt; `lsappinfo front` doesn't, and returned "Claude", then "iTerm2". For commits, stat-ing `.git/logs/HEAD` needs no git call, and it changes on every commit, amend and checkout.
- I kept the decision pure. `BreakSignals` only stores timestamps from what it's fed, so the test can script a morning ("12 min in Slack, then Mail", "HEAD changed", "Zoom in front") without real apps.

**Decisions:**
- **A switch only counts after a long stretch.** Flicking between editor and terminal every few seconds isn't a task boundary. Ten minutes in one app, then moving on, usually is (Iqbal & Bailey's breakpoints).
- **Leaving a meeting is always a break**, however short the meeting.
- **Meetings hold all prompts**, not just `on_break` ones. Popping a kick-off over a Zoom call is the worst interruption there is. The hold ends a minute before the prompt would be dropped as stale, so it still fires rather than silently becoming a "missed" that T-07 would count as friction.
- **Signals expire after 2 minutes**, so a switch at 10:00 doesn't release a prompt due at 10:20.
- **`watch_repos` is empty by default.** Which repos are "work" is the user's call.
- **Meeting detection is by app name only** (Zoom, Teams, Webex, FaceTime and others). A Google Meet in a browser tab isn't caught on macOS, because the app is just "Safari"/"Chrome". Reading tab titles would need permissions.

**Checked:**
- 25 tests pass. The new `test_break_signals` covers a quick switch (not a break), a switch after 12 min, expiry, commit detection, the meeting hold for a non-break prompt with a long idle, release at the stale limit, leaving a meeting, None not resetting state, and no repos configured.
- Live: `frontmost_app()` returns "iTerm2", and `repo_heads` reads this repo's HEAD log time.
- *Not verified:* a real meeting; the Windows and Linux code paths.

**Reflection:**
- The permission check up front decided the design. With AppleScript, the first tick would have thrown a macOS permission dialog from a background launch agent: confusing, and easy to deny forever.
- I took "around" out of the default meeting list before committing, because a substring match on a common word could mute prompts by accident. Substring matching is convenient, but the list needs to be specific.

**Follow-ups:**
- Browser-based meetings (Meet in Chrome) would need window titles. Possible later behind an opt-in.
- Log which signal released each prompt (idle, switch, commit) in the history, to tune `switch_after_minutes`.

---

## T-12: Claude makes the follow-up calls (2026-12-05)

**What changed:**
- With Claude mode on and `judge_followups = true`, pressing Send on a start/checkin/later/progress/wrapup answer runs a one-off `claude -p` (`claude_writer.Judge`).
  - It returns `needs_when`, `not_done` and up to 3 `tasks`.
  - `process_answer(..., judged=…)` uses those in place of `lacks_when`/`sounds_not_done`.
  - Spotted tasks go into a new "suggest" stage, where you edit and Add them, or say No thanks.
- The popup shows "Sam is reading…" while it waits. After `judge_wait_seconds` (8), or on any failure, the regex rules decide as before.
- Journal entries note "Follow-ups chosen by Claude".

**How I approached it:**
- The key constraint was latency. Follow-ups appear in the same popup straight after Send, so unlike T-11 nothing can be written ahead. I kept the Tk loop free (`Popen`, polled with `root.after(250)`) and capped the wait.
- Before committing, I ran five real answers through both the regex rules and Claude to see whether it was worth it:
  - "Mostly, the date columns still come out as numbers": the regex missed *not done*; Claude caught it.
  - "Writing tests. Oh and I must remember to renew the domain": Claude suggested "Renew the domain".
  - It agreed with the regex where the regex was right ("Finish the parser" has no time; "Call the bank when they open at 2" has one).
  - Five calls in parallel took 8 s.

**Decisions:**
- **Suggest tasks, never add them silently.** A wrong guess written into `tasks.md` would be clutter that Sam then nags about. Prefilling an editable box keeps the user in charge, at the cost of one extra click.
- **A separate, unsaved call** (`--no-session-persistence`), not the day's writer conversation. Classification output would clutter Sam's thread, and the two shouldn't block each other.
- **Same safety flags as T-11** (no tools, MCP or settings) and a conservative instruction ("when unsure, say false").
- **Judging lives in `process_answer`** through an optional dict, so the rule logic, including the "one round of follow-ups" limit, stays in one tested place. `ui.py` only waits and passes it through.
- **Obligation words are stripped from suggestions** with the existing `prompts.positive`, and tasks already on the list or just added with `+` are filtered out.
- **On by default when Claude mode is on.** It's only useful with Claude, and it degrades to the old behaviour.

**Checked:**
- 24 tests pass, 2 new: judged follow-ups override the regex both ways, suggestions are cleaned and de-duplicated, `+` tasks aren't repeated, judgement parsing, and the command is unsaved.
- 5 real calls compared with the regex (above).
- *Not verified:* the waiting stage and suggest stage in a real popup.

**Reflection:**
- Comparing against the regex on real-sounding answers was quick and answered "is this worth 4–8 s?" better than guessing. The "Mostly…" case is exactly the kind of answer the WOOP follow-up is for.
- Claude also suggested "Email Priya the draft" when it was part of today's plan, not a separate task. Harmless with the suggest-and-confirm design, but it's why silent adding would have been wrong.

**Follow-ups:**
- If the wait feels long in practice, try `model = "haiku"` for the judge only (a separate `judge_model` setting).
- T-05's comparison could also compare judged vs regex follow-ups, using the journal note.

---

## T-06: Friday week review (2026-12-05)

**What changed:**
- New `weekly` kind with its own questions (work and weekend versions).
- `week_summary()` in `buddy.py` reads back the week of the same mode: each day's plan, "Ticked off" and "Added task" notes from the journal, answered/total check-ins from the T-07 history, and the week's thoughts from `doubts.py` (noted, sorted or let go, rated worries that came true).
- The popup shows the summary in a shaded block above the question (`Card.question(summary=…)`).
- Windows can now be limited to some days (`days = ["Fri"]`). Friday's 17:15 slot is `weekly`; Mon–Thu keep `review`. At the weekend, Saturday has `review` and Sunday `weekly`.
- New command: `buddy.py week`.

**How I approached it:**
- T-06 came after T-07 on purpose: the "N of M check-ins answered" line uses the history T-07 started writing.
- First question: where does a Friday-only prompt come from? The schedule had no per-day windows. The smallest change was an optional `days` list on a window, which is also generally useful.
- The summary reuses what's already in the journal: plans from `todays_answers`, and the notes `process_answer` already writes ("Ticked off: …", "Added tasks: …"). No new bookkeeping.

**Decisions:**
- **Friday's review *becomes* the week review, rather than being added.** Adding one at 17:00 would collide with the wrap-ups under the 25-minute minimum gap, and two reflective prompts back to back would be one too many.
- **Mode-aware.** Monday–Friday for work, Saturday–Sunday for the weekend. The weekend summary doesn't drag the work week back in on Sunday evening, which matches T-10's intent.
- **Pure function, summary shown in the popup.** `week_summary` lives in `buddy.py` with no UI, so it's tested directly. `ui.py` only displays it. Claude-written weekly questions get the same summary above them, and the Claude hint for `weekly` says so.
- **`weekly` is an anchor kind**, so easing off (T-07) never drops it.
- **No "you" judgement in the summary.** Counts and quotes only. The question asks for the reflection, with a "when" for next week's first step.

**Checked:**
- 22 tests pass.
  - New `test_week_summary`: plans, ticked, added count, answered ratio, worries noted and came true, Saturday entries excluded from the work week, and a separate weekend summary.
  - Schedule tests now check that Friday ends with `weekly` and Thursday with `review`.
- `buddy.py week` on the real journal shows today's weekend plan and a thought.
- `buddy.py preview weekly` shows the wording.
- *Not verified:* how the shaded summary block looks in the Tk popup. I didn't pop a window on your screen during the loop.

**Reflection:**
- Moving `day_section` out of `todays_answers` made the summary short. The Claude writer has its own near-copy (`day_entries`), which could now share it. That's left alone to keep this commit to one task.
- Two existing tests broke because they used Friday as "a normal day". Switching them to Thursday and asserting the Friday behaviour explicitly made the change visible in the tests.

**Follow-ups:**
- Let `claude_writer.day_entries` reuse `buddy.day_section`.
- The summary could include the T-07 friction number if easing off kicked in that week.

---

## T-07: Track skips and snoozes, and ease off when they rise (2026-12-05)

**What changed:**
- Each scheduled prompt's outcome is appended to `.buddy-history.jsonl` (git-ignored). Each line holds the time, kind, mode, status, who wrote the question, and for start/later answers whether the plan had a time in it.
- `friction()` scores the last 7 days of the same mode: (skips + misses + ½ snoozes) / prompts, or None under 8 prompts.
- `ease_off_share()` turns that into a share of mid-day prompts to drop (⅓ at 50%, ½ at 70%). `build_schedule(drop_share=…)` drops them, keeping the start, wrap-up and review anchors.
- New command: `buddy.py stats [days]`, a table by mode and by writer.
- `buddy.py schedule` says when Sam is easing off.
- New config settings: `ease_off` and `ease_off_at`.

**How I approached it:**
- Order for the loop: T-07 first, because it creates the data that T-05 (Claude vs templates) needs, and nothing else depends on it.
- I looked at where outcomes are known. `ask()` knows answered/skipped/snoozed and who wrote the question. `_tick` knows missed. So logging happens in those two places, behind a `scheduled=True` flag so that `buddy.py ask` tests don't pollute the numbers.

**Decisions:**
- **A separate JSONL history, not the journal or state file.** The state file is replaced every day, and the journal doesn't record snoozes or misses. Append-only lines are cheap and survive crashes.
- **Snoozes count half.** A snooze often means "not right now", not "go away". A snooze that's later answered shouldn't look like a skip.
- **"Done for today" counts as answered**, and the prompts it cancels aren't logged. Choosing to stop isn't friction.
- **Anchors never drop.** Start, wrap-up and review carry the strongest evidence (plans with a when, a short daily reflection). Easing off thins the check-ins in between.
- **Recovery is automatic.** Fewer prompts means fewer chances to skip, so friction falls and the full schedule returns. No extra state is needed.
- **Per mode.** A rough weekend doesn't thin Monday.
- **Tracking whether plans have a time**, recorded when start/later answers come in, gives T-05 its second measure without parsing the journal later.

**Checked:**
- 21 tests pass. The new test covers friction maths with snoozes, ignoring today, too-few-prompts, the ease-off thresholds and switch, anchors surviving `drop_share=1.0`, and the stats report.
- `buddy.py stats` with no history prints a clear message.
- *Not verified:* a live week of data. The history starts filling from today.

**Reflection:**
- Two test slips: an invalid date (31 Nov) and an assertion that assumed both wrap-ups survive the minimum gap. Then a real bug the test caught: `stats()` had no upper date bound. Writing the test from "what would a week look like" found it.
- Easing off only happens when a new day's schedule is built, so it reacts the next day, not mid-day. That's the right pace for a habit tool.

**Follow-ups:**
- T-05 can now be judged from `buddy.py stats` after two weeks.

---

## T-10: Weekend mode for personal tasks (2026-12-05)

**What changed:**
- A `[weekend]` section in `config.toml` (on, Sat/Sun, 10:00–19:00, four windows, `personal.md` task list).
- `Config.for_day(date)` returns the weekend profile on those days and the work settings otherwise.
- `prompts.py` gains a weekend question bank, openers and stakes (`BANKS`), chosen by `ctx["mode"]`.
- The Claude writer gets a weekend version of Sam's instructions, and its week recap only includes days of the same type.
- `State.today` rebuilds an empty schedule on the same day, so a config change takes effect without waiting for tomorrow.
- 2 new tests; 1 old test updated.

**How I approached it:**
- Checked first that T-10 didn't depend on an unfinished task. It doesn't: it only touches the schedule, config and prompt bank.
- Rather than threading a mode flag through every call, I made the weekend a *copy of the config* with different windows, hours and task file. Everything downstream already takes a `Config` (schedule, tasks, context, journal, Claude writer), so it all switched with almost no other changes.

**Decisions:**
- **A profile, not a new kind.** The weekend reuses the seven kinds and the same `{field}` placeholders, so follow-ups, `+` tasks, `?` thoughts and the reality check all work unchanged. Only the wording and the schedule differ.
- **`for_day` always derives from the work settings** (`base`). Otherwise an app started on a Saturday would keep the weekend settings into Monday. `App.cfg` is now a property that calls `for_day` for today, and the Claude writer is handed it each tick.
- **Separate personal task list.** Weekend `+` lines go to `personal.md` (git-ignored, user data), so work tasks don't show up on Saturday and errands don't show up on Monday.
- **Tone.** A friend, not a colleague: no `{stakeholder}`/`{project}`, "no pressure" and "rest counts too" as the rare last line (a third of the weekday chance), and questions that treat rest as a valid answer. The "when / first step" structure is kept, because that's the strongest finding.
- **Fewer prompts.** 4 instead of 10, with the two mid-day ones waiting for a break.
- **Claude's recap is filtered by day type.** On Saturday it had been quoting Friday's XLS work. Now a weekend session only sees weekend days, and Monday's only sees work days.
- **Empty schedule rebuilt the same day.** Today's empty Saturday schedule was already cached in the state file, so turning weekends on wouldn't have shown until next week. It only saves when the rebuild finds something, so a quiet day doesn't rewrite the file every tick.

**Checked:**
- 19 tests pass. They check the weekend profile, switching back on Monday, the schedule, no stakeholder/project words across 280 weekend prompts, the personal task list, and weekend off.
- `buddy.py schedule` today now lists 4 weekend prompts.
- `buddy.py preview` shows the new wording.
- Two real `buddy.py claude` calls gave light, personal questions with no work references.
- *Not verified:* the running launchd app. It loaded the config at start, so it needs a restart to see `[weekend]`.

**Reflection:**
- Treating the weekend as "the same app with a different config" kept this to about 150 lines, most of them question text.
- My first schedule check was muddled; I rewrote it to one line once `for_day` swapped `weekdays` too.
- I also nearly made `State.today` save every 20 s on empty days. Thinking about what the tick loop does to the state file caught it.
- CLAUDE.md arrived mid-task. Its rules (commit when done, tokens line, progress entry) now shape how tasks finish.

**Follow-ups:**
- Restart the launch agent to pick up `[weekend]`.
- Possibly a Sunday-evening "what's one thing for Monday?" prompt, tying into T-06's weekly review.

---

## T-11: Explore how Claude might write the prompts (2026-12-05)

**What changed:**
- New `claude_writer.py`. After each answer, it runs `claude -p` in the background to write the next scheduled question, and stores it in the state file.
- `ui.py` uses the stored question when that prompt fires, if it's still current. Otherwise it uses a template.
- One Claude session per day: `--session-id` on the first call, `--resume` after that.
- New `[claude]` section in `config.toml`, off by default.
- New command: `buddy.py claude [kind]`.
- 5 new tests in `tests/test_claude_writer.py`.

**How I approached it:**
- Compared five designs in chat: live at popup time, written ahead, Claude writes templates, Claude rewords templates, Claude makes the follow-up calls. Recommended "written ahead".
- Tristan chose to run it through the Claude Code CLI so it uses his plan, and asked about keeping one conversation going.
- Before writing code, I checked the CLI's `--help` and made two real calls: one to see the JSON shape (`structured_output`), and one to confirm `--resume` keeps history.

**Decisions:**
- **Written ahead, not live.** Your context only changes when you answer, so a question written just after an answer is still current hours later. The popup never waits; a call took 3.5–5 s.
- **Polled from the tick loop.** `subprocess.Popen`, checked on each 20 s tick, rather than threads. Tk isn't thread-safe and the tick already exists.
- **Staleness check.** A prepared question is used only if it was written after the last answer (`last_answer_at`) and for the same schedule slot. A snoozed prompt puts its question back.
- **One conversation per day, not per week.** Within a day the history is small and helps Sam follow a thread. A week would grow, get auto-compacted, and one broken session would spoil every later question. The journal stays the long-term memory: each new day's session starts with the week so far.
- **A plain writer.** `--tools ""`, `--strict-mcp-config`, `--disable-slash-commands`, `--setting-sources ""`, and Sam's own `--system-prompt`. It runs in `.sam-claude/` so it can't act on anything and stays out of the project's Claude Code history.
- **Not `--bare`.** It may skip the saved login.
- **Structured reply.** Opener, question and "about" through `--json-schema`. "about" names the offered task or worry the question asks about. It becomes a synthetic template (`claude:{task} …`), so the existing `process_answer` still ticks tasks, rewords avoid-tasks and logs reality checks. No changes there.
- **Same checks as the templates.** A reply is rejected if it's empty, too long, asks more than two questions, or uses controlling words. Then the template is used.
- **Privacy default.** `mind`/`parked` entries and "On my mind" notes are filtered out unless `share_doubts = true`.
- **A/B built in.** Each schedule slot is assigned to Claude or a template once (`ab_split`), and Claude's entries are labelled in the journal, so T-05 can compare.

**Checked:**
- 18 tests pass.
- Real calls on the plan: `buddy.py claude start/checkin/wrapup` against the real journal produced on-rule questions quoting earlier answers.
- In a scratch copy: write ahead, answer, write again. The second call resumed the same session, sent only the new entry, and asked about "openpyxl" and the date columns from the answer.
- *Not verified:* a full day in the running app with real popups; behaviour when logged out; the 90 s timeout path.

**Reflection:**
- Making real CLI calls first paid off. The output shape (`structured_output`, not `result`) and the flags (`--setting-sources ""`, `--tools ""`) came from the tool itself, not from memory.
- Two snooze bugs were caught while wiring it in, before the tests: the "written by Claude" note was being logged as a stray entry, and the prepared question was lost. Thinking through each exit path of `ask()` is worth doing every time.
- Claude sometimes guesses the time of day ("Lunch is probably over") from the scheduled time. Harmless, but the prompt could say "don't guess what they've been doing" if it grates.
- Fixing the A/B split per schedule slot makes the comparison fair, but needs a couple of weeks of data before it means anything.

**Follow-ups:**
- T-05 (run the A/B, then decide).
- T-12 (Claude makes the follow-up calls).
- A small report of skips and snoozes by writer would make T-05 easy (overlaps T-07).

---

## T-04: Time mid-day prompts to natural breaks (2026-12-05)

**What changed:**
- New `idle.py` reads seconds since the last keyboard or mouse input.
- Windows can set `on_break = true`. When one of those prompts is due, `ready_to_ask` in `buddy.py` holds it until input pauses for `break_idle_seconds` (45), or until `break_wait_minutes` (15) have passed.
- `ui.py` checks this on each 20-second tick.
- The six mid-day windows in `config.toml` are marked. The README and research doc are updated.

**How I approached it:** I read the scheduler (`build_schedule`), the state file, and the tick loop in `ui.py` first. The tick already polls every 20 seconds, so "wait for a break" could be one extra check before a prompt fires. No new timer or thread was needed. I first checked that `ioreg` gives `HIDIdleTime` on this Mac, then wrote the detector.

**Decisions:**
- **Signal:** I used a pause in input as the stand-in for a "natural break". The research (Iqbal & Bailey) is about breakpoints between subtasks, and an input pause is the cheapest proxy for that. App switches or a commit would be closer, but need more platform-specific code (T-08).
- **Detecting idle time without dependencies:** macOS uses `ioreg`, Windows uses `GetLastInputInfo` through ctypes, and Linux uses `xprintidle` or GNOME's Mutter idle monitor through `gdbus`. Any failure returns `None`, which means "fire on time" (R13). I passed over `pynput` and similar libraries, because R12 rules out extra packages.
- **Per window, not global:** start, wrapup and review are anchored to times of day, so waiting would weaken them. Only the mid-day kinds wait.
- **Always give up eventually:** if Sam waited forever, continuous typing would mean no check-ins at all. I capped the wait below `stale_after_minutes` so a waiting prompt is never dropped as stale.
- **The 45-second default** is a guess. Shorter values fire during normal reading pauses, and longer ones rarely trigger mid-task.
- **Testable logic:** I kept the decision in a pure function (`ready_to_ask`) so it can be unit-tested without tkinter or real idle time.

**Checked:**
- 13 tests pass, 3 of them new: schedule flags, the decision table, and that the detector never raises.
- `idle.py` returns a sensible value on macOS.
- *Not verified:* a real popup waiting for a pause, and the Windows and Linux code paths.
- A schedule created before the change has no `on_break` flag, so it fires on time until the next day.

**Reflection:**
- Reading the tick loop before designing kept this small: about 50 lines plus the detector.
- I nearly added a redundant `save()` next to `set_last`, which already saves. I spotted and removed it.
- I also wrote a citation link into the README that I couldn't verify, and took it out. Next time, cite only sources already in the research doc.
- Whether 45 s / 15 min feels right can only be found by using it for a few days.

**Follow-ups:**
- T-08 (better break signals).
- Possibly log how long each prompt waited, to tune the defaults.

---

## T-03: Research summary and design notes (2026-12-05)

**What changed:** added `docs/standup-buddy-research.md` and committed it (e59fcb0).

**How I approached it:** I read the research doc against the README and code to check they agreed, then committed the doc unchanged.

**Reflection:** the doc's "ideas not built" list became the starting backlog for this PRD.

---

## T-01, T-02 (before this log)

These were built before the progress log existed; see commits d0d0bc4 and 33aad42.
