import json, shutil, sys, tempfile, unittest
from datetime import datetime, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import buddy, tray


class TrayTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_commands_round_trip(self):
        f = self.dir / "cmds.jsonl"
        self.assertEqual(buddy.take_commands(f, datetime.now()), [])
        buddy.send_command(f, "pause60")
        buddy.send_command(f, "ask_now")
        with f.open("a") as h:
            h.write("not json\n")
            h.write(json.dumps({"cmd": "rm -rf", "at": datetime.now().isoformat()}) + "\n")
            old = (datetime.now() - timedelta(minutes=10)).isoformat(timespec="seconds")
            h.write(json.dumps({"cmd": "done", "at": old}) + "\n")
        self.assertEqual(buddy.take_commands(f, datetime.now()), ["pause60", "ask_now"])
        self.assertEqual(buddy.take_commands(f, datetime.now()), [])   # cleared

    def test_strip_beside_tray_is_optional(self):
        cfg = buddy.Config.load(ROOT / "config.toml")
        on = buddy.replace(cfg, show_status=True, strip_with_tray=False)
        self.assertTrue(on.wants_strip(tray_running=False))    # stands in for the icon
        self.assertFalse(on.wants_strip(tray_running=True))    # icon replaces it
        self.assertTrue(buddy.replace(on, strip_with_tray=True).wants_strip(tray_running=True))
        self.assertFalse(buddy.replace(cfg, show_status=False, strip_with_tray=True).wants_strip(False))

    def test_status_text(self):
        state = self.dir / "state.json"
        self.assertEqual(tray.status(state, "Sam"), ("Sam", "Sam · No check-ins today"))
        now = datetime.now()
        later = (now + timedelta(hours=1)).isoformat(timespec="minutes")
        state.write_text(json.dumps({"date": now.date().isoformat(), "schedule": [
            {"at": later, "kind": "progress", "status": "pending"}]}))
        short, line = tray.status(state, "Sam")
        self.assertEqual(short, f"Sam {later[11:16]}")
        self.assertIn("progress", line)
        state.write_text(json.dumps({"date": now.date().isoformat(), "schedule": [],
                                     "paused_until": (now + timedelta(minutes=30)).isoformat(timespec="minutes")}))
        self.assertEqual(tray.status(state, "Sam")[0], "Sam ⏸")
        # Yesterday's schedule isn't shown as today's.
        state.write_text(json.dumps({"date": "2000-01-01", "schedule": [
            {"at": "2000-01-01T10:00", "kind": "start", "status": "pending"}]}))
        self.assertEqual(tray.status(state, "Sam")[0], "Sam")

    def test_backend_is_optional(self):
        self.assertIn(tray.backend(), (None, "rumps", "pystray"))


if __name__ == "__main__":
    unittest.main()
