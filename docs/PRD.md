# Standup Buddy: product requirements

Last updated: 2026-12-05

## Problem

Working alone, or without a team that checks in, makes it easy to drift. Plans
stay vague, unfinished work leaks into everything else, and worries go round and
round without being dealt with. A real standup helps, but it only happens once a
day and needs other people.

## Goal

A faux colleague, "Sam", who checks in a few times a day at unpredictable
moments. Sam asks short, supportive questions that turn vague intentions into
concrete plans, notice progress, and take the sting out of nagging thoughts. Sam
leaves a written record you can look back on.

### Success looks like

- You answer most prompts rather than skipping or snoozing them.
- Plans in the journal more often say *when* and *what first*.
- The weekly journal is useful to read back on Friday.
- Nagging thoughts get parked, counted or reality-checked instead of carried around all day.

### Not goals

- Team features, syncing or a server. It runs locally for one person.
- Time tracking or productivity scoring.
- Anything that needs packages beyond the Python standard library and tkinter.

## Users

One person working at a computer who wants gentle structure through the day:
freelancers, remote workers, people with ADHD-style focus patterns, anyone
without a regular standup.

## Principles

Each one comes from the evidence in [standup-buddy-research.md](standup-buddy-research.md).

1. **Ask "when" and "what first".** If-then plans are the strongest finding.
2. **Write it down, to someone.** Monitoring works better when recorded or reported.
3. **Supportive, never controlling.** No "you should"; obligation words are stripped.
4. **No guilt after a miss.** The next prompt welcomes you back.
5. **Vary the wording, keep prompts few.** Repeated reminders stop working.
6. **Don't interrupt mid-flow when it can wait.** Ask at natural breaks.
7. **Treat it as an experiment.** Effects are small to moderate; make everything easy to change.

## Requirements

### Scheduling

- R1. Prompts fire at random times inside configured windows, at least `min_gap_minutes` apart.
- R2. Missed prompts (laptop asleep) fire only if recent; older ones are dropped.
- R3. Snooze, skip, pause for a time, and "done for today" are always available.
- R4. Windows marked `on_break` wait for a pause in input, up to a limit.

### Questions

- R5. Seven kinds: start, checkin, later, progress, wrapup, review, mind.
- R6. Templates with choices and placeholders; templates that can't be filled are skipped; recent questions aren't repeated.
- R7. At most one round of follow-ups: "when?" for timeless plans, "what got in the way?" for "not yet".
- R8. Sam refers back to earlier answers, open tasks and today's worries.

### Records

- R9. One markdown journal file per ISO week, one heading per day, one entry per prompt.
- R10. `tasks.md` checklist: add with `+`, tick by answering "done", reword avoid-style tasks positively.
- R11. `doubts.md`: each thought is parked, counted, rated or noted, with an optional positive version.

### Platform

- R12. Python 3.11+ standard library and tkinter only; works on macOS, Windows and Linux. Optional extras (the `claude` CLI, a tray package) may add features, but the app must work fully without them.
- R13. Every feature that can't work on a platform falls back to the plain behaviour.

### Weekend

- R14. Weekend days use their own profile: hours, windows, a personal task list, and a friend's tone that never mentions work. It can be switched off.
  - Thoughts are not split by mode: one `doubts.md` covers the whole week, weekdays and weekend. A worry doesn't keep office hours, and a thought parked on Sunday until Monday morning still comes back. So the week's thoughts appear in both the work and the weekend summary, on purpose. Tasks stay separate (`tasks.md` vs `personal.md`).

## Tasks

Add a task by giving it the next ID and a one-line description. Keep it
unticked until it's done, and when it's finished, tick it and add an entry for
it in [progress.md](progress.md).

Format: `- [ ] T-NN: what it is (requirement IDs)`

### Done

- [x] T-01: Random-time check-in popups with a weekly markdown journal (R1–R3, R5, R9)
- [x] T-02: On-my-mind tracking, follow-up questions and positive task wording (R7, R8, R10, R11)
- [x] T-03: Research summary and design notes in `docs/`
- [x] T-04: Time mid-day prompts to natural breaks in keyboard and mouse input (R4, R13)
- [x] T-06: Friday weekly review that reads the week's journal and `doubts.md` back to you (R9, R11)
- [x] T-07: Track skip and snooze rates, and send fewer prompts when they rise (R3)
- [x] T-12: Let Claude make the follow-up calls the regexes make now: plan with no time, "not yet" answers, tasks in free text (R7, R10)
- [x] T-08: Better break detection: app switches, a meeting ending, a git commit (R4)
- [x] T-09: Show the next check-in time on screen: a small always-on-top status strip with a quick menu, since a real tray icon isn't possible with the standard library (see T-13) (R3)
- [x] T-13: A real menu-bar / tray icon as an optional extra (`rumps` on macOS, `pystray` + `pillow` elsewhere), falling back to the status strip (R3, R12)
- [x] T-14: "Show summary" in the menu-bar and strip menus: a read-only card with today's plan and answers, then the week so far (`week_summary`), for the current mode (R3, R9)
- [x] T-15: "Show tasks" in the menu-bar and strip menus: a card listing open tasks from today's list (`tasks.md`, or `personal.md` at weekends): tick items, add one, or open the file; saved together (R3, R10)
- [x] T-10: Weekend mode: a separate set of prompts and windows for personal tasks on Saturday and Sunday, with its own tone and task list (R1, R5, R6, R10, R14)
- [x] T-11: Explore how Claude might write the prompts; built a prototype that writes the next question ahead through the Claude Code CLI, one conversation per day (R6, R12, R13)

### To do

- [ ] T-16: Task triage: Sam walks you through the open list one item at a time (done / still on / drop / reword), to compare with just showing the list (T-15) and see which gets more tidying done (R3, R10)
- [ ] T-05: Optional LLM mode: run the T-11 prototype with `ab_split = 0.5` for two weeks, compare skips, snoozes and plans-with-a-when against templates, then keep, tune or drop it (R6, R13)
