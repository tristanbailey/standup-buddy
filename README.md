# Standup Buddy

A faux colleague ("Sam") who pops up at random times inside set windows during your working day, asks what you're doing, what's next, whether it's done, pushes you to finish near the end of the day, and asks what you got done. Your answers go into one markdown file per week.

No dependencies: Python 3.11+ with tkinter.

## How it works

| Piece | What it does |
|---|---|
| **Windows** (`config.toml`) | Each `[[window]]` has a kind, a start/end time and a count. Every morning the app picks random times inside each window, at least `min_gap_minutes` apart. A narrow window (09:00–09:20) gives "around a set time". A wide one gives "sometime this morning". |
| **Kinds** | `start` (plan for the day) · `checkin` (what are you doing now) · `later` (what's next, and when) · `progress` (is it done yet) · `wrapup` (N minutes left, what can you finish) · `review` (what did you achieve) |
| **Prompts** (`prompts.py`) | Each prompt is an optional opener, a question, and an optional line about who needs the work ("I'm writing the update for the client this afternoon."). Templates use `[a\|b\|c]` choices, so each kind has hundreds of phrasings. The last 15 questions used aren't asked again. |
| **Memory** | Sam reads today's journal entries and refers back to what you said: *"This morning you said “finish the parser”. Where are you with that?"* Templates that mention an earlier answer are picked more often once one exists. |
| **Tasks** (`tasks.md`) | Optional `- [ ]` checklist. Sam sometimes asks about an open item. If your answer starts with yes/done/finished, the item is ticked. Any line of an answer that starts with `+` is added as a new task. |
| **Journal** | `journal/2026-W49.md`. It has a heading for each day and one entry per prompt, holding the time, the kind, Sam's question and your answer. |

The popup has four buttons:

- **Send** (Ctrl/⌘+Enter) saves your answer.
- **Snooze** asks again in 10 minutes. Closing the window or pressing Esc also snoozes.
- **Skip** logs the entry as skipped.
- **Done for today** cancels the rest of today's prompts.

If your computer was asleep, only the most recent missed prompt fires, and only if it's less than 30 minutes late.

## Setup

```bash
python3 buddy.py preview          # sample questions for every kind (no popup)
python3 buddy.py ask wrapup       # try the popup now
python3 buddy.py schedule         # today's random times
python3 buddy.py                  # run (leave it running all day)
python3 buddy.py pause 2h         # or: pause today / pause 45m;  resume
```

Edit `config.toml` first. Set your name, the colleague's name, who they report to (`stakeholder`), the project, your end-of-day time, and the windows.

**tkinter:**
- **macOS (Homebrew):** run `brew install python-tk`.
- **Ubuntu/Debian:** run `sudo apt install python3-tk`.
- **Windows:** the python.org installer already includes it.

### Start it automatically at login

**macOS:** save this as `~/Library/LaunchAgents/com.standup-buddy.plist`, fix the paths, then run `launchctl load` on it:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.standup-buddy</string>
  <key>ProgramArguments</key><array>
    <string>/opt/homebrew/bin/python3</string>
    <string>/Users/YOU/standup-buddy/buddy.py</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict></plist>
```

**Windows:** press Win+R and enter `shell:startup`. In that folder, create a shortcut to `pythonw.exe C:\path\to\standup-buddy\buddy.py`. Using `pythonw` means no console window opens.

**Linux (GNOME/KDE etc.):** create `~/.config/autostart/standup-buddy.desktop`:

```ini
[Desktop Entry]
Type=Application
Name=Standup Buddy
Exec=python3 /home/YOU/standup-buddy/buddy.py
```

## Customising

- **Questions:** add lines to the `QUESTIONS`, `OPENERS` and `STAKES` lists in `prompts.py`. Templates can use these placeholders: `{name}`, `{boss}`, `{stakeholder}`, `{project}`, `{plan}`, `{doing}`, `{later}`, `{task}`, `{mins_left}` and `{day}`. A template whose placeholder has no value yet is skipped.
- **A stricter or gentler manager:** change the tone of the stakes lines. They are what make it feel like someone is relying on you.
- **Tests:** run `python3 -m unittest discover -s tests`.

## Ideas for later

- Optional LLM mode: Claude writes each question from your week's journal, with the templates as an offline fallback.
- A Friday "weekly review" prompt that summarises the week's file.
- A tray icon showing the next check-in time.
