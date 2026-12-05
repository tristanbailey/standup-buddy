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
