# Standup Buddy

A faux colleague ("Sam") who pops up at random times inside set windows during your working day. Sam asks:

- what you're doing
- what's next, and when
- whether things are done
- what's left as the day ends
- what you achieved
- what's taking up space in your head

Answers go into one markdown file per week. Nagging thoughts go into `doubts.md`, together with what you chose to do with each one.

No dependencies: Python 3.11+ with tkinter. Two optional extras: the `claude` CLI (Claude writes the questions) and `rumps`/`pystray` (a menu-bar icon).

## How it works

| Piece | What it does |
|---|---|
| **Windows** (`config.toml`) | Each `[[window]]` has a kind, a start/end time and a count. Every morning the app picks random times inside each window, at least `min_gap_minutes` apart. A narrow window (09:00–09:20) gives "around a set time". A wide one gives "sometime this morning". |
| **Natural breaks** | A window with `on_break = true` doesn't interrupt you mid-flow. When its time comes, Sam waits until you've stopped typing and moving the mouse for `break_idle_seconds` (45 s), up to `break_wait_minutes` (15), then asks anyway. Set on the mid-day check-ins; the kick-off, wrap-up and review stay on the clock. Idle time is read from `ioreg` on macOS, `GetLastInputInfo` on Windows, and `xprintidle` or GNOME's idle monitor on Linux; if none is available, prompts fire on time. Other signs of a break also count: switching app after 10+ minutes in one, leaving a meeting app, or a git commit in a repo listed in `watch_repos`. While a meeting app (Zoom, Teams, Webex, FaceTime…) is in front, *no* prompt pops up until it's about to go stale. The front app comes from `lsappinfo` on macOS (no permissions needed), the window title on Windows, and `xdotool` on Linux. |
| **Weekend** | On the days in `[weekend]` (Saturday and Sunday), Sam switches to a lighter profile for personal things: errands, jobs around the house, plans and rest. It has its own hours (10:00–19:00), four windows, its own question bank, and its own task list (`personal.md`). Sam asks as a friend, never mentions work, and rest counts as a good day. Set `enabled = false` under `[weekend]` for no weekend prompts. |
| **Easing off** | Every scheduled prompt's outcome (answered, skipped, snoozed, missed) goes in `.buddy-history.jsonl`. If over the last 7 days more than half were pushed away (skips and misses, plus half of snoozes), Sam leaves out a third of the mid-day prompts, or half if it's well over. Kick-off, wrap-up and review always stay. `python3 buddy.py stats` shows the numbers; `ease_off = false` turns it off. |
| **Status strip** | A small strip in the top-right corner shows the next check-in ("Sam · Next: progress ~14:36 · at a break"), or that you're paused. Click it for: ask me now, on my mind, pause 1 hour, done for today, hide until tomorrow. Turn it off with `show = false` under `[status]`. |
| **Menu-bar icon (optional)** | With `tray = true` and the package installed (`pip install rumps` on macOS, `pip install pystray pillow` on Windows/Linux), a menu-bar or tray icon replaces the strip. It shows "Sam 14:36" and has the same menu. It runs as its own small process (`tray.py`) and sends clicks to the app through `.buddy-commands.jsonl`. Without the package, the strip is used. To keep the strip as well, set `strip_with_tray = true`. `python3 tray.py --check` says which you'll get. |
| **Kinds** | `start` (plan, when, first step) · `checkin` (what now) · `later` (what's next, and when) · `progress` (is it done?) · `wrapup` (N minutes left, what's left?) · `review` (what you achieved, what worked, reality check) · `weekly` (the week read back, then what went well and what to change) · `mind` (what's in your head?). A window can be limited to some days with `days = ["Fri"]`. |
| **Week review** | On Friday the end-of-day prompt is `weekly`. Above the question, Sam reads your week back: each day's plan, tasks ticked off and added, how many check-ins you answered, and what happened to the week's worries. At the weekend the same happens on Sunday evening, for the weekend. `python3 buddy.py week` prints it any time. |
| **Prompts** (`prompts.py`) | Each prompt is an optional opener, a question, and an optional line about who needs your part. Templates use `[a\|b\|c]` choices, so each kind has hundreds of phrasings. The last 15 questions used aren't asked again. |
| **Memory** | Sam refers back to what you said earlier today, open tasks, and the day's worries. |
| **Follow-ups** | A plan with no time in it gets a second question: "When will you start, and what's the first step?" A "not yet" answer gets "What got in the way?", then "If that happens again, what will you do?" At most one round of follow-ups per prompt. |
| **Tasks** (`tasks.md`) | An optional `- [ ]` checklist, created on first run and kept out of git. Start a line of any answer with `+` to add a task. "Need to / don't forget to / should" is stripped automatically. Tasks about avoiding something ("Stop checking Slack") get a question: what will you do instead? |
| **On my mind** (`doubts.md`) | Start a line with `?`, press **On my mind…**, answer a `mind` question, or run `python buddy.py mind`. Then pick how to handle the thought (see below). |
| **Journal** | `journal/2026-W49.md`: a heading for each day and one entry per prompt. Each entry holds Sam's questions, your answers, and notes such as tasks added or reworded and thoughts parked. |

### Taking the power out of a nagging thought

Each thought gets one treatment, chosen by you:

- **Park it until 16:00.** Sam brings it back at that time and asks "one thing you can do about it, or can you let it go?" You answer with Sorted, Let it go, or Park again. Until then you don't need to keep carrying it.
- **Count it.** Each time it comes back, pick it from the "same as before?" list to add one to the tally. Once a thought reaches 3, Sam asks whether it's worth booking ten minutes to deal with it properly.
- **Rate it.** How likely is it (0–10)? How bad would it be (0–10)? What would you do if it happened? At the end of the day Sam asks what actually happened. `doubts.md` keeps a running score: "2 of 9 rated worries came true."
- **Just note it.** Naming a thought is often enough.

Any of these can include a **positive version**: what you'll do instead ("Send Priya the outline early" rather than "the client will hate it").

### The popup

The main question has these buttons:

- **Send** (Ctrl/⌘+Enter) saves your answer.
- **Snooze** asks again in 10 minutes. Closing the window or pressing Esc also snoozes.
- **Skip** logs the entry as skipped.
- **On my mind…** opens the thought form.
- **Done for today** cancels the rest of today's prompts.

After a skip or a missed check-in, the next prompt starts from scratch with no guilt ("No worries about earlier…"). If your computer was asleep, only the most recent missed prompt fires, and only if it's less than 30 minutes late.

## Setup

```bash
python3 buddy.py preview          # sample questions for every kind (no popup)
python3 buddy.py ask wrapup       # try the popup now
python3 buddy.py mind             # note a nagging thought (bind this to a hotkey)
python3 buddy.py schedule         # today's random times, plus parked thoughts
python3 buddy.py week             # the week so far, read back
python3 buddy.py stats            # answered / skipped / snoozed, by mode and by who wrote the question
python3 buddy.py                  # run (leave it running all day)
python3 buddy.py pause 2h         # or: pause today / pause 45m;  resume
python3 buddy.py claude checkin   # have Claude write one question now (needs the claude CLI)
```

Edit `config.toml` first. Set your name, the colleague's name, who they report to (`stakeholder`), the project, your working hours, and the windows.

**tkinter:**
- **macOS (Homebrew):** run `brew install python-tk`.
- **Ubuntu/Debian:** run `sudo apt install python3-tk`.
- **Windows:** the python.org installer already includes it.

### Start it automatically at login

**macOS:** save this as `~/Library/LaunchAgents/com.standup-buddy.plist`. Replace `YOU` with your username, and the Python path with the output of `which python3` (`/opt/homebrew/bin/python3` on Apple Silicon Homebrew, `/usr/local/bin/python3` on Intel). launchd starts jobs with a bare `PATH`, so add the folder that holds `claude` (`dirname $(which claude)`) if you use the Claude mode.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.standup-buddy</string>
  <key>ProgramArguments</key><array>
    <string>/opt/homebrew/bin/python3</string>
    <string>/Users/YOU/standup-buddy/buddy.py</string>
  </array>
  <key>WorkingDirectory</key><string>/Users/YOU/standup-buddy</string>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>/Users/YOU/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
  <key>StandardOutPath</key><string>/Users/YOU/Library/Logs/standup-buddy.log</string>
  <key>StandardErrorPath</key><string>/Users/YOU/Library/Logs/standup-buddy.log</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict></plist>
```

Then load it, and check it's running (look for a `pid`):

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.standup-buddy.plist
launchctl print gui/$(id -u)/com.standup-buddy | grep -E "state|pid"
```

To reload after editing the file, run `launchctl bootout gui/$(id -u)/com.standup-buddy` first. If it won't start, check `~/Library/Logs/standup-buddy.log`.

**Windows:** press Win+R and enter `shell:startup`. In that folder, create a shortcut to `pythonw.exe C:\path\to\standup-buddy\buddy.py`. Using `pythonw` means no console window opens.

**Linux (GNOME/KDE etc.):** create `~/.config/autostart/standup-buddy.desktop`:

```ini
[Desktop Entry]
Type=Application
Name=Standup Buddy
Exec=python3 /home/YOU/standup-buddy/buddy.py
```

## Research behind the design

| Design choice | Evidence |
|---|---|
| Ask "when" and "what's the first step"; follow up on plans with no time in them | If-then plans: d = 0.65 across 94 studies ([Gollwitzer & Sheeran 2006](https://cancercontrol.cancer.gov/brp/research/constructs/implementation-intentions)) |
| Frequent check-ins, written answers, reported to "someone" | Progress monitoring: d = 0.40 across 138 studies, stronger when recorded or reported ([Harkin et al. 2016](https://eprints.whiterose.ac.uk/id/eprint/87431/)) |
| "What do you need to do later, and when?" | Making a plan stops unfinished goals intruding on current work ([Masicampo & Baumeister 2011](https://pubmed.ncbi.nlm.nih.gov/21688924/)) |
| Celebrate small wins in the review | Progress on meaningful work was the strongest predictor of a good workday, from 12,000 diary entries ([Amabile & Kramer](https://www.library.hbs.edu/working-knowledge/how-small-wins-unleash-creativity)) |
| End-of-day "what worked, what would you change?" | Short daily reflection improved performance via self-efficacy ([Di Stefano et al.](https://papers.ssrn.com/abstract=2414478)) |
| Point at what's done early in the day, at what's left late in the day | Small-area hypothesis ([Koo & Fishbach 2012](https://ideas.repec.org/a/oup/jconrs/doi10.1086-663827.html)) |
| Sam needs your part | People persist longer when a partner relies on them (Köhler effect, [review](https://pmc.ncbi.nlm.nih.gov/articles/PMC4991586)) |
| No "you must/should"; obligation words stripped from tasks | Controlling language increases pressure and push-back ([PNAS 2022](https://centaur.reading.ac.uk/108743/8/pnas.2111091119.pdf)) |
| "What got in the way? If it happens again…" | WOOP / mental contrasting with implementation intentions (Oettingen) |
| Welcome back after a miss | Rewarding a return after a missed workout was the best of 54 gym interventions ([Milkman et al. 2021](https://www.cmu.edu/dietrich/news/news-stories/2021/megastudy-exercise.html)) |
| Park it | Worry postponement: small effects on worry duration and frequency across 7 RCTs ([Dippel et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11303915/); [McGowan & Behar 2013](https://eld.bl.uk/catalog/100170937688_0x000001)) |
| Count it, note it | Self-monitoring (above); naming a thought lowers its pull ([defusion](https://pubmed.ncbi.nlm.nih.gov/19716550/), [affect labelling](https://pubmed.ncbi.nlm.nih.gov/21534661/)) |
| Rate it, then check what happened | Worry outcome logging and reality testing (CBT practice) |
| Wait for a pause in input before asking (`on_break`) | Interruptions at task breakpoints cost less in resumption time and annoyance (Iqbal & Bailey; Iqbal & Horvitz, CHI 2007) |
| Varied wording | Identical reminders habituate; diversified ones annoy less ([NSF paper](https://par.nsf.gov/servlets/purl/10176924)) |

Most of these effects are small to moderate, and several come from lab studies. Treat the app as an experiment on yourself: if a kind of prompt doesn't help, change its window or remove it.

### Optional: Claude writes the questions

Set `enabled = true` under `[claude]` in `config.toml`. Sam's questions then come from the Claude Code CLI (`claude -p`), using your own Claude plan; no API key is needed.

- **Written ahead.** Right after you answer, the question for the next prompt is written in the background and kept in `.buddy-state.json`. The popup never waits on Claude.
- **One conversation per day.** The first call of the day starts a session with the week so far from the journal. Later calls resume it and send only new entries, so Sam can follow a thread through the day.
- **Same rules as the templates.** One short question, no "should/must", ask for a when and a first step. A reply that breaks these rules, a timeout, or a missing `claude` command means the usual template is used.
- **A built-in comparison.** `ab_split = 0.5` has Claude write half the prompts. Journal entries it wrote are marked "Question written by Claude", so you can compare.
- **Follow-ups and tasks.** With `judge_followups = true`, Claude also reads each answer (start, check-in, later, progress, wrap-up) to decide the follow-up: a plan with no time, or something not done yet. It also spots tasks you mention in passing and offers to add them (you can edit or decline). It waits at most `judge_wait_seconds` (8) with "Sam is reading…", then uses the built-in rules.
- **Privacy.** Your journal answers and tasks are sent to Claude. Nagging thoughts (`doubts.md`, "mind" answers) are only sent with `share_doubts = true`.
- **Kept separate.** The CLI runs in `.sam-claude/` with no tools, MCP servers or settings files, so it can only write text and its sessions stay out of your normal Claude Code history.

## Customising

- **Questions:** add lines to the `QUESTIONS`, `FOLLOWUPS`, `OPENERS` and `STAKES` lists in `prompts.py`. A template whose placeholder has no value yet is skipped.
- **Tests:** run `python3 -m unittest discover -s tests`.

## Ideas for later

The task list lives in [docs/PRD.md](docs/PRD.md), and finished tasks are written up in [docs/progress.md](docs/progress.md).

