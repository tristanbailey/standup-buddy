import random, shutil, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import buddy, prompts


class BuddyTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        shutil.copy(ROOT / "config.toml", self.dir / "config.toml")
        (self.dir / "tasks.md").write_text("# Tasks\n- [ ] Draft proposal\n- [x] Old\n")
        self.cfg = buddy.Config.load(self.dir / "config.toml")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_schedule_respects_windows_and_gap(self):
        for seed in range(50):
            day = datetime(2026, 12, 4).date()  # Friday
            s = buddy.build_schedule(self.cfg, day, random.Random(seed))
            times = [datetime.fromisoformat(x["at"]) for x in s]
            self.assertEqual(times, sorted(times))
            for a, b in zip(times, times[1:]):
                self.assertGreaterEqual((b - a).total_seconds(), self.cfg.min_gap * 60)
            self.assertEqual(s[0]["kind"], "start")
            self.assertEqual(s[-1]["kind"], "review")
        self.assertEqual(buddy.build_schedule(self.cfg, datetime(2026, 12, 5).date(), random.Random()), [])

    def test_journal_round_trip_and_memory(self):
        t = datetime(2026, 12, 4, 9, 10)
        p = buddy.append_entry(self.cfg, t, "start", "What's the plan?", "Finish the parser. Then email.")
        buddy.append_entry(self.cfg, t.replace(hour=10), "checkin", "Now?", "")
        buddy.append_entry(self.cfg, t.replace(hour=11), "checkin", "Now?", "Writing tests\n+ Book dentist")
        self.assertEqual(p.name, "2026-W49.md")
        text = p.read_text()
        self.assertEqual(text.count("## Friday 4 December"), 1)
        self.assertIn("_(skipped)_", text)
        ans = buddy.todays_answers(self.cfg, t.date())
        self.assertEqual([k for k, _ in ans], ["start", "checkin"])
        ctx, _ = buddy.build_context(self.cfg, t.replace(hour=14), random.Random(1))
        self.assertEqual(ctx["plan"], "“Finish the parser”")
        self.assertEqual(ctx["doing"], "“Writing tests”")
        self.assertIsNone(ctx["later"])

    def test_tasks(self):
        self.assertEqual(buddy.open_tasks(self.cfg), ["Draft proposal"])
        buddy.add_tasks(self.cfg, buddy.new_tasks_in("ok\n+ Call Bob\n+ "))
        self.assertEqual(buddy.open_tasks(self.cfg), ["Draft proposal", "Call Bob"])
        self.assertTrue(buddy.DONE_RE.match("Yes, sent it"))
        self.assertFalse(buddy.DONE_RE.match("not yet"))
        self.assertTrue(buddy.tick_task(self.cfg, "Draft proposal"))
        self.assertEqual(buddy.open_tasks(self.cfg), ["Call Bob"])

    def test_compose_never_leaves_placeholders(self):
        rng = random.Random(0)
        bare = {"name": "", "boss": "Sam", "stakeholder": "Priya", "project": "X", "day": "Friday",
                "period": "morning", "mins_left": 40}
        full = dict(bare, name="Tris", plan="“p”", doing="“d”", later="“l”", task="“t”")
        for kind in prompts.QUESTIONS:
            seen = set()
            for ctx in (bare, full):
                for _ in range(300):
                    msg, tpl = prompts.compose(kind, ctx, rng)
                    seen.add(msg)
                    for bad in "{}[]|":
                        self.assertNotIn(bad, msg, msg)
            self.assertGreater(len(seen), 100, kind)  # plenty of variety

    def test_recent_questions_are_avoided(self):
        ctx = {"name": "", "boss": "Sam", "stakeholder": "P", "project": "X", "day": "Fri",
               "period": "am", "mins_left": 30}
        recent = []
        for _ in range(6):
            _, tpl = prompts.compose("checkin", ctx, random.Random(), recent)
            self.assertNotIn(tpl, recent)
            recent.append(tpl)


if __name__ == "__main__":
    unittest.main()
