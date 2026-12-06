# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Workflow rules

- **Commit after every task or change.** When a task is finished and tests pass, commit it straight away. You don't need to ask first. Use one commit per task, and don't batch unrelated changes together.
- **Log tokens in the commit message.** Run `python3 scripts/tokens.py` just before committing and add its output line (`Tokens: … in, … cache read, … cache write, … out`) above the `Co-Authored-By` trailer. It counts this project's session usage since HEAD's commit time. If it prints `unknown`, write that rather than guessing.
- Tasks are tracked in `docs/PRD.md` (IDs like `T-04`). When a PRD task is finished, add an entry at the top of `docs/progress.md` using the template there. Write mostly about *how* it was done: approach, decisions, what was checked, reflection, follow-ups. Commit that entry with the change.

## Commands

The project uses only the standard library: Python 3.11+ with tkinter, and no pip installs. The exceptions are optional extras that must degrade gracefully: the `claude` CLI (`claude_writer.py`) and `rumps`/`pystray` (`tray.py`, its own process). pytest isn't installed, so use unittest.

```bash
python3 -m unittest discover -s tests                                  # all tests
python3 -m unittest tests.test_buddy.BuddyTest.test_ready_to_ask_waits_for_a_break   # one test
python3 buddy.py preview        # sample questions for every kind, no popup
python3 buddy.py ask wrapup     # show one popup now
python3 buddy.py schedule       # today's random times + parked thoughts
python3 buddy.py                # run the scheduler loop
python3 idle.py                 # print current input-idle seconds
```

## Architecture

- **`buddy.py`** holds the core logic with no UI, plus the CLI (`main`). `Config.load` reads `config.toml`, where each `[[window]]` becomes a `Window`. `build_schedule` picks random times in each window, respecting `min_gap_minutes`. `State` persists to `.buddy-state.json`: today's schedule, pause, recently used templates, and last status (for "welcome back"). Journal I/O writes one file per ISO week (`journal/YYYY-Www.md`). `tasks.md` handles the checklist. `build_context` builds the dict that fills prompt placeholders. `process_answer` parses an answer (`+` lines become tasks, `?` lines become doubts) and returns an `Outcome` that says which follow-up to ask.
- **`prompts.py`** is pure text generation. Templates use `[a|b|c]` choices and `{field}` placeholders. A template whose fields are missing from the context is skipped (`usable`). `compose(kind, ctx, rng, avoid)` returns opener + question + stakes. Heuristics such as `lacks_when`, `sounds_not_done` and `positive` (which rewrites obligation and avoidance wording) decide follow-ups.
- **`doubts.py`**: `Doubts` stores nagging thoughts in `.doubts.json` and re-renders `doubts.md` from it on each save. Modes are park, count, rate and note.
- **`ui.py`** holds the tkinter `App`/`Card`. `App._tick` polls the schedule. Windows with `on_break` wait until `idle.idle_seconds()` ≥ `break_idle_seconds`, up to `break_wait_minutes` (`buddy.ready_to_ask`). Stale prompts are dropped. The UI calls into `buddy`/`doubts` and keeps no logic of its own.
- **`idle.py`** finds input-idle time and the frontmost app per platform (macOS `ioreg`, Windows `GetLastInputInfo`, Linux `xprintidle`/GNOME). It returns `None` and never raises when idle time isn't available. Callers then fire on time.

Tests (`tests/test_buddy.py`) copy the real `config.toml` into a temp dir and pass explicit `datetime`/`random.Random` values. Keep new logic in `buddy.py`/`prompts.py`/`doubts.py` so it can be tested the same way, not in `ui.py`.

## Conventions

- Prompt wording follows the evidence-based principles in `docs/PRD.md` and `docs/standup-buddy-research.md`. Avoid "must/should" and guilt. Plans should ask *when* and *what first*. Wording varies, and the last 15 templates aren't repeated.
- Generated user data is git-ignored: `journal/`, `tasks.md`, `personal.md`, `.buddy-state.json`, `.doubts.json` and `doubts.md`. Don't commit it. The app creates the task lists when they're missing (`ensure_tasks_file`).
