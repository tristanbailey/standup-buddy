import json, random, shutil, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import buddy, prompts
import claude_writer as cw
from doubts import Doubts


class ClaudeWriterTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        shutil.copy(ROOT / "config.toml", self.dir / "config.toml")
        (self.dir / "tasks.md").write_text("# Tasks\n- [ ] Draft proposal\n- [ ] Stop checking Slack\n")
        self.cfg = buddy.Config.load(self.dir / "config.toml")
        self.s = cw.ClaudeSettings.from_raw({"enabled": True})

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_settings_defaults_and_clamp(self):
        self.assertFalse(cw.ClaudeSettings.from_raw({}).enabled)
        self.assertEqual(cw.ClaudeSettings.from_raw({"ab_split": 3}).ab_split, 1.0)

    def test_parse_output(self):
        ok = json.dumps({"type": "result", "subtype": "success", "is_error": False,
                         "structured_output": {"opener": "Hi.", "question": "What now?", "about": "none"}})
        self.assertEqual(cw.parse_output(ok)[0]["question"], "What now?")
        fallback = json.dumps({"subtype": "success", "is_error": False,
                               "result": '{"opener":"","question":"Q?","about":"none"}'})
        self.assertEqual(cw.parse_output(fallback)[0]["question"], "Q?")
        self.assertIsNone(cw.parse_output("not json")[0])
        self.assertIsNone(cw.parse_output(json.dumps({"subtype": "error", "is_error": True}))[0])

    def test_check_reply_rules(self):
        offers = {"task": "“Draft proposal”"}
        good, _ = cw.check_reply({"opener": "Morning.", "question": "When will you start on it?", "about": "task"}, offers)
        self.assertEqual(good["message"], "Morning. When will you start on it?")
        self.assertEqual(prompts.fields_in(good["template"]), {"task"})
        for bad in ({"question": ""}, {"question": "You should start now?"},
                    {"question": "No question mark."}, {"question": "x" * 300 + "?"},
                    {"question": "A? B? C?"}):
            self.assertIsNone(cw.check_reply(bad, offers)[0], bad)
        # "about" must be an offered item
        other, _ = cw.check_reply({"question": "How's it going?", "about": "rated_doubt"}, offers)
        self.assertEqual(other["about"], "none")
        self.assertEqual(prompts.fields_in(other["template"]), set())

    def test_prompt_and_privacy(self):
        t = datetime(2026, 12, 4, 10, 0)
        buddy.append_entry(self.cfg, t.replace(day=3), "start", [("Plan?", "Write the parser")])
        buddy.append_entry(self.cfg, t.replace(day=3, hour=11), "mind", [("Mind?", "Worried about the demo")])
        buddy.append_entry(self.cfg, t, "start", [("Plan?", "Finish the parser")],
                           ["On my mind: “the client will hate it” · parked"])
        entries = cw.day_entries(self.cfg, t.date(), share_doubts=False)
        self.assertEqual(len(entries), 1)
        self.assertNotIn("client will hate", entries[0])
        self.assertIn("client will hate", cw.day_entries(self.cfg, t.date(), True)[0])
        recap = cw.earlier_this_week(self.cfg, t.date(), False)
        self.assertIn("Write the parser", recap)
        self.assertNotIn("demo", recap)
        ctx, meta = buddy.build_context(self.cfg, t, random.Random(1))
        offers = cw.offers_from(ctx, meta, False)
        p = cw.build_prompt(self.cfg, "checkin", t.replace(hour=11), ctx, meta, offers, entries, recap,
                            buddy.open_tasks(self.cfg))
        self.assertIn("Kind: checkin", p)
        self.assertIn("Finish the parser", p)
        self.assertIn("Draft proposal", p)
        cmd = cw.build_command(self.s, self.cfg, "sid", True, p, offers)
        self.assertEqual(cmd[cmd.index("--session-id") + 1], "sid")
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertIn("--resume", cw.build_command(self.s, self.cfg, "sid", False, p, offers))

    def test_weekend_prompt_and_recap(self):
        sat, sun = datetime(2026, 12, 5, 11), datetime(2026, 12, 6, 11)
        buddy.append_entry(self.cfg, datetime(2026, 12, 4, 10), "start", [("Plan?", "Finish the parser")])
        buddy.append_entry(self.cfg, sat, "start", [("Plan?", "Fix the bike")])
        we = self.cfg.for_day(sun.date())
        recap = cw.earlier_this_week(we, sun.date(), False)
        self.assertIn("Fix the bike", recap)
        self.assertNotIn("parser", recap)
        work_recap = cw.earlier_this_week(self.cfg, datetime(2026, 12, 5).date(), False)
        self.assertIn("parser", work_recap)
        sp = cw.system_prompt(we)
        self.assertIn("Never bring up work", sp)
        self.assertNotIn("You report to", sp)

    def test_judgement_drives_followups_and_suggests_tasks(self):
        d = Doubts(self.cfg.doubts_file)
        # The regex sees no time in "Finish the parser"; Claude reads it as needing none here.
        base = buddy.process_answer(self.cfg, d, "start", "x", {}, "Finish the parser")
        self.assertEqual(base.followups, ["when"])
        judged = {"needs_when": False, "not_done": False,
                  "tasks": ["Need to email Priya the draft", "Draft proposal", "Book the venue"]}
        o = buddy.process_answer(self.cfg, d, "start", "x", {}, "Finish the parser", judged)
        self.assertEqual(o.followups, [])
        # Obligation words stripped, tasks already on the list left out.
        self.assertEqual(o.suggested, ["Email Priya the draft", "Book the venue"])
        o = buddy.process_answer(self.cfg, d, "progress", "x", {}, "Going fine",
                                 {"needs_when": False, "not_done": True, "tasks": []})
        self.assertEqual(o.followups, ["obstacle", "ifthen"])
        # A "+" task isn't suggested again.
        o = buddy.process_answer(self.cfg, d, "checkin", "x", {}, "Coding\n+ Book the venue",
                                 {"needs_when": False, "not_done": False, "tasks": ["Book the venue"]})
        self.assertEqual(o.suggested, [])

    def test_parse_judgement(self):
        ok = json.dumps({"subtype": "success", "is_error": False,
                         "structured_output": {"needs_when": True, "not_done": False, "tasks": [" A ", "", "B"]}})
        self.assertEqual(cw.parse_judgement(ok), {"needs_when": True, "not_done": False, "tasks": ["A", "B"]})
        bad = json.dumps({"subtype": "success", "is_error": False, "structured_output": {"tasks": []}})
        self.assertIsNone(cw.parse_judgement(bad))
        cmd = cw.judge_command(self.s, "start", "Plan?", "Parser", ["Draft proposal"])
        self.assertIn("--no-session-persistence", cmd)
        self.assertIn("Draft proposal", cmd[2])

    def test_prepared_goes_stale_after_an_answer(self):
        state = buddy.State(self.cfg)
        state.data["date"] = "2026-12-04"
        w = cw.ClaudeWriter(self.cfg, state, self.s)
        w.available = lambda: True
        item = {"at": "2026-12-04T10:30", "kind": "checkin", "status": "pending"}
        sched = [{"kind": "start", "status": "answered", "at": "2026-12-04T09:05"}, item]
        w.data["prepared"] = {"index": 1, "kind": "checkin", "date": "2026-12-04",
                              "made_at": "2026-12-04T09:10:00", "message": "m", "template": "t", "meta": {}}
        state.data["last_answer_at"] = "2026-12-04T09:20:00"
        self.assertIsNone(w.take(sched, item))
        state.data["last_answer_at"] = "2026-12-04T09:05:00"
        self.assertEqual(w.take(sched, item)["message"], "m")
        self.assertNotIn("prepared", w.data)


if __name__ == "__main__":
    unittest.main()
