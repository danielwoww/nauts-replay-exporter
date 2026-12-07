"""One real end-to-end export through the GUI's code path (App.start_export -> ExportRunner -> jobs.export).

Starts ONE game instance (~1-2 min), 1 clip of 3 s, nvenc, 640x360. Needs Steam running.
Run from the repository root:  python gui\\tests\\e2e_export.py [--replay NAME --start S --out DIR]
"""
from __future__ import annotations
import os, tempfile

import argparse
import json
import shutil
import subprocess
import sys
import tkinter as tk
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent))

import core as C                    # noqa: E402
import nauts_gui as UI              # noqa: E402
from nautsexport import jobs as J   # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", default="Replay_2026_04_30_19_17_11")
    ap.add_argument("--start", type=float, default=112)
    ap.add_argument("--out", default=str(Path(os.environ.get("NAUTS_TEST_DIR", tempfile.gettempdir())) / "gui_test_out"))
    ap.add_argument("--closecall", metavar="MOMENTS_JSON",
                    help="instead: export the first close call (2 s) of this moments.json via the Moments tab")
    a = ap.parse_args()
    from nautsexport import game as G
    if hasattr(G, "steam_running") and not G.steam_running():
        sys.exit("Steam is not running - start Steam first (export test skipped)")

    # never collide with another instance working on the same replay (output names are per replay)
    busy = [cl for _, cl in C.list_game_processes()]
    for cl in busy:
        job = cl.split("-nautsjob", 1)[1].strip().strip('"') if "-nautsjob" in cl else ""
        if job and Path(job).exists() and a.replay in Path(job).read_text(encoding="utf-8", errors="replace"):
            sys.exit(f"another game instance is exporting {a.replay} - wait or pass --replay")

    root = tk.Tk(); root.withdraw()
    app = UI.App(root, None)
    app.info = app.error = lambda m: print("dialog:", m)
    app.confirm = lambda m: True
    assert UI.wait_until(app, lambda: not app.loading and app.replays, 120), "replays did not load"
    if a.closecall:
        app.cc_pre.set(1); app.cc_post.set(1)
        for k, var in app.cc_kinds.items():
            var.set(k in ("just_enough", "low_hp_player", "skillshot_kill"))
        cc = app.load_closecalls(a.closecall)
        assert cc, "no close calls loaded"
        busy_text = " ".join(busy)
        clip = next(c for c in cc if c.replay not in busy_text)
        app.mo_tree.set_checked([clip.id])
        print("close call:", clip.replay, clip.start, clip.duration, clip.meta)
        app.set_gui_settings(C.GuiSettings(quality="nvenc", resolution="640x360", output=a.out, workers=1))
        runner = app.start_export()
        return finish(app, root, runner)
    r = app.by_name[a.replay]
    assert r.version == 423, r.version
    clip = J.Clip(id="gui1", replay=r.name, replay_id=r.replay_id, start=a.start, duration=3,
                  player=r.local_player.name if r.local_player else "", camera="follow", version=r.version,
                  name=f"{r.name.removeprefix('Replay_')}_gui_e2e")
    app._add_clips([clip], check=True)
    app.set_gui_settings(C.GuiSettings(quality="nvenc", resolution="640x360", output=a.out, workers=1, server=False))
    runner = app.start_export()
    return finish(app, root, runner)


def finish(app, root, runner):
    assert runner is not None, "export did not start (see dialog above)"
    assert UI.wait_until(app, lambda: not runner.running(), 900), "export did not finish in 15 min"
    UI.wait_until(app, lambda: str(app.btn_export.cget("state")) == "normal", 10)
    print("log:\n" + app.log_text.get("1.0", "end"))
    print("results list:", list(app.results_list.get(0, "end")))
    print("progress label:", app.ex_label.cget("text"))
    sm = runner.summary()
    root.destroy()
    if not sm["ok"]:
        sys.exit(f"export failed: {json.dumps(sm, default=str)}")
    f = Path(next(iter(sm["ok"].values()))["file"])
    probe = shutil.which("ffprobe")
    if probe:
        info = subprocess.run([probe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=codec_name,width,height,avg_frame_rate:format=duration", "-of", "json", str(f)],
                              capture_output=True, text=True).stdout
        print("ffprobe:", info)
    print("OK", f, f.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
