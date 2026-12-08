"""Optional menu-bar / tray icon for Standup Buddy (T-13).

This is the one part of the app that uses a package outside the standard
library, and only if it's installed:

    macOS:            pip install rumps
    Windows / Linux:  pip install pystray pillow

It runs as its own small process, started by the main app, because on macOS
both Tk and the menu-bar library need to own the main thread. It reads
.buddy-state.json to show the next check-in, and sends menu clicks back as
lines in .buddy-commands.jsonl, which the app picks up within a second. It
quits when the app that started it goes away.

    python tray.py --check      print which backend would be used (or none)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from buddy import next_checkin, send_command  # noqa: E402  (no tkinter in buddy)

REFRESH_SECONDS = 5   # re-read the state file this often
MENU = [("Ask me now", "ask_now"), ("On my mind…", "mind"), ("Show summary", "summary"),
        ("Show tasks", "tasks"), None,
        ("Pause 1 hour", "pause60"), ("Resume", "resume"), ("Done for today", "done")]


def backend() -> str | None:
    """'rumps' (macOS), 'pystray' (elsewhere), or None if not installed."""
    try:
        if sys.platform == "darwin":
            import rumps  # noqa: F401
            return "rumps"
        import pystray  # noqa: F401
        import PIL  # noqa: F401
        return "pystray"
    except Exception:
        return None


def status(state_file: Path, boss: str) -> tuple[str, str]:
    """(short text for the menu bar, full line for the menu)."""
    try:
        data = json.loads(state_file.read_text())
    except (OSError, ValueError):
        data = {}
    now = datetime.now()
    sched = data.get("schedule", []) if data.get("date") == now.date().isoformat() else []
    line = next_checkin(sched, now, data.get("paused_until"))
    pending = sorted(s["at"] for s in sched if s["status"] == "pending")
    if line.startswith("Paused"):
        short = f"{boss} ⏸"
    elif pending:
        short = f"{boss} {pending[0][11:16]}"
    else:
        short = boss
    return short, f"{boss} · {line}"


def parent_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def run_rumps(state_file: Path, commands: Path, boss: str, parent: int) -> None:
    import rumps

    class Tray(rumps.App):
        def __init__(self) -> None:
            super().__init__("Standup Buddy", title=boss, quit_button=None)
            self.line = rumps.MenuItem("")
            items: list = [self.line, None]
            for entry in MENU:
                if entry is None:
                    items.append(None)
                else:
                    label, cmd = entry
                    items.append(rumps.MenuItem(label, callback=lambda _s, c=cmd: send_command(commands, c)))
            self.menu = items
            self.refresh(None)

        @rumps.timer(REFRESH_SECONDS)
        def refresh(self, _sender) -> None:
            if not parent_alive(parent):
                rumps.quit_application()
                return
            self.title, self.line.title = status(state_file, boss)

    Tray().run()


def run_pystray(state_file: Path, commands: Path, boss: str, parent: int) -> None:
    import pystray
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=(40, 40, 40, 255))
    draw.text((26, 22), boss[:1].upper(), fill=(240, 240, 240, 255))

    items = [pystray.MenuItem(lambda _i: status(state_file, boss)[1], None, enabled=False),
             pystray.Menu.SEPARATOR]
    for entry in MENU:
        if entry is None:
            items.append(pystray.Menu.SEPARATOR)
        else:
            label, cmd = entry
            items.append(pystray.MenuItem(label, lambda _i, _it, c=cmd: send_command(commands, c)))
    icon = pystray.Icon("standup-buddy", img, status(state_file, boss)[1], pystray.Menu(*items))

    def updater(ic) -> None:
        ic.visible = True
        while parent_alive(parent):
            ic.title = status(state_file, boss)[1]
            ic.update_menu()
            time.sleep(REFRESH_SECONDS)
        ic.stop()

    icon.run(setup=updater)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--state", type=Path)
    ap.add_argument("--commands", type=Path)
    ap.add_argument("--boss", default="Sam")
    ap.add_argument("--parent", type=int, default=os.getppid())
    args = ap.parse_args()
    which = backend()
    if args.check:
        print(which or "none (install rumps on macOS, or pystray and pillow elsewhere)")
        return
    if not which or not args.state or not args.commands:
        sys.exit(1)
    (run_rumps if which == "rumps" else run_pystray)(args.state, args.commands, args.boss, args.parent)


if __name__ == "__main__":
    main()
