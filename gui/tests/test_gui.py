"""Tests for the GUI: core logic against the real replay folder (read-only) and every App callback with
dialogs, export, export server and process killing stubbed out (no game is started, nothing is killed).

Run from the repository root:  python -m unittest discover -s gui/tests -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent))

import core as C                    # noqa: E402
import nauts_gui as UI              # noqa: E402
from nautsexport import game as G   # noqa: E402
from nautsexport import jobs as J   # noqa: E402

GAME = C.find_game(None)
REPLAYS = C.load_replays(G.replays_dir(GAME)) if GAME else []


class KillFilterTests(unittest.TestCase):
    def test_combine_filters(self):
        target = dict(replay="one", killer="Guest", killer_class="Vampire", killer_team=1,
                      victim="Enemy", ability="evil_eye", final_hit_damage=99, distance=1.5)
        q = C.KillFilter("guest", "Ayla", "Blue", "nem", "evil eye", 99, 1.5)
        others = [dict(target, **change) for change in (
            dict(killer="Guest2"), dict(killer_class="Hunter"), dict(killer_team=0),
            dict(victim="Other"), dict(ability=None), dict(final_hit_damage=98),
            dict(distance=None), dict(replay="elsewhere"))]
        self.assertEqual(list(q.select(others + [target], {}, {"one"})), [target])
        self.assertEqual(len(list(C.KillFilter().select(others, {}))), len(others))


@unittest.skipUnless(GAME, "game folder not found")
class CoreTests(unittest.TestCase):
    def test_load_and_rows(self):
        self.assertGreater(len(REPLAYS), 100)
        progress = []
        rs = C.load_replays(G.replays_dir(GAME), progress=lambda d, n: progress.append((d, n)))
        self.assertEqual(len(rs), len(REPLAYS))
        self.assertEqual(progress[-1][0], len(rs))
        for r in rs[:50]:
            row = C.replay_row(r)
            self.assertEqual(set(C.REPLAY_COLUMNS) - set(row), set())

    def test_filters(self):
        allp = C.filter_replays(REPLAYS, C.ReplayFilter(playable_only=True))
        self.assertTrue(all(r.version in G.PLAYABLE_VERSIONS for r in allp))
        self.assertLessEqual(len(allp), len(REPLAYS))
        v = C.filter_replays(REPLAYS, C.ReplayFilter(version="423"))
        self.assertTrue(v and all(r.version == 423 for r in v))
        m = REPLAYS[-1].map
        self.assertTrue(all(r.map == m for r in C.filter_replays(REPLAYS, C.ReplayFilter(map=m))))
        ayla = C.filter_replays(REPLAYS, C.ReplayFilter(character="ayla"))
        self.assertTrue(all(r.local_player and r.local_player.class_name == "Vampire" for r in ayla))
        anyone = C.filter_replays(REPLAYS, C.ReplayFilter(character=C.character_label("Vampire"), character_anyone=True))
        self.assertGreaterEqual(len(anyone), len(ayla))
        d = C.filter_replays(REPLAYS, C.ReplayFilter(date_from="2026-01-01", date_to="2026-12-31", playable_only=False))
        self.assertTrue(all(C.replay_datetime(r).year == 2026 for r in d))
        lp = next(r.local_player for r in reversed(REPLAYS) if r.local_player)
        byname = C.filter_replays(REPLAYS, C.ReplayFilter(player=lp.name[:4].upper()))
        self.assertTrue(byname)
        with self.assertRaises(C.GuiError):
            C.filter_replays(REPLAYS, C.ReplayFilter(date_from="yesterday"))

    def test_labels(self):
        self.assertEqual(C.character_label("Vampire"), "Ayla")
        self.assertEqual(C.character_label("Spy"), "Sentry X-58")
        self.assertEqual(C.character_label("SomeNewClass"), "SomeNewClass")
        self.assertEqual(C.label_to_class("Ayla"), "Vampire")
        self.assertEqual(C.label_to_class("Vampire (ayla)"), "Vampire")     # old presets
        self.assertEqual(C.label_to_class("ayla"), "Vampire")
        self.assertEqual(C.label_to_class("Spy"), "Spy")
        self.assertEqual(C.label_to_class("Sentry X-58"), "Spy")
        self.assertEqual(C.label_to_class("Sheriff Lonestar"), "Cowboy")
        self.assertEqual(C.label_to_class("Qi'Tara"), "Gantlet")

    def test_mute_option(self):
        s = C.GuiSettings(output="x").to_settings(None)
        self.assertTrue(s.mute)
        self.assertIn("mute 1", J.job_text([], s))
        s = C.GuiSettings(output="x", mute=False).to_settings(None)
        self.assertIn("mute 0", J.job_text([], s))

    def test_moments(self):
        rs = C.filter_replays(REPLAYS, C.ReplayFilter(version="423"))
        q = C.MomentQuery(kinds=C.KINDS, pre=6, post=3)
        clips = C.find_moments(rs, q)
        self.assertTrue(clips)
        self.assertEqual(len({c.id for c in clips}), len(clips))
        self.assertEqual(len({c.name for c in clips}), len(clips))
        kinds = {C.kind_label(c) for c in clips}
        self.assertIn("kill", kinds); self.assertIn("death", kinds)
        # the same moments as the package's finders give for multikills
        from nautsexport import finders as F
        mk = [c for c in clips if c.meta.get("label") in ("Double", "Triple", "Quadra", "Penta")]
        self.assertEqual(len(mk), len(F.multikill_clips(rs, pre=6, post=3)))
        row = C.moment_row(clips[0])
        self.assertRegex(row["time"], r"^\d\d:\d\d$")
        anyone = C.find_moments(rs, C.MomentQuery(kinds=("first_bloods",), announcements_anyone=True))
        self.assertTrue(all(C.kind_label(c) == "first blood" for c in anyone))
        stills = C.overview_for(clips[:3], clips)
        self.assertTrue(all(c.camera == "overview" and c.snapshot is not None for c in stills))
        self.assertFalse({c.id for c in stills} & {c.id for c in clips})
        matches = C.matches_for(rs[:2], None, None, clips + stills)
        self.assertEqual([C.kind_label(c) for c in matches], ["whole match"] * 2)

    def test_cancelled_search(self):
        ev = threading.Event(); ev.set()
        self.assertEqual(C.find_moments(REPLAYS, C.MomentQuery(), cancel=ev), [])

    def test_clip_list_roundtrip(self):
        rs = C.filter_replays(REPLAYS, C.ReplayFilter(version="423"))
        clips = C.find_moments(rs[:30], C.MomentQuery(kinds=("kills",)))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "clips.json"
            C.save_clip_list(clips, p)
            back = J.load_clips(p)                       # what `python -m nautsexport export` reads
            self.assertEqual([c.id for c in back], [c.id for c in clips])
            self.assertEqual(json.loads(p.read_text(encoding="utf-8"))[0]["replay"], clips[0].replay)
            J.job_text(back, J.Settings())               # valid input for the job writer

    def test_settings_and_presets(self):
        s = C.GuiSettings(camera="position", x=11, y=0.7, zoom=8, quality="x264-high", fps=30,
                          resolution="1280x720", speed=0.5, workers=2, snapshot=True, snapshot_at=2)
        st = s.to_settings(GAME)
        self.assertEqual((st.camera, st.fps, st.quality, st.speed, st.workers, st.game), ("position", 30, "x264-high", 0.5, 2, GAME))
        c = J.Clip(id="1", replay="R", replay_id="1", start=0, duration=3, camera="follow")
        o = J.Clip(id="2o", replay="R", replay_id="1", start=0, duration=2, camera="overview", snapshot=1)
        a, b = s.apply_to_clips([c, o])
        self.assertEqual((a.camera, a.x, a.zoom, a.snapshot), ("position", 11, 8, 2.0))
        self.assertEqual(c.camera, "follow")              # originals untouched
        keep = C.GuiSettings().apply_to_clips([o])[0]
        self.assertEqual(keep.camera, "overview")
        n = C.GuiSettings(window="960x540", hidden=True, extra=["probe 1", "", "# comment"]).to_settings(GAME)
        for k, v in (("window", "960x540"), ("hidden", True), ("extra", ["probe 1"])):
            if k in J.Settings.__dataclass_fields__:
                self.assertEqual(getattr(n, k), v)
        self.assertIn("probe 1", J.job_text([c], n))
        for bad in (dict(fps=25), dict(camera="position"), dict(speed=3), dict(workers=4), dict(quality="x"),
                    dict(window="big")):
            with self.assertRaises(C.GuiError):
                C.GuiSettings(**bad).validate()
        with tempfile.TemporaryDirectory() as d:
            C.save_preset("my preset", s, Path(d))
            self.assertEqual(C.list_presets(Path(d)), ["my preset"])
            self.assertEqual(C.load_preset("my preset", Path(d)), s)

    def test_process_matcher(self):
        jobs = Path(r"C:\dev\work\gui_test_out\_jobs")   # matched against the fake command lines below
        exe = '"C:\\Program Files (x86)\\Steam\\steamapps\\common\\Awesomenauts\\Awesomenauts.exe"'
        procs = [(1, f"{exe} -nautsjob C:\\dev\\work\\speed\\v412out\\_jobs\\job_1_0.txt"),
                 (2, f"{exe} -nautsjob c:\\DEV\\work\\gui_test_out\\_jobs\\job_2_0.txt"),
                 (3, f"{exe} -nautsserver C:\\x\\gui_test_out\\_jobs\\queue_0"),
                 (4, f"{exe} -nautsjob C:\\dev\\work\\gui_test_out\\_jobs2\\job.txt"),
                 (5, "")]
        self.assertEqual(C.matching_pids(procs, jobs), [2])
        # live processes: whatever runs right now must not match a folder nobody uses
        self.assertEqual(C.matching_pids(C.list_game_processes(), Path(tempfile.gettempdir()) / "nobody" / "_jobs"), [])


@unittest.skipUnless(GAME and C.closecall_available(), "game folder or close-call analysis not found")
class CloseCallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.path = UI.write_sample_moments(REPLAYS, self.tmp / "moments.json")
        self.by_name = {r.name: r for r in REPLAYS}
        self.moments = json.loads(self.path.read_text(encoding="utf-8"))

    def test_load_filter(self):
        rd = G.replays_dir(GAME)
        allc = C.load_closecall(self.path, rd, ["single"], include_unreliable=True, replays_by_name=self.by_name)
        self.assertEqual(len(allc), len(self.moments))
        rel = C.load_closecall(self.path, rd, ["single"], replays_by_name=self.by_name)
        self.assertEqual(len(rel), sum(1 for m in self.moments if m["overkill"] >= -10))
        je = C.load_closecall(self.path, rd, ["just_enough"], include_unreliable=True, replays_by_name=self.by_name)
        self.assertEqual(len(je), sum("just_enough" in m["kinds"] for m in self.moments))
        self.assertEqual(C.load_closecall(self.path, rd, ["skillshot_kill"], replays_by_name=self.by_name), [])
        c = rel[0]
        r = self.by_name[c.replay]
        self.assertEqual((c.version, c.player, c.camera), (r.version, r.local_player.name, "follow"))
        row = C.moment_row(c)
        self.assertEqual(row["kind"], "close call")
        for part in ("overkill", "victim", "killer", "attack", "t="):
            self.assertIn(part, row["details"])
        self.assertEqual(row["victims"], c.meta["victim"])
        # merging: ids stay unique against an existing list (finders all restart at 0001 / cc0001)
        more = C.load_closecall(self.path, rd, ["single"], replays_by_name=self.by_name, existing=rel)
        self.assertFalse({x.id for x in more} & {x.id for x in rel})
        self.assertFalse({x.name for x in more} & {x.name for x in rel})
        with self.assertRaises(C.GuiError):
            C.load_closecall(self.path, rd, [], replays_by_name=self.by_name)
        with self.assertRaises(C.GuiError):
            C.load_closecall(self.tmp / "missing.json", rd, ["single"])

    def test_real_moments_file(self):
        p = C.default_moments_path() or Path(os.environ.get("NAUTS_TEST_DIR", tempfile.gettempdir())) / "gui_test_cc" / "moments.json"
        if not p.exists():
            self.skipTest("no analyzed moments.json")
        clips = C.load_closecall(p, G.replays_dir(GAME), C.CLOSECALL_KINDS, replays_by_name=self.by_name)
        self.assertTrue(clips)
        self.assertEqual(len({c.id for c in clips}), len(clips))
        self.assertTrue(all(c.version in G.PLAYABLE_VERSIONS for c in clips))

    def test_commands(self):
        e = C.closecall_command("extract", "Vampire", "YourName", 5)
        self.assertEqual(e[3:], ["extract", "--class", "Vampire", "--limit", "5", "--player", "YourName"])
        a = C.closecall_command("analyze", out=self.tmp / "m.json")
        self.assertEqual(a[3:], ["analyze", "-o", str(self.tmp / "m.json")])
        with self.assertRaises(C.GuiError):
            C.closecall_command("bogus")

    def test_own_clips_carry_version(self):
        r412 = next(r for r in REPLAYS if r.version == 412 and r.local_player)
        for c in C.matches_for([r412], None, None, []) + C.find_moments([r412], C.MomentQuery(
                kinds=("first_bloods", "killing_sprees", "kills"), announcements_anyone=True)):
            self.assertEqual(c.version, 412)


class ProcessRunnerTests(unittest.TestCase):
    def test_stream_and_exit(self):
        lines, fin = [], []
        r = C.ProcessRunner([sys.executable, "-c", "print('a'); print('b \u00eb')"], on_line=lines.append,
                            on_finished=fin.append)
        r.start(); r.thread.join(30)
        self.assertEqual(lines, ["a", "b \u00eb"]); self.assertEqual(fin, [0])

    def test_stop(self):
        fin = []
        r = C.ProcessRunner([sys.executable, "-c", "import time; print('x', flush=True); time.sleep(60)"],
                            on_finished=fin.append, kill_jobs_dir=Path(tempfile.mkdtemp()) / "_jobs")
        r.start(); time.sleep(0.5)
        self.assertTrue(r.running())
        self.assertEqual(r.stop(), [])                    # nothing matches the empty jobs folder
        r.thread.join(30)
        self.assertTrue(r.stopped); self.assertNotEqual(fin[0], 0)


class RunnerTests(unittest.TestCase):
    def test_progress_and_cancel(self):
        clips = [J.Clip(id=f"{i:04d}", replay="R", replay_id="1", start=0, duration=3) for i in range(1, 4)]
        out = Path(tempfile.mkdtemp())
        settings = J.Settings(output=out)
        procs = [(10, f"x.exe -nautsjob {out.resolve()}\\_jobs\\job_1_0.txt"), (11, "x.exe -nautsjob C:\\other\\_jobs\\j.txt")]
        killed = []

        def fake_export(cl, s, log):
            log("worker 0: 3 clips")
            log("0001: a.mp4")
            log("0002: FAILED (boom)")
            while s.timeout:                              # wait until cancel sets timeout = 0
                time.sleep(0.05)
            log("timeout")
            return {"0001": {"status": "ok", "file": "a.mp4"}, "0002": {"status": "failed", "error": "boom"},
                    "0003": {"status": "missing"}}
        prog, fin = [], []
        r = C.ExportRunner(clips, settings, on_progress=lambda *a: prog.append(a), on_finished=lambda *a: fin.append(a),
                           export_fn=fake_export, list_procs=lambda: procs, kill=lambda p: killed.append(p) or True)
        r.start()
        time.sleep(0.3)
        self.assertEqual(prog[-1], (1, 1, 3))
        r.cancel()
        r.thread.join(5)
        self.assertFalse(r.running())
        self.assertEqual(set(killed), {10})               # never the other export's game
        sm = r.summary()
        self.assertTrue(sm["cancelled"]); self.assertEqual(list(sm["ok"]), ["0001"]); self.assertEqual(len(sm["bad"]), 2)
        self.assertEqual(len(fin), 1)

    def test_systemexit_is_reported(self):
        def boom(cl, s, log):
            raise SystemExit("Steam is not running")
        fin = []
        r = C.ExportRunner([J.Clip(id="1", replay="R", replay_id="1", start=0, duration=1)], J.Settings(),
                           export_fn=boom, on_finished=lambda *a: fin.append(a))
        r.start(); r.thread.join(5)
        self.assertEqual(fin[0][1], "Steam is not running")

    def test_cancel_kills_real_processes(self):
        """Real lister + real kill on stand-in processes (python.exe with a -nautsjob command line):
        the one for this export's _jobs folder dies, the one for another folder survives."""
        import subprocess
        mine_out, other_out = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        exe = Path(sys.executable).name
        def dummy(out):
            return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", "-nautsjob",
                                     str((out / "_jobs" / "job_x_0.txt").resolve())])
        mine, other = dummy(mine_out), dummy(other_out)
        try:
            time.sleep(1)
            def fake_export(cl, s, log):
                while s.timeout:
                    time.sleep(0.05)
                return {}
            r = C.ExportRunner([J.Clip(id="1", replay="R", replay_id="1", start=0, duration=1)],
                               J.Settings(output=mine_out), export_fn=fake_export,
                               list_procs=lambda: C.list_game_processes(exe))
            r.start(); time.sleep(0.2); r.cancel(); r.thread.join(60)
            self.assertIsNotNone(mine.wait(30))
            self.assertIn(mine.pid, r.killed)
            self.assertIsNone(other.poll())
        finally:
            for p in (mine, other):
                if p.poll() is None:
                    p.kill()
                p.wait(10)

    def test_failing_lister_still_finishes(self):
        fin = []
        def fake_export(cl, s, log):
            while s.timeout:
                time.sleep(0.05)
            return {}
        r = C.ExportRunner([], J.Settings(), export_fn=fake_export, on_finished=lambda *a: fin.append(a),
                           list_procs=lambda: 1 / 0)
        r.start(); r.cancel(); r.thread.join(10)
        self.assertEqual(len(fin), 1)

    def test_dialog_status_and_redo(self):
        clips = [J.Clip(id=f"{i:04d}", replay="R", replay_id="1", start=0, duration=3) for i in range(1, 4)]
        def fake_export(cl, s, log):
            log("0001: WARNING connection dialog recorded in a.mp4"); log("0001: a.mp4")
            log("0002: b.mp4"); log("0003: FAILED (x)")
            return {"0001": {"status": "dialog", "file": "a.mp4", "error": "dialog"},
                    "0002": {"status": "ok", "file": "b.mp4"}, "0003": {"status": "failed", "error": "x"}}
        r = C.ExportRunner(clips, J.Settings(), export_fn=fake_export)
        r.start(); r.thread.join(5)
        self.assertEqual(r.dialog, {"0001"})
        sm = r.summary()
        self.assertEqual(set(sm["dialog"]), {"0001"}); self.assertEqual(set(sm["bad"]), {"0001", "0003"})
        self.assertEqual([c.id for c in r.redo_clips()], ["0001", "0003"])

    def test_server_mode_never_kills(self):
        r = C.ExportRunner([], J.Settings(server=True), list_procs=lambda: [(1, "-nautsjob x")], kill=lambda p: 1 / 0)
        self.assertEqual(r._sweep(), [])


