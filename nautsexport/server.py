"""Export server: game instances that stay running and take job files from a queue folder.

Starting the game costs ~45 s (loading + menu); a server pays that once. Each server is
`Awesomenauts.exe -nautsserver <queue folder>`; the exporter DLL processes every *.job file that appears
(oldest name first), writes <job>.log / <job>.result, renames the job to *.job.done and waits for the next.
A file named "quit" in the queue folder stops it.
"""
from __future__ import annotations

import ctypes
import json
import os
import time
from pathlib import Path

from . import game as G
from .jobs import start_game, window_args

STATE_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "nautsexport" / "server"
STATE = STATE_DIR / "servers.json"


def pid_alive(pid: int) -> bool:
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return code.value == 259                                           # STILL_ACTIVE


def _load() -> list[dict]:
    return json.loads(STATE.read_text()) if STATE.exists() else []


def running_queues() -> list[dict]:
    out = []
    for s in _load():
        if pid_alive(s["pid"]):
            out.append({"index": s["index"], "pid": s["pid"], "queue": Path(s["queue"])})
    return out


def start(count: int = 1, game_dir=None, wait: bool = True, log=print, window: str = "",
          hidden: bool = False, offline_wait: int = 20) -> list[dict]:
    game = G.game_dir(game_dir)
    G.require_steam(log)
    G.install_exporter(game)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    servers = [s for s in _load() if pid_alive(s["pid"])]
    have = {s["index"] for s in servers}
    for i in range(count):
        if i in have:
            continue
        q = STATE_DIR / f"queue_{i}"
        q.mkdir(exist_ok=True)
        (q / "quit").unlink(missing_ok=True)
        (q / "server.log").unlink(missing_ok=True)
        for old in q.glob("*.job"):                   # unfinished jobs of a previous server: don't re-run
            old.replace(old.with_name(old.name + ".stale"))
        proc = start_game(game, "-nautsserver", str(q), *window_args(window, hidden, offline_wait))
        servers.append({"index": i, "pid": proc.pid, "queue": str(q), "started": time.time()})
        log(f"server {i}: pid {proc.pid}, queue {q}")
        time.sleep(5)
    STATE.write_text(json.dumps(servers, indent=1))
    if wait:                                                           # until every server reached its idle loop
        t0 = time.time()
        for s in servers:
            logf = Path(s["queue"]) / "server.log"
            while time.time() - t0 < 300:
                if logf.exists() and "menu ready" in logf.read_text(errors="replace"):
                    break
                if not pid_alive(s["pid"]):
                    log(f"server {s['index']} exited during start-up - see {logf}")
                    break
                time.sleep(2)
        log(f"{len(running_queues())} export server(s) ready")
    return servers


def stop(log=print) -> None:
    servers = _load()
    for s in servers:
        if pid_alive(s["pid"]):
            (Path(s["queue"]) / "quit").write_text("")
    t0 = time.time()
    while any(pid_alive(s["pid"]) for s in servers) and time.time() - t0 < 60:
        time.sleep(1)
    for s in servers:
        if pid_alive(s["pid"]):
            log(f"server {s['index']} did not stop - killing pid {s['pid']}")
            os.kill(s["pid"], 9)
    STATE.unlink(missing_ok=True)
    log("export servers stopped")


def status() -> list[dict]:
    out = []
    for s in _load():
        q = Path(s["queue"])
        out.append({"index": s["index"], "pid": s["pid"], "alive": pid_alive(s["pid"]), "queue": str(q),
                    "pending_jobs": len(list(q.glob("*.job"))), "finished_jobs": len(list(q.glob("*.job.done")))})
    return out
