import random, shutil, sys, tempfile, unittest
from datetime import datetime, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import buddy, prompts
from doubts import Doubts


class BuddyTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        shutil.copy(ROOT / "config.toml", self.dir / "config.toml")
        (self.dir / "tasks.md").write_text("# Tasks\n- [ ] Draft proposal\n- [x] Old\n")
        self.cfg = buddy.Config.load(self.dir / "config.toml")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_current_summary_shows_today_then_the_week(self):
        d = datetime(2026, 12, 3)  # Thursday
        buddy.append_entry(self.cfg, d.replace(hour=9, minute=5), "start",
                           [("What first?", "Draft the proposal at 10")])
        buddy.append_entry(self.cfg, d.replace(hour=11, minute=40), "checkin",
                           [("How's it going?", "Halfway through")])
        buddy.append_entry(self.cfg, d.replace(hour=14), "progress", [("Done?", "_(skipped)_")])
        text = buddy.current_summary(self.cfg, None, d.date())
        today, week = text.split("\n\n", 1)
        self.assertTrue(today.startswith("Today, Thu 3 Dec:"))
        self.assertIn("Plan: \u201cDraft the proposal at 10\u201d", today)
        self.assertIn("11:40 check-in: \u201cHalfway through\u201d", today)
        self.assertNotIn("skipped", today)
        self.assertTrue(week.startswith("Your week so far:"))
        empty = buddy.current_summary(self.cfg, None, datetime(2026, 12, 2).date())
        self.assertIn("Nothing answered yet today.", empty)
        self.assertIn("summary", buddy.COMMANDS)

    def test_update_tasks_ticks_adds_and_notes_it(self):
        now = datetime(2026, 12, 3, 15, 0)
        notes = buddy.update_tasks(self.cfg, now, ["Draft proposal", "Not a task"], ["Book dentist", " "])
        self.assertEqual(notes, ["Ticked off: Draft proposal", "Added task: \u201cBook dentist\u201d"])
        self.assertEqual(buddy.open_tasks(self.cfg), ["Book dentist"])
        self.assertIn("Draft proposal", buddy.week_summary(self.cfg, None, now.date()))
        self.assertEqual(buddy.update_tasks(self.cfg, now, [], [""]), [])   # nothing to save
        self.assertIn("tasks", buddy.COMMANDS)

    def test_new_task_lines_from_the_task_box(self):
        text = "+ need to call Jo\nBook dentist\n\n+   \nDraft proposal\nbook dentist\n"
        self.assertEqual(buddy.new_task_lines(self.cfg, text), ["Call Jo", "Book dentist"])
        # pasted markup is dropped; only one leading + is
        pasted = "- [ ] Email Sam\n* Fix bike\n+ - [x] Water plants\n+1 on Jo's PR"
        self.assertEqual(buddy.new_task_lines(self.cfg, pasted),
                         ["Email Sam", "Fix bike", "Water plants", "1 on Jo's PR"])
        self.assertEqual(buddy.new_task_lines(self.cfg, "++1 on Jo's PR"), ["+1 on Jo's PR"])
        # ticked in the same save, so it can be carried forward
        self.assertEqual(buddy.new_task_lines(self.cfg, "Draft proposal", ["Draft proposal"]),
                         ["Draft proposal"])

    def test_wheel_units(self):
        import ui
        self.assertEqual(ui.wheel_units(120, 9.1, "darwin"), -1)
        self.assertEqual(ui.wheel_units(-240, 9.1, "darwin"), 2)
        self.assertEqual(ui.wheel_units(3, 8.6, "darwin"), -3)
        self.assertEqual(ui.wheel_units(-120, 8.6, "win32"), 1)
        self.assertEqual(ui.wheel_units(30, 9.1, "linux"), -1)   # small trackpad deltas still move
        self.assertEqual(ui.wheel_units(0, 9.1, "darwin"), 0)

    def test_schedule_respects_windows_and_gap(self):
        for seed in range(50):
            day = datetime(2026, 12, 4).date()  # Friday
            s = buddy.build_schedule(self.cfg, day, random.Random(seed))
            times = [datetime.fromisoformat(x["at"]) for x in s]
            self.assertEqual(times, sorted(times))
            for a, b in zip(times, times[1:]):
                self.assertGreaterEqual((b - a).total_seconds(), self.cfg.min_gap * 60)
            self.assertEqual(s[0]["kind"], "start")
            self.assertEqual(s[-1]["kind"], "weekly")          # Friday: the week review
        thu = buddy.build_schedule(self.cfg, datetime(2026, 12, 3).date(), random.Random(1))
        self.assertEqual(thu[-1]["kind"], "review")
        self.assertNotIn("weekly", [x["kind"] for x in thu])

    def test_history_friction_and_easing_off(self):
        mon = datetime(2026, 12, 7)
        self.assertEqual(buddy.ease_off_share(self.cfg, [], mon.date()), 0.0)
        # Last week (Tue 1 - Fri 4 Dec): 10 prompts, 4 skipped, 2 snoozes.
        for i in range(10):
            at = datetime(2026, 12, 1 + i % 4, 9 + i)
            buddy.log_event(self.cfg, at, "checkin", "skipped" if i < 4 else "answered")
        buddy.log_event(self.cfg, datetime(2026, 12, 2, 11), "checkin", "snoozed")
        buddy.log_event(self.cfg, datetime(2026, 12, 2, 12), "start", "snoozed")
        buddy.log_event(self.cfg, datetime(2026, 12, 7, 9), "start", "skipped")  # today: not counted
        hist = buddy.load_history(self.cfg)
        self.assertAlmostEqual(buddy.friction(hist, "work", mon.date()), 0.5)
        self.assertEqual(buddy.friction(hist, "weekend", mon.date()), None)  # too few
        self.assertAlmostEqual(buddy.ease_off_share(self.cfg, hist, mon.date()), 1 / 3)
        self.cfg.ease_off = False
        self.assertEqual(buddy.ease_off_share(self.cfg, hist, mon.date()), 0.0)
        # Dropping keeps the anchors.
        full = buddy.build_schedule(self.cfg, mon.date(), random.Random(1))
        thin = buddy.build_schedule(self.cfg, mon.date(), random.Random(1), drop_share=1.0)
        kinds = [x["kind"] for x in thin]
        self.assertTrue(set(kinds) <= set(buddy.ANCHOR_KINDS))
        self.assertEqual((kinds[0], kinds[-1]), ("start", "review"))
        self.assertGreater(len(full), len(thin))
        report = buddy.stats(self.cfg, datetime(2026, 12, 4).date())
        self.assertIn("by template", report)
        self.assertIn("40%", report)

    def test_break_signals(self):
        t = datetime(2026, 12, 3, 10, 0)
        m = lambda mins: t + timedelta(minutes=mins)
        repo = self.dir / "repo"
        sig = buddy.BreakSignals(self.cfg)
        item = {"at": t.isoformat(timespec="minutes"), "on_break": True}
        sig.update(m(0), "Code", {repo: 1.0})
        sig.update(m(3), "Slack", {repo: 1.0})            # quick switch: not a break
        self.assertIsNone(sig.recent_break(m(3)))
        self.assertFalse(buddy.ready_to_ask(self.cfg, item, m(3), 2.0, sig))
        sig.update(m(15), "Mail", {repo: 1.0})            # 12 min in Slack, then a switch
        self.assertEqual(sig.recent_break(m(15)), "app switch")
        self.assertTrue(buddy.ready_to_ask(self.cfg, item, m(15), 2.0, sig))
        self.assertIsNone(sig.recent_break(m(18)))          # stale after 2 minutes
        sig.update(m(19), "Mail", {repo: 2.0})            # HEAD log changed: a commit
        self.assertEqual(sig.recent_break(m(19)), "commit")
        # A meeting holds every prompt, even off-break ones and a long pause...
        sig.update(m(20), "zoom.us", {})
        self.assertTrue(sig.in_meeting)
        plain = {"at": m(20).isoformat(timespec="minutes")}
        self.assertFalse(buddy.ready_to_ask(self.cfg, plain, m(21), 500.0, sig))
        self.assertTrue(buddy.ready_to_ask(self.cfg, plain, m(20 + self.cfg.stale_after - 1), 0.0, sig))
        # ...and leaving it, however short, is a break.
        sig.update(m(22), "Code", {})
        self.assertEqual(sig.recent_break(m(22)), "app switch")
        self.assertTrue(buddy.ready_to_ask(self.cfg, plain, m(22), 0.0, sig))
        # Unknown app (None) changes nothing.
        sig.update(m(23), None, {})
        self.assertEqual(sig.app, "Code")
        self.cfg.watch_repos = []
        self.assertEqual(buddy.repo_heads(self.cfg), {})
        self.cfg.watch_repos = [repo]                    # not a git repo: skipped, no error
        self.assertEqual(buddy.repo_heads(self.cfg), {})

    def test_next_checkin_line(self):
        now = datetime(2026, 12, 3, 13, 0)
        sched = [{"at": "2026-12-03T09:05", "kind": "start", "status": "answered"},
                 {"at": "2026-12-03T14:36", "kind": "progress", "status": "pending", "on_break": True},
                 {"at": "2026-12-03T13:40", "kind": "checkin", "status": "pending"}]
        self.assertEqual(buddy.next_checkin(sched, now), "Next: check-in ~13:40")
        self.assertEqual(buddy.next_checkin(sched, datetime(2026, 12, 3, 14, 0)), "Next: check-in due now")
        self.assertEqual(buddy.next_checkin(sched, now, "2026-12-03T15:00"), "Paused until 15:00")
        self.assertEqual(buddy.next_checkin(sched, now, "2026-12-04T00:00"), "Paused for today")
        self.assertEqual(buddy.next_checkin(sched, now, "2026-12-03T12:00"), "Next: check-in ~13:40")
        sched[2]["status"] = "asking"
        self.assertEqual(buddy.next_checkin(sched, now), "Asking now")
        sched[2]["status"] = "answered"
        self.assertEqual(buddy.next_checkin(sched, now), "Next: progress ~14:36 \u00b7 at a break")
        buddy.cancel_rest_of_day(sched)
        self.assertEqual(buddy.next_checkin(sched, now), "No more check-ins today")
        self.assertEqual(buddy.next_checkin([], now), "No check-ins today")

    def test_tasks_file_created_when_missing(self):
        we = self.cfg.for_day(datetime(2026, 12, 5).date())
        self.assertFalse(we.tasks_file.exists())
        self.assertEqual(buddy.open_tasks(we), [])
        buddy.add_tasks(we, ["Fix the bike"])
        text = we.tasks_file.read_text()
        self.assertTrue(text.startswith("# Personal tasks"))
        self.assertIn("Start any line of an answer with +", text)
        self.assertEqual(buddy.open_tasks(we), ["Fix the bike"])
        buddy.ensure_tasks_file(we)  # leaves an existing list alone
        self.assertEqual(buddy.open_tasks(we), ["Fix the bike"])

    def test_week_summary(self):
        d = Doubts(self.cfg.doubts_file)
        mon, wed, fri = datetime(2026, 11, 30, 9), datetime(2026, 12, 2, 9), datetime(2026, 12, 4, 17)
        buddy.append_entry(self.cfg, mon, "start", [("Plan?", "Ship the parser. Then email.")],
                           ["Added tasks: \u201cCall Bob\u201d, \u201cBook dentist\u201d"])
        buddy.append_entry(self.cfg, wed, "progress", [("Done?", "yes")], ["Ticked off: Draft proposal"])
        buddy.append_entry(self.cfg, datetime(2026, 12, 5, 10), "start", [("Plan?", "Fix the bike")])  # Saturday
        buddy.log_event(self.cfg, mon, "start", "answered")
        buddy.log_event(self.cfg, wed, "checkin", "skipped")
        x = d.add("The demo will flop", "rate", wed, likely=6)
        d.settle(x["id"], "checked", "went fine", happened=False)
        d.add("Old worry", "note", datetime(2026, 11, 20, 9))
        d.add("Proud of the team", "note", wed)
        p = d.add("Rent", "park", wed, park_until=fri)
        d.add("Taxes", "park", wed, park_until=fri)
        d.settle(p["id"], "let go")
        text = buddy.week_summary(self.cfg, d, fri.date())
        self.assertIn("1 of 2 check-ins answered", text)
        self.assertIn("Mon: \u201cShip the parser\u201d", text)
        self.assertIn("Ticked off (1): Draft proposal", text)
        self.assertIn("2 tasks added", text)
        self.assertIn("4 thoughts noted; 1 of 2 parked sorted or let go", text)
        self.assertIn("0 of 1 rated worries came true", text)
        self.assertNotIn("bike", text)
        we = buddy.week_summary(self.cfg.for_day(datetime(2026, 12, 6).date()), None, datetime(2026, 12, 6).date())
        self.assertIn("weekend", we)
        self.assertIn("bike", we)
        self.assertNotIn("parser", we)

    def test_weekend_profile(self):
        sat, mon = datetime(2026, 12, 5).date(), datetime(2026, 12, 7).date()
        we = self.cfg.for_day(sat)
        self.assertEqual(we.mode, "weekend")
        self.assertEqual(we.tasks_file.name, "personal.md")
        self.assertIs(we.for_day(mon), self.cfg)          # back to work settings on Monday
        self.assertEqual(self.cfg.for_day(mon).mode, "work")
        s = buddy.build_schedule(self.cfg, sat, random.Random(4))
        self.assertEqual([x["kind"] for x in s], ["start", "mind", "progress", "review"])
        self.assertGreaterEqual(s[0]["at"], "2026-12-05T10:00")
        # Weekend context and wording: nothing about the client or the project.
        ctx, _ = buddy.build_context(we, datetime(2026, 12, 5, 11), random.Random(1))
        self.assertEqual(ctx["mode"], "weekend")
        rng = random.Random(0)
        for kind in prompts.QUESTIONS:
            for _ in range(40):
                msg, _t = prompts.compose(kind, ctx, rng)
                self.assertNotIn("{", msg)
                self.assertNotIn(self.cfg.stakeholder, msg)
                self.assertNotIn(self.cfg.project, msg)
        # Tasks added at the weekend go to the personal list.
        buddy.add_tasks(we, ["Fix the bike"])
        self.assertEqual(buddy.open_tasks(we), ["Fix the bike"])
        self.assertNotIn("Fix the bike", buddy.open_tasks(self.cfg))
        # Weekend off: no prompts on Saturday.
        off = buddy.Config.load(self.dir / "config.toml")
        off.weekend = None
        self.assertEqual(buddy.build_schedule(off, sat, random.Random()), [])

    def test_on_break_windows_flagged_in_schedule(self):
        s = buddy.build_schedule(self.cfg, datetime(2026, 12, 3).date(), random.Random(3))
        flags = {x["kind"]: x["on_break"] for x in s}
        self.assertFalse(flags["start"])
        self.assertFalse(flags["review"])
        self.assertTrue(flags["checkin"])
        self.assertLess(self.cfg.break_wait, self.cfg.stale_after)

    def test_ready_to_ask_waits_for_a_break(self):
        at = datetime(2026, 12, 4, 10, 0)
        item = {"at": at.isoformat(timespec="minutes"), "on_break": True}
        ready = lambda mins, idle: buddy.ready_to_ask(self.cfg, item, at + timedelta(minutes=mins), idle)
        self.assertFalse(ready(1, 2.0))                           # typing: wait
        self.assertTrue(ready(1, self.cfg.break_idle))            # paused: ask
        self.assertTrue(ready(1, None))                           # can't tell: ask
        self.assertTrue(ready(self.cfg.break_wait, 2.0))          # waited long enough
        self.assertTrue(buddy.ready_to_ask(self.cfg, {"at": item["at"]}, at, 2.0))  # not on_break

    def test_idle_seconds_never_raises(self):
        import idle
        v = idle.idle_seconds()
        self.assertTrue(v is None or v >= 0)

    def test_journal_round_trip_and_memory(self):
        t = datetime(2026, 12, 4, 9, 10)
        p = buddy.append_entry(self.cfg, t, "start", [("What's the plan?", "Finish the parser. Then email."),
                                                      ("When?", "After standup")], ["Added task: x"])
        buddy.append_entry(self.cfg, t.replace(hour=10), "checkin", [("Now?", "")])
        buddy.append_entry(self.cfg, t.replace(hour=11), "checkin", [("Now?", "Writing tests\n+ Book dentist")])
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
        buddy.add_tasks(self.cfg, buddy.marked_lines("ok\n+ Call Bob\n+ ", "+"))
        self.assertEqual(buddy.open_tasks(self.cfg), ["Draft proposal", "Call Bob"])
        self.assertTrue(buddy.rename_task(self.cfg, "Call Bob", "Ring Bob"))
        self.assertTrue(buddy.DONE_RE.match("Yes, sent it"))
        self.assertFalse(buddy.DONE_RE.match("not yet"))
        self.assertTrue(buddy.tick_task(self.cfg, "Draft proposal"))
        self.assertEqual(buddy.open_tasks(self.cfg), ["Ring Bob"])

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
            self.assertGreater(len(seen), 40 if kind == "mind" else 100, kind)  # plenty of variety

    def test_recent_questions_are_avoided(self):
        ctx = {"name": "", "boss": "Sam", "stakeholder": "P", "project": "X", "day": "Fri",
               "period": "am", "mins_left": 30}
        recent = []
        for _ in range(6):
            _, tpl = prompts.compose("checkin", ctx, random.Random(), recent)
            self.assertNotIn(tpl, recent)
            recent.append(tpl)


    def test_positive_wording(self):
        P = prompts.positive
        self.assertEqual(P("Don't forget to email Bob"), ("Email Bob", False))
        self.assertEqual(P("I really need to finish the deck"), ("Finish the deck", False))
        self.assertEqual(P("should try to call mum"), ("Call mum", False))
        self.assertEqual(P("Stop checking Slack"), ("Stop checking Slack", True))
        self.assertTrue(P("Avoid meetings before 11")[1])
        self.assertEqual(P("Write notes"), ("Write notes", False))

    def test_answer_readers(self):
        self.assertTrue(prompts.lacks_when("Write the report"))
        self.assertFalse(prompts.lacks_when("Write the report after lunch"))
        self.assertFalse(prompts.lacks_when("Report at 10"))
        self.assertTrue(prompts.sounds_not_done("Not yet, got pulled into email"))
        self.assertTrue(prompts.sounds_not_done("I'm stuck on the auth bit"))
        self.assertFalse(prompts.sounds_not_done("Yes, sent it"))

    def test_process_answer(self):
        d = Doubts(self.dir / "doubts.md")
        o = buddy.process_answer(self.cfg, d, "start", "What's [the] plan?", {}, "Finish the deck\n+ need to call Bob\n+ stop checking Slack\n? the client will hate it")
        self.assertEqual(o.followups, ["when"])
        self.assertEqual(o.rewords, ["Stop checking Slack"])
        self.assertEqual(o.thoughts, ["the client will hate it"])
        self.assertIn("Call Bob", buddy.open_tasks(self.cfg))
        o = buddy.process_answer(self.cfg, d, "progress", "Did {task} land?", {"task": "Draft proposal"}, "Not yet")
        self.assertEqual(o.followups, ["obstacle", "ifthen"])
        o = buddy.process_answer(self.cfg, d, "progress", "Did {task} land?", {"task": "Draft proposal"}, "Yes!")
        self.assertNotIn("Draft proposal", buddy.open_tasks(self.cfg))
        o = buddy.process_answer(self.cfg, d, "mind", "Anything?", {}, "nothing")
        self.assertEqual(o.thoughts, [])
        o = buddy.process_answer(self.cfg, d, "mind", "Anything?", {}, "Rent is due")
        self.assertEqual(o.thoughts, ["Rent is due"])
        o = buddy.process_answer(self.cfg, d, "start", "{neg_task} is avoid-y", {"neg_task": "Stop checking Slack"}, "Check Slack at 12 and 4")
        self.assertIn("Check Slack at 12 and 4", buddy.open_tasks(self.cfg))
        self.assertEqual(o.followups, [])

    def test_doubts(self):
        d = Doubts(self.dir / "doubts.md")
        now = datetime(2026, 12, 4, 10, 0)
        a = d.add("Client will hate it", "rate", now, likely=7, impact=5, coping="ask for notes",
                  reframe="Send the outline early")
        b = d.add("Rent", "park", now, park_until=datetime(2026, 12, 4, 12, 0))
        d.add("Inbox", "count", now)
        d.bump(3, now); d.bump(3, now)
        self.assertEqual(d.most_counted()["text"], "Inbox")
        self.assertIsNone(d.due_parked(now))
        self.assertEqual(d.due_parked(datetime(2026, 12, 4, 12, 1))["id"], b["id"])
        d.mark_fired(b["id"])
        self.assertIsNone(d.due_parked(datetime(2026, 12, 4, 12, 1)))
        # never answered (app quit mid-popup): it comes back on the next start
        self.assertEqual(Doubts(self.dir / "doubts.md").rearm(), 1)
        d = Doubts(self.dir / "doubts.md")
        self.assertEqual(d.due_parked(datetime(2026, 12, 4, 12, 1))["id"], b["id"])
        self.assertEqual(d.rearm(), 0)
        d.mark_fired(b["id"])
        self.assertEqual([x["id"] for x in d.rated_to_check()], [a["id"]])
        # reality check at end of day via a review answer
        o = buddy.process_answer(self.cfg, d, "review", "{rated_doubt} {likely}", {"rated_doubt": a["id"]},
                                 "No, she liked it")
        self.assertEqual(d.get(a["id"])["happened"], False)
        md = (self.dir / "doubts.md").read_text()
        self.assertIn("0 of 1 rated worries came true", md)
        self.assertIn("3\u00d7", md)
        self.assertIn("it didn't happen", md)
        self.assertEqual(len(Doubts(self.dir / "doubts.md").items), 3)  # reloads from json

    def test_times(self):
        now = datetime(2026, 12, 4, 10, 7)
        self.assertEqual(buddy.default_park_time(self.cfg, now), datetime(2026, 12, 4, 12, 15))
        self.assertEqual(buddy.default_park_time(self.cfg, datetime(2026, 12, 4, 17, 0)),
                         datetime(2026, 12, 5, 9, 30))
        self.assertEqual(buddy.default_park_time(self.cfg, datetime(2026, 12, 4, 0, 20)),
                         datetime(2026, 12, 4, 9, 30))
        self.assertEqual(buddy.parse_clock("4pm", now), datetime(2026, 12, 4, 16, 0))
        self.assertEqual(buddy.parse_clock("9:30", now), datetime(2026, 12, 5, 9, 30))
        self.assertEqual(buddy.parse_clock("tomorrow 11", now), datetime(2026, 12, 5, 11, 0))
        self.assertIsNone(buddy.parse_clock("soonish", now))


if __name__ == "__main__":
    unittest.main()