@unittest.skipUnless(GAME, "game folder not found")
class AppTests(unittest.TestCase):
    """Build the real window (no mainloop) and drive every callback."""

    # One Tk root for all tests: several Tk interpreters in one process + worker threads upset Tcl.
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        cls.tmp = Path(tempfile.mkdtemp(prefix="nautsgui_test_"))
        cls.app = UI.App(cls.root, None, presets_dir=cls.tmp / "presets")
        cls.msgs = []
        a = cls.app
        a.info = lambda m: cls.msgs.append(("info", m))
        a.error = lambda m: cls.msgs.append(("error", m))
        a.confirm = lambda m: True
        a.ask_string = lambda *x, **k: "asked"

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        import gc; gc.collect()

    def setUp(self):
        a = self.app
        if not a.replays:
            a.game_var.set(str(GAME)); a.apply_game_dir()
        self.assertTrue(UI.wait_until(a, lambda: not a.loading and a.replays, 120))
        a.reset_filter(); a.mq_append.set(False); a.mq_scope.set("filtered")
        a.clips = {}; a.mo_tree.set_rows([])
        a.set_gui_settings(C.GuiSettings(output=str(self.tmp / "out")))

    def tearDown(self):
        self.assertEqual(self.app.callback_errors, [])

    def search(self, **kinds):
        a = self.app
        for k, v in a.mq_kinds.items():
            v.set(kinds.get(k, False))
        self.assertIsNotNone(a.search_moments())
        self.assertTrue(UI.wait_until(a, lambda: not a.searching, 300))
        a.mo_tree.flush()

    def test_replay_tab(self):
        a = self.app
        a.rep_tree.flush()
        self.assertEqual(len(a.rep_tree.tree.get_children()), len(a.filtered))
        for col in C.REPLAY_COLUMNS:
            a.rep_tree.sort_by(col); a.rep_tree.sort_by(col)
        a.f_version.set("423"); a.f_char.set("ayla"); a.apply_filter()
        self.assertTrue(all(r.version == 423 for r in a.filtered))
        a.f_from.set("bad"); a.apply_filter()
        self.assertEqual(self.msgs[-1][0], "error")
        a.reset_filter()
        self.assertGreater(len(a.filtered), 1000)
        a.rep_tree.flush()
        first = a.rep_tree.order[:2]
        a.rep_tree.tree.selection_set(first)
        a.goto_search_selected()
        self.assertEqual(a.mq_scope.get(), "selected")
        a.add_matches_selected_replays()
        self.assertEqual(len(a.mo_tree.checked), 2)
        self.assertIn("2 checked", a.mo_count.cget("text"))

    def test_moments_and_lists(self):
        a = self.app
        a.f_version.set("423"); a.apply_filter()
        self.search(multikills=True, kills=True, first_bloods=True)
        n = len(a.clips)
        self.assertGreater(n, 10)
        self.assertEqual(len(a.mo_tree.tree.get_children()), n)
        for col in C.MOMENT_COLUMNS:
            a.mo_tree.sort_by(col)
        a.mo_tree.set_checked(a.mo_tree.order)
        self.assertEqual(len(a.mo_tree.checked), n)
        a.mo_tree.set_checked(a.mo_tree.order, False)
        a.mo_tree.tree.selection_set(a.mo_tree.order[:4])
        a.mo_tree.set_checked(a.mo_tree.selection())
        a.mo_tree.toggle(a.mo_tree.order[:1])
        self.assertEqual(len(a.mo_tree.checked), 3)
        a.add_overview_checked()
        a.add_matches_checked()
        self.assertTrue(any(C.kind_label(c) == "whole match" for c in a.checked_clips()))
        p = a.save_clip_list(str(self.tmp / "list.json"))
        saved = J.load_clips(Path(p))
        self.assertEqual(len(saved), len(a.checked_clips()))
        a.remove_checked()
        self.assertEqual(len(a.mo_tree.checked), 0)
        before = len(a.clips)
        a.load_clip_list(str(self.tmp / "list.json"))
        self.assertEqual(len(a.clips), before + len(saved))
        self.assertEqual(len(set(a.clips)), len(a.clips))
        # append mode keeps the list and keeps ids unique
        a.mq_append.set(True)
        self.search(deaths=True)
        self.assertGreater(len(a.clips), before + len(saved))
        a.mq_append.set(False)
        a.cancel_search()
        a.load_clip_list(str(self.tmp / "missing.json"))
        self.assertEqual(self.msgs[-1][0], "error")

    def test_settings_presets(self):
        a = self.app
        a.v["camera"].set("position"); a._camera_changed()
        self.assertEqual(str(a.pos_entries[0].cget("state")), "normal")
        a.v["x"].set("11"); a.v["y"].set("0.7"); a.v["zoom"].set("8")
        a.v["quality"].set("mpeg-high"); a.v["fps"].set(30); a.v["speed"].set("0.5"); a.v_flags["topbar"].set(True)
        a.v["snapshot"].set(True); a.v["snapshot_at"].set("1.5")
        s = a.get_gui_settings()
        self.assertEqual((s.camera, s.x, s.quality, s.fps, s.speed, s.flags["topbar"], s.snapshot_at),
                         ("position", 11.0, "mpeg-high", 30, 0.5, True, 1.5))
        a.save_preset_ui("p1")
        a.set_gui_settings(C.GuiSettings())
        self.assertEqual(str(a.pos_entries[0].cget("state")), "disabled")
        a.preset_var.set("p1"); a.load_preset_ui()
        self.assertEqual(a.get_gui_settings(), s)
        a.preset_var.set(""); a.save_preset_ui()          # asks for a name
        self.assertIn("asked", C.list_presets(a.presets_dir))
        a.v["x"].set("abc")
        a.save_preset_ui("bad")
        self.assertEqual(self.msgs[-1][0], "error")
        a.ask_dir = lambda **k: str(self.tmp)
        a.browse_output()
        self.assertEqual(a.v["output"].get(), str(self.tmp))

    def test_export_callbacks(self):
        """Export button path with jobs.export stubbed (no game is started)."""
        a = self.app
        a.f_version.set("423"); a.apply_filter()
        self.search(kills=True)
        a.mo_tree.set_checked(a.mo_tree.order[:2])
        a.v["output"].set(str(self.tmp / "out"))
        seen = {}

        def fake_export(clips, s, log=print):
            seen["clips"], seen["s"] = clips, s
            for c in clips:
                log(f"{c.id}: {c.name}.mp4")
            return {c.id: {"status": "ok", "file": str(self.tmp / (c.name + ".mp4"))} for c in clips}
        orig_export, orig_steam = J.export, C.steam_running
        J.export = fake_export
        C.steam_running = lambda: True
        try:
            r = a.start_export()
            self.assertIsNotNone(r)
            self.assertTrue(UI.wait_until(a, lambda: not r.running() and str(a.btn_export.cget("state")) == "normal", 10))
        finally:
            J.export, C.steam_running = orig_export, orig_steam
        self.assertEqual(len(seen["clips"]), 2)
        self.assertEqual(seen["s"].game, a.game)
        self.assertEqual(a.results_list.size(), 2)
        self.assertIn("2/2", a.ex_label.cget("text"))
        a.cancel_export()                                 # no-op when idle
        # Steam missing -> exports still start (offline mode)
        J.export, C.steam_running = fake_export, (lambda: False)
        try:
            r = a.start_export()
            self.assertIsNotNone(r)
            self.assertTrue(UI.wait_until(a, lambda: not r.running() and str(a.btn_export.cget("state")) == "normal", 10))
        finally:
            J.export, C.steam_running = orig_export, orig_steam
        a.mo_tree.set_checked(a.mo_tree.order, False)
        self.assertIsNone(a.start_export())

    def test_cancel_export_ui(self):
        a = self.app
        a.f_version.set("423"); a.apply_filter()
        self.search(kills=True)
        a.mo_tree.set_checked(a.mo_tree.order[:1])

        def fake_export(clips, s, log=print):
            while s.timeout:
                time.sleep(0.05)
            log("timeout")
            return {c.id: {"status": "missing"} for c in clips}
        orig = (J.export, C.steam_running, C.list_game_processes)
        J.export, C.steam_running = fake_export, (lambda: True)
        C.list_game_processes = lambda image="Awesomenauts.exe": []
        try:
            r = a.start_export()
            UI.wait_until(a, lambda: False, 0.3)
            self.assertEqual(str(a.btn_cancel.cget("state")), "normal")
            a.cancel_export()
            self.assertTrue(UI.wait_until(a, lambda: not r.running() and str(a.btn_export.cget("state")) == "normal", 30))
        finally:
            J.export, C.steam_running, C.list_game_processes = orig
        self.assertTrue(a.ex_label.cget("text").startswith("cancelled"))
        self.assertEqual(str(a.btn_cancel.cget("state")), "disabled")

    def test_misc_callbacks(self):
        a = self.app
        opened = []
        orig_sf = UI.os.startfile
        UI.os.startfile = lambda p: opened.append(p)
        try:
            a.v["output"].set(str(self.tmp)); a.open_output()
            a.v["output"].set(str(self.tmp / "nope")); a.open_output()
            self.assertEqual(self.msgs[-1][0], "info")
            a.results_list.insert("end", "OK x"); a.result_files = [str(self.tmp / "x.mp4")]
            a.results_list.selection_set(0); a.open_result()
        finally:
            UI.os.startfile = orig_sf
        self.assertEqual(opened, [str(self.tmp), str(self.tmp / "x.mp4")])
        # moment table clicks: check cell of a row, check heading, space key
        a.f_version.set("423"); a.apply_filter()
        self.search(multikills=True)
        tv = a.mo_tree.tree
        self.root.deiconify(); a.nb.select(a.tab_moments); self.root.update()
        iid = a.mo_tree.order[0]
        tv.see(iid); self.root.update()
        x, y, w, h = tv.bbox(iid, "check")
        ev = type("E", (), {"x": x + w // 2, "y": y + h // 2})()
        self.assertEqual(a._moment_click(ev), "break")
        self.assertIn(iid, a.mo_tree.checked)
        hy = y - h // 2 if y > h else 5
        evh = type("E", (), {"x": x + w // 2, "y": max(2, hy)})()
        if tv.identify_region(evh.x, evh.y) == "heading":
            a._moment_click(evh)
            self.assertEqual(len(a.mo_tree.checked), len(a.mo_tree.rows))
            a._moment_click(evh)
            self.assertEqual(len(a.mo_tree.checked), 0)
        tv.selection_set([iid]); tv.focus_set(); tv.focus(iid); self.root.update()
        tv.event_generate("<space>"); self.root.update()
        self.assertIn(iid, a.mo_tree.checked)
        self.root.withdraw()
        # presets: load without a name
        a.preset_var.set(""); self.assertIsNone(a.load_preset_ui())
        # browse game: cancelled dialog changes nothing; a folder triggers reload
        a.ask_dir = lambda **k: ""
        a.browse_game()
        a.ask_dir = lambda **k: str(GAME)
        a.browse_game()
        self.assertTrue(UI.wait_until(a, lambda: not a.loading and a.replays, 120))

    def test_scoreboard_drilldown(self):
        a = self.app
        rep = next(r for r in a.filtered if r.version == 423 and r.duration > 500 and r.local_player)
        a.rep_tree.flush()
        a.rep_tree.tree.selection_set(rep.name)
        self.assertTrue(UI.wait_until(a, lambda: a.report and a.report["replay"] == rep.name, 30))
        report = a.report
        self.assertEqual(len(a.score.rows), len(report["players"]))
        i, guest = next((i, p) for i, p in enumerate(report["players"]) if not p["local"]
                        and any(m["killer"].casefold().strip() == p["recorded_name"]
                                for m in report["moments"]))
        a.score.tree.selection_set(str(i))
        a.explore_match("player")
        self.assertTrue(a.clips)
        self.assertTrue(all(c.player.strip().casefold() == guest["recorded_name"] for c in a.clips.values()))
        a.explore_match("match")
        self.assertEqual(len(a.clips), len(report["moments"]))
        a.cc_recorder.set(True)
        self.assertTrue(all(c.player == rep.local_player.name for c in a.apply_kill_filters()))
        a.reset_kill_filters()

    def test_closecall_ui(self):
        a = self.app
        if not C.closecall_available():
            self.skipTest("close-call analysis not found")
        path = UI.write_sample_moments(a.replays, self.tmp / "cc.json")
        for k, var in a.cc_kinds.items():
            var.set(k == "single")
        a.cc_unreliable.set(True)
        clips = a.load_closecalls(str(path))
        self.assertEqual(len(clips), len(json.loads(path.read_text(encoding="utf-8"))))
        a.mo_tree.flush()
        self.assertTrue(all(a.mo_tree.rows[c.id]["details"] for c in clips))
        a.mo_tree.sort_by("details")
        a.mq_append.set(True)
        a.load_closecalls(str(path))
        self.assertEqual(len(a.clips), 2 * len(clips))
        a.mq_append.set(False)
        a.cc_pre.set(2); a.cc_post.set(1)
        short = a.load_closecalls(str(path))
        self.assertTrue(all(c.duration == 3 for c in short))
        a.ask_open = lambda **k: str(path)
        a.browse_closecall()
        self.assertEqual(a.cc_path.get(), str(path))
        for var in a.cc_kinds.values():
            var.set(False)
        self.assertIsNone(a.load_closecalls(str(path)))
        self.assertEqual(self.msgs[-1][0], "error")
        a.cc_kinds["single"].set(True)
        # Find close calls: one offline subprocess reads and analyses the selected scope
        orig = C.closecall_command
        old_data = C.CLOSECALL_DATA
        C.CLOSECALL_DATA = self.tmp / "closecall"
        C.CLOSECALL_DATA.mkdir(exist_ok=True)
        (C.CLOSECALL_DATA / "moments.json").write_bytes(path.read_bytes())
        calls = []

        def fake(action, *x, **k):
            calls.append((action, k.get("replay_file")))
            return [sys.executable, "-c", f"print('{action} ok')"]
        C.closecall_command = fake
        try:
            a.mq_scope.set("filtered")
            r = a.find_closecalls()
            self.assertIsNotNone(r)
            self.assertTrue(UI.wait_until(a, lambda: ("analyze" in [c[0] for c in calls]) and not a.cc_runner.running()
                                          and "found" in a.cc_status.cget("text"), 30))
            self.assertEqual([c[0] for c in calls], ["analyze"])
            self.assertTrue(calls[0][1])
            scope = (C.CLOSECALL_DATA / "_scope.txt").read_text(encoding="utf-8").split()
            self.assertTrue(scope and all(n in a.by_name for n in scope))
            self.assertTrue(all(c.replay in set(scope) for c in a.clips.values()))
            # stop a long-running step
            C.closecall_command = lambda action, *x, **k: [sys.executable, "-c", "import time; print('go', flush=True); time.sleep(60)"]
            r = a.closecall_analyze(out=str(path))
            UI.wait_until(a, lambda: "go" in a.log_text.get("1.0", "end"), 20)
            a.closecall_stop()
            self.assertTrue(UI.wait_until(a, lambda: not r.running() and a.cc_status.cget("text") == "stopped", 30))
            # nothing in scope
            a.mq_scope.set("selected"); a.rep_tree.tree.selection_set(())
            self.assertIsNone(a.find_closecalls())
            a.mq_scope.set("filtered")
            # a per-replay record can't be picked as the results file
            a.ask_open = lambda **k: str(C.CLOSECALL_DATA / "Replay_2026_01_01_00_00_00.json")
            before = a.cc_path.get()
            a.browse_closecall()
            self.assertEqual(a.cc_path.get(), before)
        finally:
            C.closecall_command = orig
            C.CLOSECALL_DATA = old_data

    def test_reexport_dialog(self):
        a = self.app
        a.f_version.set("423"); a.apply_filter()
        self.search(kills=True)
        a.mo_tree.set_checked(a.mo_tree.order[:2])
        runs = []
        def fake_export(clips, s, log=print):
            runs.append([c.id for c in clips])
            first = clips[0].id
            log(f"{first}: WARNING connection dialog recorded in x.mp4"); log(f"{first}: x.mp4")
            res = {c.id: {"status": "ok", "file": str(self.tmp / f"{c.id}.mp4")} for c in clips}
            if len(runs) == 1:
                res[first] = {"status": "dialog", "file": str(self.tmp / "x.mp4"), "error": "dialog recorded"}
            return res
        orig = (J.export, C.steam_running)
        J.export, C.steam_running = fake_export, (lambda: True)
        try:
            r = a.start_export()
            self.assertTrue(UI.wait_until(a, lambda: not r.running() and str(a.btn_export.cget("state")) == "normal", 10))
            items = a.results_list.get(0, "end")
            self.assertTrue(any(i.startswith("DIALOG") for i in items))
            self.assertEqual(str(a.btn_redo.cget("state")), "normal")
            r2 = a.reexport_failed()
            self.assertTrue(UI.wait_until(a, lambda: not r2.running() and str(a.btn_export.cget("state")) == "normal", 10))
        finally:
            J.export, C.steam_running = orig
        self.assertEqual(len(runs[1]), 1)
        self.assertEqual(runs[1][0], runs[0][0])
        self.assertEqual(str(a.btn_redo.cget("state")), "disabled")

    def test_options_and_server_kwargs(self):
        a = self.app
        a.v["window"].set("1280x720"); a.v["hidden"].set(True)
        a.extra_text.delete("1.0", "end"); a.extra_text.insert("1.0", "probe 1\n\noffline 0")
        s = a.get_gui_settings()
        self.assertEqual((s.window, s.hidden, s.extra), ("1280x720", True, ["probe 1", "offline 0"]))
        a.save_preset_ui("opts"); a.set_gui_settings(C.GuiSettings())
        self.assertEqual(a.extra_text.get("1.0", "end").strip(), "")
        a.load_preset_ui("opts")
        self.assertEqual(a.get_gui_settings(), s)
        calls = []
        orig = (UI.S.start, C.steam_running)
        UI.S.start = lambda n, game, wait=True, log=print, window="", hidden=False: calls.append((n, window, hidden))
        C.steam_running = lambda: True
        try:
            t = a.server_start(); t.join(5)
            UI.wait_until(a, lambda: not a.server_busy, 5)
        finally:
            UI.S.start, C.steam_running = orig
        self.assertEqual(calls, [(1, "1280x720", True)])
        a.v["window"].set("huge")
        C.steam_running = lambda: True
        try:
            self.assertIsNone(a.start_export(clips=[J.Clip(id="1", replay="R", replay_id="1", start=0, duration=1)]))
        finally:
            C.steam_running = orig[1]
        self.assertIn("window", self.msgs[-1][1])

    def test_close_saves_last(self):
        a = self.app
        a.v["fps"].set(30)
        destroyed = []
        orig = a.root.destroy
        a.root.destroy = lambda: destroyed.append(1)
        try:
            a.close()
        finally:
            a.root.destroy = orig
        self.assertEqual(destroyed, [1])
        self.assertEqual(C.load_preset(a.presets_dir / "_last.json").fps, 30)

    def test_server_errors(self):
        a = self.app
        orig = (UI.S.start, C.steam_running)
        try:
            C.steam_running = lambda: True
            def boom(*x, **k):
                raise SystemExit("Steam is not running - start Steam first")
            UI.S.start = boom
            t = a.server_start(); t.join(5)
            self.assertTrue(UI.wait_until(a, lambda: not a.server_busy, 5))
        finally:
            UI.S.start, C.steam_running = orig
        self.assertEqual(self.msgs[-1], ("error", "Steam is not running - start Steam first"))

    def test_server_buttons_stubbed(self):
        a = self.app
        calls = []
        orig = (UI.S.start, UI.S.stop, C.steam_running)
        UI.S.start = lambda n, game, wait=True, log=print: calls.append(("start", n))
        UI.S.stop = lambda log=print: calls.append(("stop",))
        C.steam_running = lambda: True
        try:
            t = a.server_start(); t.join(5)
            UI.wait_until(a, lambda: not a.server_busy, 5)
            t = a.server_stop(); t.join(5)
            UI.wait_until(a, lambda: not a.server_busy, 5)
        finally:
            UI.S.start, UI.S.stop, C.steam_running = orig
        self.assertEqual(calls, [("start", 1), ("stop",)])
        a._server_tick()
        self.assertTrue(a.srv_label.cget("text").startswith("servers:"))

    def test_z_status_bar(self):
        a = self.app
        self.assertTrue(UI.wait_until(a, lambda: bool(a.status), 60))
        self.assertIn("found", a.st_game.cget("text"))
        self.assertIn("ffmpeg", a.st_ffmpeg.cget("text"))
        self.assertIn("Steam", a.st_steam.cget("text"))
        self.assertIn(str(len(a.replays)), a.st_replays.cget("text"))
        a.game_var.set(str(self.tmp))                     # wrong folder -> error + empty table
        a.apply_game_dir()
        self.assertIsNone(a.game)
        self.assertEqual(a.replays, [])
        self.assertEqual(self.msgs[-1][0], "error")


if __name__ == "__main__":
    unittest.main()
