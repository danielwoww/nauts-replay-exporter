"""Desktop GUI for the Awesomenauts replay exporter (tkinter, standard library only).

Run from the repository root:   python gui\\nauts_gui.py
Options:  --game-dir DIR   game folder (default: nautsexport.game.game_dir())
          --selftest       build the window, load replays, filter, search moments, exit (0 = ok)
          --autoclose S    close the window after S seconds (smoke test)
"""
from __future__ import annotations

import argparse
import copy
import os
import queue
import sys
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (str(ROOT), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import tkinter as tk                                      # noqa: E402
from tkinter import filedialog, messagebox, ttk            # noqa: E402

from nautsexport import game as G                          # noqa: E402
from nautsexport import jobs as J                          # noqa: E402
from nautsexport import server as S                        # noqa: E402
from nautsexport.replays import DISPLAY_NAMES, display_name  # noqa: E402

import core as C                                           # noqa: E402
from nautsexport import match_report, finders              # noqa: E402
import setup_app as SA                                     # noqa: E402
import tips as TIPS                                        # noqa: E402
from nautsexport import __version__                        # noqa: E402

CHECK, UNCHECK = "☑", "☐"


class Tooltip:
    """Explanation that pops up while the mouse rests on a widget."""

    def __init__(self, widget, text: str, delay: int = 450):
        self.widget, self.text, self.delay = widget, text, delay
        self.win = None
        self.job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _ev=None):
        self._cancel()
        self.job = self.widget.after(self.delay, self._show)

    def _cancel(self):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None

    def _show(self):
        if self.win or not self.text:
            return
        x = self.widget.winfo_rootx() + 12
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.win = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tk.Label(tw, text=self.text, justify="left", background="#ffffe8", relief="solid", borderwidth=1,
                 wraplength=420, font=("Segoe UI", 9), padx=6, pady=4).pack()

    def _hide(self, _ev=None):
        self._cancel()
        if self.win:
            self.win.destroy()
            self.win = None


def tip(widget, text: str):
    """Attach a hover explanation to a widget (returns the widget)."""
    if text:
        Tooltip(widget, text)
    return widget
INSERT_CHUNK = 1500                                        # Treeview rows inserted per UI tick


class SortableTree(ttk.Frame):
    """A Treeview with scrollbars and click-to-sort headings. Rows are (iid, values dict)."""

    def __init__(self, master, columns, headings=None, widths=None, check=False, height=15):
        super().__init__(master)
        self.columns = list(columns)
        self.check = check
        cols = (["check"] if check else []) + self.columns
        self.tree = ttk.Treeview(self, columns=cols, show="headings", selectmode="extended", height=height)
        ys = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew"); ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1); self.columnconfigure(0, weight=1)
        if check:
            self.tree.heading("check", text=CHECK)
            self.tree.column("check", width=34, stretch=False, anchor="center")
        for c in self.columns:
            self.tree.heading(c, text=(headings or {}).get(c, c.title()), command=lambda c=c: self.sort_by(c))
            self.tree.column(c, width=(widths or {}).get(c, 100), anchor="w")
        self.rows: dict[str, dict] = {}
        self.checked: set[str] = set()
        self.order: list[str] = []
        self.sort_col, self.sort_rev = None, False
        self._pending: list[str] = []
        self._fill_job = None
        self.on_change = lambda: None

    # -- data
    def set_rows(self, rows: list[tuple[str, dict]], checked: set[str] | None = None) -> None:
        self.rows = dict(rows)
        self.order = [iid for iid, _ in rows]
        self.checked = set(checked or ()) & set(self.rows)
        if self.sort_col:
            self._sort_order(self.sort_col, self.sort_rev)
        self._refill()

    def add_rows(self, rows: list[tuple[str, dict]], check: bool = False) -> None:
        for iid, v in rows:
            self.rows[iid] = v
            self.order.append(iid)
            if check:
                self.checked.add(iid)
        self._refill()

    def remove(self, iids) -> None:
        iids = set(iids)
        self.order = [i for i in self.order if i not in iids]
        for i in iids:
            self.rows.pop(i, None)
        self.checked -= iids
        self._refill()

    def _values(self, iid):
        v = self.rows[iid]
        vals = [v.get(c, "") for c in self.columns]
        return ([CHECK if iid in self.checked else UNCHECK] if self.check else []) + vals

    def _refill(self) -> None:
        if self._fill_job is not None:
            try:
                self.after_cancel(self._fill_job)
            except tk.TclError:
                pass
            self._fill_job = None
        self.tree.delete(*self.tree.get_children())
        self._pending = list(self.order)
        self._fill_more()
        self.on_change()

    def _fill_more(self) -> None:
        chunk, self._pending = self._pending[:INSERT_CHUNK], self._pending[INSERT_CHUNK:]
        for iid in chunk:
            self.tree.insert("", "end", iid=iid, values=self._values(iid), tags=self.rows[iid].get("_tags", ()))
        self._fill_job = self.after(1, self._fill_more) if self._pending else None

    def flush(self) -> None:
        """Insert all pending rows now (tests)."""
        while self._pending:
            if self._fill_job is not None:
                self.after_cancel(self._fill_job)
                self._fill_job = None
            self._fill_more()

    # -- sorting
    def _key(self, iid, col):
        v = self.rows[iid]
        k = v.get("_sort", {}).get(col, v.get(col, ""))
        return (0, k) if isinstance(k, (int, float)) else (1, str(k).lower()) if not hasattr(k, "year") else (0, k)

    def _sort_order(self, col, rev):
        try:
            self.order.sort(key=lambda i: self._key(i, col), reverse=rev)
        except TypeError:
            self.order.sort(key=lambda i: str(self._key(i, col)[1]), reverse=rev)

    def sort_by(self, col, rev=None) -> None:
        self.sort_rev = (not self.sort_rev if self.sort_col == col else False) if rev is None else rev
        self.sort_col = col
        self._sort_order(col, self.sort_rev)
        for c in self.columns:
            t = self.tree.heading(c, "text").rstrip(" ▲▼")
            self.tree.heading(c, text=t + ((" ▼" if self.sort_rev else " ▲") if c == col else ""))
        self._refill()

    # -- checks
    def set_checked(self, iids, on=True) -> None:
        for iid in iids:
            if iid not in self.rows:
                continue
            (self.checked.add if on else self.checked.discard)(iid)
            if self.tree.exists(iid):
                self.tree.set(iid, "check", CHECK if on else UNCHECK)
        self.on_change()

    def toggle(self, iids) -> None:
        for iid in iids:
            self.set_checked([iid], iid not in self.checked)

    def selection(self) -> list[str]:
        return list(self.tree.selection())


class App:
    def __init__(self, root: tk.Tk, game_path: str | None = None, presets_dir: Path = C.PRESETS_DIR,
                 load_on_start: bool = True):
        self.root = root
        self.presets_dir = Path(presets_dir)
        self.q: queue.Queue = queue.Queue()
        self.callback_errors: list[str] = []
        root.report_callback_exception = self._callback_error
        root.title(f"{SA.APP_NAME} {__version__} (unofficial Awesomenauts replay exporter)")
        root.geometry("1360x880")
        root.minsize(1000, 640)
        style = ttk.Style(root)
        style.configure("Treeview", rowheight=24)
        style.configure("Treeview.Heading", font="TkHeadingFont")
        style.configure("TNotebook.Tab", padding=(9, 4))

        self.game: Path | None = C.find_game(game_path)
        self.replays = []                      # every replay (all versions)
        self.filtered = []                     # after the replay filter
        self.by_name = {}
        self.clips: dict[str, J.Clip] = {}     # moment list, by clip id
        self.runner: C.ExportRunner | None = None
        self.load_gen = 0
        self.search_cancel: threading.Event | None = None
        self.loading = False
        self.searching = False
        self.server_busy = False
        self.status = {}

        self.game_var = tk.StringVar(value=str(self.game) if self.game else (game_path or str(G.DEFAULT_GAME_DIR)))
        self._build_toolbar()
        nb = ttk.Notebook(root)
        nb.pack(fill="both", expand=True, padx=4, pady=2)
        self.nb = nb
        self.tab_replays = ttk.Frame(nb); self.tab_moments = ttk.Frame(nb); self.tab_export = ttk.Frame(nb)
        nb.add(self.tab_replays, text="1  Replays"); nb.add(self.tab_moments, text="2  Moments")
        nb.add(self.tab_export, text="3  Export")
        self._build_replays_tab()
        self._build_moments_tab()
        self._build_export_tab()
        self._build_statusbar()
        self._poll()
        self._server_tick()
        self.n_tips = TIPS.apply(self, tip)       # hover explanations on every setting
        self.set_app_icon()
        self.setup_win = None
        self.auto_setup = load_on_start          # open the setup window if something is missing (first status)
        self.refresh_status()
        if load_on_start:
            self.load_replays()

    # ================================================================ plumbing
    def _callback_error(self, exc, val, tb):
        text = "".join(traceback.format_exception(exc, val, tb))
        self.callback_errors.append(text)
        sys.stderr.write(text)
        try:
            self.log(f"internal error: {val}")
        except Exception:                                   # noqa: BLE001
            pass

    def post(self, fn, *args):
        """Run fn(*args) on the UI thread (from any thread)."""
        self.q.put((fn, args))

    def pump(self) -> None:
        while True:
            try:
                fn, args = self.q.get_nowait()
            except queue.Empty:
                return
            try:
                fn(*args)
            except Exception:                               # noqa: BLE001
                self._callback_error(*sys.exc_info())

    def _poll(self):
        self.pump()
        self.root.after(80, self._poll)

    def bg(self, target, *args, name="worker"):
        t = threading.Thread(target=target, args=args, name=name, daemon=True)
        t.start()
        return t

    # dialogs (replaced by tests)
    def ask_open(self, **kw):
        return filedialog.askopenfilename(parent=self.root, **kw)

    def ask_save(self, **kw):
        return filedialog.asksaveasfilename(parent=self.root, **kw)

    def ask_dir(self, **kw):
        return filedialog.askdirectory(parent=self.root, **kw)

    def info(self, msg):
        messagebox.showinfo("nautsexport", msg, parent=self.root)

    def error(self, msg):
        messagebox.showerror("nautsexport", msg, parent=self.root)

    def confirm(self, msg) -> bool:
        return messagebox.askyesno("nautsexport", msg, parent=self.root)

    def ask_string(self, prompt, initial=""):
        from tkinter import simpledialog
        return simpledialog.askstring("nautsexport", prompt, initialvalue=initial, parent=self.root)

    # ================================================================ toolbar + status bar
    def _build_toolbar(self):
        f = ttk.Frame(self.root)
        f.pack(fill="x", padx=4, pady=(4, 0))
        ttk.Label(f, text="Game folder:").pack(side="left")
        ttk.Entry(f, textvariable=self.game_var, width=70).pack(side="left", padx=4, fill="x", expand=True)
        ttk.Button(f, text="Browse...", command=self.browse_game).pack(side="left")
        ttk.Button(f, text="Reload replays", command=self.apply_game_dir).pack(side="left", padx=4)
        ttk.Button(f, text="Setup...", command=self.open_setup).pack(side="left")

    def _build_statusbar(self):
        f = ttk.Frame(self.root, relief="sunken", padding=(4, 1))
        f.pack(fill="x", side="bottom")
        self.st_game = ttk.Label(f, text="game: ?"); self.st_game.pack(side="left", padx=(0, 12))
        self.st_dll = ttk.Label(f, text="exporter: ?"); self.st_dll.pack(side="left", padx=12)
        self.st_ffmpeg = ttk.Label(f, text="ffmpeg: ?"); self.st_ffmpeg.pack(side="left", padx=12)
        self.st_steam = ttk.Label(f, text="Steam: ?"); self.st_steam.pack(side="left", padx=12)
        self.st_replays = ttk.Label(f, text="replays: -"); self.st_replays.pack(side="left", padx=12)
        self.st_msg = ttk.Label(f, text=""); self.st_msg.pack(side="right")

    def browse_game(self):
        d = self.ask_dir(title="Awesomenauts game folder", initialdir=self.game_var.get() or None)
        if d:
            self.game_var.set(d)
            self.apply_game_dir()

    def set_app_icon(self):
        """Window/taskbar icon: the app's own icon (installer/app.ico)."""
        try:
            ico = SA.app_icon()
            if ico:
                self.root.iconbitmap(default=str(ico))
        except Exception:                                   # noqa: BLE001 - cosmetic only
            pass

    def apply_game_dir(self):
        self.game = C.find_game(self.game_var.get().strip())
        if not self.game:
            self.error(f"Awesomenauts.exe not found in {self.game_var.get()}")
        self.refresh_status()
        self.load_replays()

    def refresh_status(self):
        game = self.game
        self.st_game.config(text=f"game: {'found' if game else 'NOT FOUND'}")
        self.st_dll.config(text="exporter: ...")
        self.st_ffmpeg.config(text="ffmpeg: checking...")

        def work():
            info = C.status_info(game)
            self.post(self._show_status, info)
        self.bg(work, name="status")

    def _show_status(self, info):
        self.status = info
        st = info.get("steam")
        self.st_steam.config(text="Steam: " + ("running" if st else "not running (offline mode)" if st is False else "?"))
        if not info.get("game"):
            self.st_dll.config(text="exporter: -"); self.st_ffmpeg.config(text="ffmpeg: -")
            return
        self.st_dll.config(text="exporter DLL: " + ("installed" if info["exporter"] else "not installed (installs on export)"))
        self.st_ffmpeg.config(text="ffmpeg: " + info["ffmpeg_text"])
        self._fit_quality(info)
        if self.auto_setup:
            self.auto_setup = False
            if not info["exporter"] or not (info.get("ffmpeg") or {}).get("gpl_ffmpeg"):
                self.open_setup()

    def _fit_quality(self, info):
        """Pick a quality this PC's encoder supports (nvenc needs an NVIDIA card + a full ffmpeg)."""
        fs = info.get("ffmpeg") or {}
        q = self.v["quality"].get()
        ok = {"nvenc": fs.get("nvenc"), "x264-high": fs.get("libx264"), "x264-average": fs.get("libx264")}.get(q, True)
        if not ok:
            new = SA.best_quality("nvenc" if fs.get("nvenc") else "x264" if fs.get("libx264") else "mpeg")
            self.v["quality"].set(new)
            if new.startswith("mpeg") and not (fs.get("gpl_ffmpeg")):
                self.v["convert"].set("none")
            self.log(f"quality '{q}' isn't available on this PC - using '{new}' (Setup... can add a better encoder)")

    def open_setup(self):
        if self.setup_win and self.setup_win.winfo_exists():
            self.setup_win.lift(); return
        self.setup_win = SA.SetupWindow(self.root, self.game, on_done=self._setup_done)

    def _setup_done(self, game):
        if game and game != self.game:
            self.game_var.set(str(game))
            self.apply_game_dir()
        else:
            self.refresh_status()

    def set_msg(self, text):
        self.st_msg.config(text=text)

    # ================================================================ tab 1: replays
    def _build_replays_tab(self):
        t = self.tab_replays
        f = ttk.LabelFrame(t, text="Filter", padding=4)
        f.pack(fill="x", padx=4, pady=4)
        self.f_player = tk.StringVar(); self.f_char = tk.StringVar(); self.f_char_any = tk.BooleanVar(value=True)
        self.f_map = tk.StringVar(); self.f_from = tk.StringVar(); self.f_to = tk.StringVar()
        self.f_version = tk.StringVar(); self.f_playable = tk.BooleanVar(value=True)
        r0 = ttk.Frame(f); r0.pack(fill="x")
        ttk.Label(r0, text="Player name contains").pack(side="left")
        e = self.rep_player = ttk.Combobox(r0, textvariable=self.f_player, width=20)
        e.pack(side="left", padx=(2, 10))
        e.bind("<<ComboboxSelected>>", lambda ev: self.apply_filter())
        e.bind("<Return>", lambda ev: self.apply_filter())
        ttk.Label(r0, text="Character").pack(side="left")
        self.cb_char = ttk.Combobox(r0, textvariable=self.f_char, width=22)
        self.cb_char.pack(side="left", padx=2)
        ttk.Checkbutton(r0, text="played by anyone", variable=self.f_char_any,
                        command=self.apply_filter).pack(side="left", padx=(0, 10))
        ttk.Label(r0, text="Map").pack(side="left")
        self.cb_map = ttk.Combobox(r0, textvariable=self.f_map, width=14, state="readonly")
        self.cb_map.pack(side="left", padx=(2, 10))
        r1 = ttk.Frame(f); r1.pack(fill="x", pady=(4, 0))
        ttk.Label(r1, text="Date from").pack(side="left")
        ttk.Entry(r1, textvariable=self.f_from, width=11).pack(side="left", padx=2)
        ttk.Label(r1, text="to").pack(side="left")
        ttk.Entry(r1, textvariable=self.f_to, width=11).pack(side="left", padx=(2, 4))
        ttk.Label(r1, text="(YYYY-MM-DD)").pack(side="left", padx=(0, 10))
        ttk.Label(r1, text="Version").pack(side="left")
        self.cb_version = ttk.Combobox(r1, textvariable=self.f_version, width=8, state="readonly")
        self.cb_version.pack(side="left", padx=(2, 10))
        ttk.Checkbutton(r1, text="playable only (build 423 can export)", variable=self.f_playable).pack(side="left")
        ttk.Button(r1, text="Apply filter", command=self.apply_filter).pack(side="left", padx=(16, 4))
        ttk.Button(r1, text="Reset", command=self.reset_filter).pack(side="left")
        for cb in (self.cb_char, self.cb_map, self.cb_version):
            cb.bind("<<ComboboxSelected>>", lambda ev: self.apply_filter())

        g = ttk.Frame(t); g.pack(fill="x", padx=4)
        self.rep_count = ttk.Label(g, text="")
        self.rep_count.pack(side="left")
        self.rep_progress = ttk.Progressbar(g, length=240, mode="determinate")
        self.rep_progress.pack(side="right")
        ttk.Button(g, text="Add whole matches",
                   command=self.add_matches_selected_replays).pack(side="right", padx=8)
        ttk.Button(g, text="Explore selected…", command=self.goto_search_selected).pack(side="right")

        panes = ttk.Panedwindow(t, orient="vertical")
        panes.pack(fill="both", expand=True, padx=4, pady=4)
        self.rep_tree = SortableTree(panes, C.REPLAY_COLUMNS, height=8,
                                     headings={"player": "Local player", "character": "Character"},
                                     widths={"date": 130, "map": 110, "length": 60, "version": 60, "player": 180,
                                             "character": 100, "playable": 60})
        panes.add(self.rep_tree, weight=3)
        self._build_scoreboard(panes)
        self.rep_tree.tree.bind("<<TreeviewSelect>>", self._match_selected)

    def _build_scoreboard(self, panes):
        frame = ttk.Frame(panes)
        panes.add(frame, weight=2)
        bar = ttk.Frame(frame, padding=(2, 5))
        bar.pack(fill="x")
        self.score_title = ttk.Label(bar, font="TkHeadingFont")
        self.score_title.pack(side="left")
        self.score_buttons = []
        for label, mode in (("Player kills", "player"), ("Character kills", "character"),
                            ("All match kills", "match"), ("Filter library", "library")):
            button = ttk.Button(bar, text=label, command=lambda mode=mode: self.explore_match(mode))
            button.pack(side="right", padx=2)
            self.score_buttons.append(button)
        self.score = SortableTree(frame, C.SCORE_COLUMNS, height=7,
                                  headings={"kd": "K/D", "damage": "Damage dealt", "taken": "Taken",
                                            "earned": "Solar earned", "skillshots": "Skillshot kills"},
                                  widths=dict(team=54, player=185, character=125, kills=46, deaths=54,
                                              kd=55, damage=104, taken=72, healing=64, earned=90, skillshots=95))
        self.score.tree.configure(selectmode="browse")
        self.score.tree.tag_configure("Red", background="#fcebec", foreground="#722535")
        self.score.tree.tag_configure("Blue", background="#e8f2ff", foreground="#163f73")
        self.score.tree.bind("<Double-1>", lambda e: self.explore_match("player")
                             if self.score.tree.identify_row(e.y) else None)
        self.score.tree.bind("<Return>", lambda e: self.explore_match("player"))
        self.score.tree.bind("<<TreeviewSelect>>", lambda e: self._score_actions())
        self.score_note = ttk.Label(frame, padding=(4, 3))
        self.score_note.pack(side="bottom", fill="x")
        self.score.pack(fill="both", expand=True)
        self._reports = {}
        self._score_generation = 0
        self._score_job = None
        self._match_selected(clear=True)

    def _score_actions(self):
        for i, button in enumerate(self.score_buttons):
            enabled = self.report and (i == 2 or self.score.selection())
            button.configure(state="normal" if enabled else "disabled")

    def _match_selected(self, event=None, clear=False):
        self._score_generation += 1
        generation = self._score_generation
        if self._score_job is not None:
            self.root.after_cancel(self._score_job)
            self._score_job = None
        self.report = None
        self.score.set_rows([])
        self._score_actions()
        self.score_note.configure(text="Select a player to explore their kills and finishing abilities.")
        selected = [] if clear else self.selected_replays()
        if len(selected) != 1:
            self.score_title.configure(text="Select one replay for the scoreboard")
            return
        rep = selected[0]
        if not C.closecall_readable(rep):
            self.score_title.configure(text="Unsupported replay version")
            return
        if rep.name in self._reports:
            self._show_report(generation, self._reports[rep.name])
            return
        self.score_title.configure(text="Reading match…")

        def work():
            try:
                report = match_report(rep)
            except Exception as exc:
                self.post(self._show_report, generation, None, str(exc))
            else:
                self.post(self._show_report, generation, report)

        def start():
            self._score_job = None
            self.bg(work, name="scoreboard")

        self._score_job = self.root.after(180, start)

    def _show_report(self, generation, report, error=""):
        if generation != self._score_generation:
            return
        if report is None:
            self.score_title.configure(text="Could not read match")
            self.score_note.configure(text=error)
            return
        if len(self._reports) >= 16 and report["replay"] not in self._reports:
            self._reports.pop(next(iter(self._reports)))
        self._reports[report["replay"]] = self.report = report
        winner = C.TEAM_NAMES.get(report["winner"], "Undetermined")
        red, blue = (sum(m["killer_team"] == team for m in report["moments"]) for team in (0, 1))
        title = f"Winner   {winner}     ·     Player kills    Red  {red}   /   Blue  {blue}"
        self.score_title.configure(text=title)
        note = "Last recorded totals    ·    — unavailable    ·    ∞ no deaths    ·    * player kill feed only"
        if not report["complete_counters"]:
            note += "    ·    Incomplete counters"
        self.score_note.configure(text=note)
        rows = [(str(i), C.score_row(p)) for i, p in enumerate(report["players"])]
        rows.sort(key=lambda pair: (pair[1]["team"] != "Red", -pair[1].get("_sort", {}).get("damage", 0)))
        for key, row in rows:
            row["_tags"] = (row["team"],)
        self.score.set_rows(rows)
        self._score_actions()

    def explore_match(self, mode):
        if not self.report or (mode != "match" and not self.score.selection()):
            return
        self.reset_kill_filters()
        if mode != "match":
            player = self.report["players"][int(self.score.selection()[0])]
            self.cc_char.set(display_name(player["character"]))
            if mode in ("player", "library"):
                name = player["recorded_name"]
                actual = next((m["killer"] for m in self.report["moments"]
                               if m["killer"].strip().casefold() == name), player["name"])
                self.cc_player.set(actual)
                self.cc_team.set(C.TEAM_NAMES.get(player["team"], ""))
                if mode == "library":
                    self.f_player.set(player["name"])
                    self.f_char.set(self.cc_char.get())
                    self.cc_team.set("")
                    self.mq_scope.set("filtered")
                    self.apply_filter()
                    self.set_msg("Library filtered by player and character. Open Moments and choose Find kills.")
                    return
        self.goto_search_selected()
        self.cc_path.set("")
        self._use_records(self.report["moments"], {self.report["replay"]})

    def load_replays(self):
        self._match_selected(clear=True)
        self._reports.clear()
        self.cc_records = None
        self.load_gen += 1
        gen = self.load_gen
        self.replays, self.filtered = [], []
        self.rep_tree.set_rows([])
        if not self.game:
            self.rep_count.config(text="game folder not found - choose it above")
            self.st_replays.config(text="replays: -")
            return
        rdir = G.replays_dir(self.game)
        self.loading = True
        self.rep_count.config(text=f"loading replays from {rdir} ...")
        self.rep_progress.config(value=0, maximum=1)

        def work():
            try:
                rs = C.load_replays(rdir, progress=lambda d, n: self.post(self._load_progress, gen, d, n))
                self.post(self._loaded, gen, rs, None)
            except Exception as e:                          # noqa: BLE001
                self.post(self._loaded, gen, [], f"{type(e).__name__}: {e}")
        self.bg(work, name="load-replays")

    def _load_progress(self, gen, done, total):
        if gen == self.load_gen:
            self.rep_progress.config(maximum=max(total, 1), value=done)
            self.rep_count.config(text=f"loading replays... {done}/{total}")

    def _loaded(self, gen, rs, err):
        if gen != self.load_gen:
            return
        self.loading = False
        if err:
            self.rep_count.config(text=f"loading failed: {err}")
            return
        self.replays = rs
        self.by_name = {r.name: r for r in rs}
        players = [""] + sorted({p.name for r in rs for p in r.players if p.name}, key=str.casefold)
        self.rep_player.configure(values=players)
        self.mq_player_cb.configure(values=players)
        self.cc_player_cb.configure(values=players)
        d = C.distinct(rs)
        self.cb_map.config(values=[""] + d["maps"])
        self.cb_version.config(values=[""] + [str(v) for v in d["versions"]])
        labels = [""] + sorted(C.character_label(c) for c in d["classes"])
        self.cb_char.config(values=labels)
        self.mq_char_cb.config(values=labels)
        self.cc_char_cb.config(values=labels)
        n_play = sum(1 for r in rs if C.playable(r))
        self.st_replays.config(text=f"replays: {len(rs)} ({n_play} playable)")
        self.apply_filter()

    def current_filter(self) -> C.ReplayFilter:
        return C.ReplayFilter(player=self.f_player.get(), character=self.f_char.get(),
                              character_anyone=self.f_char_any.get() and not self.f_player.get().strip(), map=self.f_map.get(),
                              date_from=self.f_from.get(), date_to=self.f_to.get(), version=self.f_version.get(),
                              playable_only=self.f_playable.get())

    def apply_filter(self):
        try:
            self.filtered = C.filter_replays(self.replays, self.current_filter())
        except C.GuiError as e:
            self.error(str(e)); return
        self._match_selected(clear=True)
        self.rep_tree.set_rows([(r.name, C.replay_row(r)) for r in self.filtered])
        if self.rep_tree.sort_col is None:
            self.rep_tree.sort_by("date", rev=True)
        self.rep_count.config(text=f"{len(self.filtered)} of {len(self.replays)} replays")

    def reset_filter(self):
        for v in (self.f_player, self.f_char, self.f_map, self.f_from, self.f_to, self.f_version):
            v.set("")
        self.f_char_any.set(True); self.f_playable.set(True)
        self.apply_filter()

    def selected_replays(self):
        return [self.by_name[i] for i in self.rep_tree.selection() if i in self.by_name]

    def goto_search_selected(self):
        self.mq_scope.set("selected")
        self.search_modes.select(self.kill_tab)
        self.nb.select(self.tab_moments)

    def add_matches_selected_replays(self):
        rs = self.selected_replays()
        if not rs:
            self.info("Select one or more replays in the table first."); return
        q = self.current_query()
        self._add_clips(C.matches_for(rs, q.player, q.character, self.clips.values()), check=True)
        self.nb.select(self.tab_moments)

    # ================================================================ tab 2: moments
    def _build_moments_tab(self):
        t = self.tab_moments
        scope = ttk.Frame(t, padding=(5, 4))
        scope.pack(fill="x")
        self.mq_scope = tk.StringVar(value="filtered")
        ttk.Label(scope, text="Search in", font="TkHeadingFont").pack(side="left", padx=(0, 8))
        ttk.Radiobutton(scope, text="Filtered replays", value="filtered", variable=self.mq_scope).pack(side="left")
        ttk.Radiobutton(scope, text="Selected replays", value="selected", variable=self.mq_scope).pack(side="left", padx=8)
        self.mq_append = tk.BooleanVar(value=False)
        ttk.Checkbutton(scope, text="Append to existing clips", variable=self.mq_append).pack(side="right")
        self.search_modes = ttk.Notebook(t)
        self.search_modes.pack(fill="x", padx=4, pady=(0, 5))
        self.kill_tab = ttk.Frame(self.search_modes, padding=5)
        f = ttk.Frame(self.search_modes, padding=5)
        self.search_modes.add(self.kill_tab, text="  Kills & abilities  ")
        self.search_modes.add(f, text="  Multikills, deaths & announcements  ")
        self.mq_kinds = {k: tk.BooleanVar(value=(k == "multikills")) for k in C.KINDS}
        r0 = ttk.Frame(f); r0.pack(fill="x")
        ttk.Label(r0, text="Find:").pack(side="left")
        for k in C.KINDS:
            ttk.Checkbutton(r0, text=k.replace("_", " "), variable=self.mq_kinds[k]).pack(side="left", padx=4)
        self.mq_anyone = tk.BooleanVar(value=False)
        ttk.Checkbutton(r0, text="first bloods / sprees by anyone", variable=self.mq_anyone).pack(side="left", padx=8)
        r1 = ttk.Frame(f); r1.pack(fill="x", pady=(4, 0))
        self.mq_player = tk.StringVar(); self.mq_char = tk.StringVar()
        self.mq_min = tk.IntVar(value=2); self.mq_window = tk.DoubleVar(value=5.0)
        self.mq_pre = tk.DoubleVar(value=8.0); self.mq_post = tk.DoubleVar(value=4.0)
        ttk.Label(r1, text="Track player").pack(side="left")
        self.mq_player_cb = ttk.Combobox(r1, textvariable=self.mq_player, width=16)
        self.mq_player_cb.pack(side="left", padx=(2, 2))
        ttk.Label(r1, text="(empty = who recorded)").pack(side="left", padx=(0, 8))
        ttk.Label(r1, text="character").pack(side="left")
        self.mq_char_cb = ttk.Combobox(r1, textvariable=self.mq_char, width=20)
        self.mq_char_cb.pack(side="left", padx=(2, 8))
        ttk.Label(r1, text="min kills").pack(side="left")
        ttk.Spinbox(r1, from_=2, to=5, textvariable=self.mq_min, width=3).pack(side="left", padx=(2, 8))
        ttk.Label(r1, text="window s").pack(side="left")
        ttk.Spinbox(r1, from_=1, to=30, increment=0.5, textvariable=self.mq_window, width=5).pack(side="left", padx=(2, 8))
        ttk.Label(r1, text="pre s").pack(side="left")
        ttk.Spinbox(r1, from_=0, to=120, increment=1, textvariable=self.mq_pre, width=5).pack(side="left", padx=(2, 8))
        ttk.Label(r1, text="post s").pack(side="left")
        ttk.Spinbox(r1, from_=0, to=120, increment=1, textvariable=self.mq_post, width=5).pack(side="left", padx=2)
        r2 = ttk.Frame(f); r2.pack(fill="x", pady=(4, 0))
        self.mq_all = tk.BooleanVar()
        ttk.Checkbutton(r2, text="Every matching player", variable=self.mq_all).pack(side="left")
        self.btn_search = ttk.Button(r2, text="Search", command=self.search_moments)
        self.btn_search.pack(side="left", padx=(10, 2))
        self.btn_search_cancel = ttk.Button(r2, text="Stop", command=self.cancel_search, state="disabled")
        self.btn_search_cancel.pack(side="left")
        self.mq_progress = ttk.Progressbar(r2, length=200, mode="determinate")
        self.mq_progress.pack(side="right")
        self._build_closecall_frame(self.kill_tab)

        b = ttk.Frame(t); b.pack(fill="x", padx=4)
        ttk.Button(b, text="Check all", command=lambda: self.mo_tree.set_checked(self.mo_tree.order)).pack(side="left")
        ttk.Button(b, text="Check none", command=lambda: self.mo_tree.set_checked(self.mo_tree.order, False)).pack(side="left", padx=2)
        ttk.Button(b, text="Check selected", command=lambda: self.mo_tree.set_checked(self.mo_tree.selection())).pack(side="left", padx=2)
        ttk.Button(b, text="Uncheck selected", command=lambda: self.mo_tree.set_checked(self.mo_tree.selection(), False)).pack(side="left", padx=2)
        ttk.Button(b, text="Remove checked", command=self.remove_checked).pack(side="left", padx=(8, 2))
        ttk.Button(b, text="+ Stills", command=self.add_overview_checked).pack(side="left", padx=(8, 2))
        ttk.Button(b, text="+ Matches", command=self.add_matches_checked).pack(side="left", padx=2)
        ttk.Button(b, text="Save checked…", command=self.save_clip_list).pack(side="right")
        ttk.Button(b, text="Load clips…", command=self.load_clip_list).pack(side="right", padx=2)
        self.mo_count = ttk.Label(t, text="0 moments")
        self.mo_count.pack(fill="x", padx=4, pady=(4, 0))

        self.mo_tree = SortableTree(t, C.MOMENT_COLUMNS, check=True,
                                    headings={"time": "Time", "kind": "Kind", "victims": "Victims / killer",
                                              "start": "Clip start", "duration": "Length",
                                              "details": "Kill details", "hit": "Hit dmg"},
                                    widths={"replay": 140, "time": 55, "kind": 92, "victims": 155, "player": 145,
                                            "character": 108, "ability": 110, "hit": 65, "distance": 75,
                                            "camera": 70, "start": 70, "duration": 60, "details": 460})
        self.mo_tree.pack(fill="both", expand=True, padx=4, pady=4)
        self.mo_tree.on_change = self._update_moment_count
        tv = self.mo_tree.tree
        tv.bind("<Button-1>", self._moment_click, add="+")
        tv.bind("<space>", lambda ev: (self.mo_tree.toggle(self.mo_tree.selection()), "break")[1])

    # ---------------------------------------------------------------- close calls
    def _build_closecall_frame(self, t):
        self.cc_frame = t
        self.cc_records = None
        self.cc_loaded_scope = None
        self.cc_runner = None
        self.cc_path = tk.StringVar(value=str(C.default_moments_path() or ""))
        self.cc_kinds = {k: tk.BooleanVar(value=k == "kill") for k in C.CLOSECALL_KINDS}
        self.cc_unreliable = tk.BooleanVar()
        self.cc_player = tk.StringVar()
        self.cc_char = tk.StringVar()
        self.cc_team = tk.StringVar()
        self.cc_victim = tk.StringVar()
        self.cc_ability = tk.StringVar()
        self.cc_min_hit = tk.StringVar()
        self.cc_min_distance = tk.StringVar()
        self.cc_recorder = tk.BooleanVar()
        self.cc_pre = tk.DoubleVar(value=6)
        self.cc_post = tk.DoubleVar(value=3)

        def bar():
            row = ttk.Frame(t)
            row.pack(fill="x", pady=2)
            return row

        def combo(row, label, var, width, values=()):
            ttk.Label(row, text=label).pack(side="left")
            widget = ttk.Combobox(row, textvariable=var, width=width, values=values)
            widget.pack(side="left", padx=(4, 10))
            widget.bind("<Return>", lambda e: self.apply_kill_filters())
            return widget

        row = bar()
        self.cc_player_cb = combo(row, "Killer", self.cc_player, 19)
        tip(self.cc_player_cb, "Choose an exact player name. Leave blank for everyone.")
        self.cc_char_cb = combo(row, "Character", self.cc_char, 17)
        combo(row, "Team", self.cc_team, 6, ("", "Red", "Blue")).configure(state="readonly")
        self.cc_ability_cb = combo(row, "Ability", self.cc_ability, 17)
        tip(self.cc_ability_cb, "Choose a finisher or enter part of its name or icon. Blank includes unknown skills.")
        self.cc_victim_cb = combo(row, "Victim", self.cc_victim, 14)
        tip(self.cc_victim_cb, "Filter victim names by text, or choose one from the loaded kills.")

        row = bar()
        labels = ["All kills", "Single", "Just enough", "Low HP", "Skillshots", "Ability kills"]
        for key, label in zip(C.CLOSECALL_KINDS, labels):
            w = ttk.Checkbutton(row, text=label, variable=self.cc_kinds[key],
                                command=lambda key=key: self._toggle_kind(key))
            w.pack(side="left", padx=(0, 7))
            tip(w, C.CLOSECALL_TIPS[key])
        ttk.Checkbutton(row, text="Recorder only", variable=self.cc_recorder).pack(side="left", padx=8)
        ttk.Checkbutton(row, text="Include unreliable HP", variable=self.cc_unreliable).pack(side="left")
        row = bar()
        for label, var in (("Min hit damage", self.cc_min_hit), ("Min distance", self.cc_min_distance),
                           ("Before (s)", self.cc_pre), ("After (s)", self.cc_post)):
            ttk.Label(row, text=label).pack(side="left")
            w = ttk.Entry(row, textvariable=var, width=6)
            w.pack(side="left", padx=(4, 12))
            w.bind("<Return>", lambda e: self.apply_kill_filters())
        self.btn_cc_find = ttk.Button(row, text="Find kills", command=self.find_closecalls)
        self.btn_cc_find.pack(side="left", padx=3)
        tip(self.btn_cc_find, "Read all players in the selected scope, then apply these filters.")
        self.btn_cc_stop = ttk.Button(row, text="Stop", command=self.closecall_stop, state="disabled")
        self.btn_cc_stop.pack(side="left")
        self.btn_apply_kills = ttk.Button(row, text="Apply filters", command=self.apply_kill_filters)
        self.btn_apply_kills.pack(side="left", padx=5)
        tip(self.btn_apply_kills, "Filter the loaded kills instantly. Use Find kills to change the replay scope.")
        ttk.Button(row, text="Reset filters", command=self.reset_kill_filters).pack(side="left")

        row = bar()
        self.cc_status = ttk.Label(row, text="Blank filters include every player and character.", width=55)
        self.cc_status.pack(side="left", fill="x", expand=True)
        self.btn_cc_load = ttk.Button(row, text="Open results…", command=self.browse_closecall)
        self.btn_cc_load.pack(side="right")
        w = ttk.Entry(row, textvariable=self.cc_path, width=34, state="readonly")
        w.pack(side="right", padx=4)
        tip(w, "Loaded results file. A scoreboard search uses the selected replay directly.")

    def _toggle_kind(self, key):
        if key == "kill" and self.cc_kinds[key].get():
            for kind, var in self.cc_kinds.items():
                var.set(kind == "kill")
        elif key != "kill" and self.cc_kinds[key].get():
            self.cc_kinds["kill"].set(False)
        elif not any(v.get() for v in self.cc_kinds.values()):
            self.cc_kinds["kill"].set(True)

    def reset_kill_filters(self):
        for var in (self.cc_player, self.cc_char, self.cc_team, self.cc_ability, self.cc_victim,
                    self.cc_min_hit, self.cc_min_distance):
            var.set("")
        self.cc_recorder.set(False)
        self.cc_unreliable.set(False)
        self.cc_kinds["kill"].set(True)
        self._toggle_kind("kill")

    def browse_closecall(self):
        p = self.ask_open(title="Kill results", filetypes=[("Moments", "*.json *.json.gz"), ("All", "*.*")],
                          initialdir=str(C.CLOSECALL_DATA) if C.CLOSECALL_DATA.exists() else None)
        if p:
            if Path(p).name.startswith("Replay_"):
                self.error("That is a per-replay record, not a results file. Pick moments.json "
                           "(or use 'Find kills')."); return
            self.cc_path.set(p)
            self.load_closecalls()

    def _scope_replays(self):
        return self.selected_replays() if self.mq_scope.get() == "selected" else list(self.filtered)

    def load_closecalls(self, path=None, scope=None):
        path = path or self.cc_path.get().strip()
        if not path:
            self.error("Choose a results file or use Find kills first.")
            return None
        try:
            records = finders.read_moments(path)
        except (OSError, EOFError, ValueError) as exc:
            self.error(f"Cannot load results. {exc}")
            return None
        self.cc_path.set(str(path))
        names = set(scope) if scope is not None else {r.name for r in self._scope_replays()}
        return self._use_records(records, names)

    def _use_records(self, records, names):
        self.cc_records = [m for m in records if m.get("replay") in names]
        self.cc_loaded_scope = names
        for widget, key in ((self.cc_player_cb, "killer"), (self.cc_victim_cb, "victim"),
                            (self.cc_char_cb, "killer_class"), (self.cc_ability_cb, "ability")):
            values = {m[key] for m in self.cc_records if isinstance(m.get(key), str) and m[key]}
            if key == "ability":
                values = {v.replace("_", " ") for v in values}
            if key == "killer_class":
                values = {display_name(v) for v in values}
            widget.configure(values=[""] + sorted(values, key=str.casefold))
        return self.apply_kill_filters()

    def apply_kill_filters(self):
        if self.cc_records is None:
            return self.find_closecalls()
        if not self.game:
            self.error("Choose a game folder first.")
            return None
        try:
            pre, post = self.cc_pre.get(), self.cc_post.get()
            hit = float(self.cc_min_hit.get().strip() or 0)
            distance = float(self.cc_min_distance.get().strip() or 0)
            if not all(0 <= v < float("inf") for v in (pre, post, hit, distance)) or pre + post < 1:
                raise ValueError
        except (tk.TclError, ValueError):
            self.error("Use non-negative numbers for damage, distance and clip times, with at least one second total.")
            return None
        filters = C.KillFilter(self.cc_player.get(), self.cc_char.get(), self.cc_team.get(),
                               self.cc_victim.get(), self.cc_ability.get(), hit, distance, self.cc_recorder.get())
        kinds = [k for k, v in self.cc_kinds.items() if v.get()]
        try:
            clips = C.load_closecall(None, G.replays_dir(self.game), kinds, self.cc_unreliable.get(), pre, post,
                                     replays_by_name=self.by_name, moments=self.cc_records, filters=filters,
                                     existing=self.clips.values() if self.mq_append.get() else ())
        except C.GuiError as exc:
            self.error(str(exc))
            return None
        if not self.mq_append.get():
            self.clips = {}
            self.mo_tree.set_rows([])
        self._add_clips(clips)
        count = len(self.cc_loaded_scope)
        label = "replay" if count == 1 else "replays"
        msg = f"{len(clips):,} kills found   ·   {len(self.cc_records):,} loaded   ·   {count:,} {label}"
        self.set_msg(msg)
        self.cc_status.config(text=msg)
        return clips

    def find_closecalls(self):
        if not self.game:
            self.error("Game folder not found."); return None
        if not [k for k, v in self.cc_kinds.items() if v.get()]:
            self.error("Tick at least one kill category."); return None
        rs = [r for r in self._scope_replays() if C.closecall_readable(r)]
        if not rs:
            self.error("No replays to look in: choose 'all filtered replays' or select replays in tab 1 "
                       "(no supported recording in scope)."); return None
        names = [r.name for r in rs]
        cache = C.CLOSECALL_DATA / "binary-v1"
        cached = {p.name for p in cache.glob("*.moments-v1.json")}
        new = sum(f"{n}.moments-v1.json" not in cached for n in names)
        if new > 10 and not self.confirm(
                f"Read and cache {new} new replays? Large libraries can take a while. "
                "You can stop between replays and resume later."):
            return None
        C.CLOSECALL_DATA.mkdir(parents=True, exist_ok=True)
        scope_file = C.CLOSECALL_DATA / "_scope.txt"
        scope_file.write_text("\n".join(names), encoding="utf-8")
        out = C.CLOSECALL_DATA / "moments.json"
        analyze = C.closecall_command("analyze", out=out, replay_file=scope_file)
        analyze.append("--all-players")

        def load():
            self.cc_path.set(str(out))
            self.load_closecalls(str(out), scope=names)

        analyze += ["--replays-dir", str(G.replays_dir(self.game))]
        return self._cc_run(analyze, f"reading {len(names)} replays ...", load)

    def _cc_run(self, cmd, label, after=None):
        if self.cc_runner and self.cc_runner.running():
            self.error("A close-call job is already running."); return None
        for b in (self.btn_cc_find, self.btn_cc_load, self.btn_apply_kills):
            b.config(state="disabled")
        self.btn_cc_stop.config(state="normal")
        self.cc_status.config(text=label)
        self.log("close calls: " + label)

        def line(text):
            self.post(self.log, "closecall: " + text)
            self.post(self.cc_status.config, {"text": text[:80]})

        def finished(code):
            self.post(self._cc_finished, code, after)
        self.cc_runner = C.ProcessRunner(cmd, on_line=line, on_finished=finished, cwd=C.CLOSECALL_SCRIPT.parent.parent.parent)
        self.cc_runner.start()
        return self.cc_runner

    def _cc_finished(self, code, after):
        stopped = self.cc_runner.stopped if self.cc_runner else False
        self.btn_cc_stop.config(state="disabled")
        self.btn_cc_load.config(state="normal"); self.btn_cc_find.config(state="normal")
        self.btn_apply_kills.config(state="normal")
        msg = "stopped" if stopped else ("done" if code == 0 else f"failed (exit code {code}, see the log in tab 3)")
        self.cc_status.config(text=msg)
        self.log(f"close calls: {msg}")
        if code == 0 and not stopped and after:
            after()

    # kept for scripts/tests: the old two-step entry points
    def closecall_extract(self):
        return self.find_closecalls()

    def closecall_analyze(self, out=None):
        out = Path(out or (C.CLOSECALL_DATA / "moments.json"))
        cmd = C.closecall_command("analyze", player=self.mq_player.get().strip(), out=out)

        if self.game:
            cmd += ["--replays-dir", str(G.replays_dir(self.game))]

        def after():
            self.cc_path.set(str(out))
            self.load_closecalls(str(out))
        return self._cc_run(cmd, "analysing ...", after)

    def closecall_stop(self):
        if self.cc_runner and self.cc_runner.running():
            self.cc_runner.stop()

    def _moment_click(self, ev):
        tv = self.mo_tree.tree
        if tv.identify_region(ev.x, ev.y) == "heading" and tv.identify_column(ev.x) == "#1":
            allc = len(self.mo_tree.checked) == len(self.mo_tree.rows)
            self.mo_tree.set_checked(self.mo_tree.order, not allc)
            return "break"
        if tv.identify_column(ev.x) == "#1":
            iid = tv.identify_row(ev.y)
            if iid:
                self.mo_tree.toggle([iid])
                return "break"
        return None

    def _update_moment_count(self):
        n, k = len(self.mo_tree.rows), len(self.mo_tree.checked)
        kinds = {}
        for iid in self.mo_tree.checked:
            kd = self.mo_tree.rows[iid]["kind"]
            kinds[kd] = kinds.get(kd, 0) + 1
        detail = ", ".join(f"{v} {k_}" for k_, v in sorted(kinds.items()))
        self.mo_count.config(text=f"{n} moments, {k} checked" + (f"  ({detail})" if detail else ""))
        if hasattr(self, "ex_count"):
            self.ex_count.config(text=f"{k} checked clips will be exported")

    def current_query(self) -> C.MomentQuery:
        def num(var, typ, name):
            try:
                return typ(var.get())
            except (tk.TclError, ValueError):
                raise C.GuiError(f"{name} must be a number") from None
        return C.MomentQuery(kinds=tuple(k for k, v in self.mq_kinds.items() if v.get()),
                             player=self.mq_player.get().strip(), character=C.label_to_class(self.mq_char.get()),
                             min_kills=num(self.mq_min, int, "min kills"), window=num(self.mq_window, float, "window"),
                             pre=num(self.mq_pre, float, "pre"), post=num(self.mq_post, float, "post"),
                             announcements_anyone=self.mq_anyone.get(), all_players=self.mq_all.get())

    def search_moments(self):
        if self.searching:
            return None
        try:
            q = self.current_query()
        except C.GuiError as e:
            self.error(str(e)); return None
        if not q.kinds:
            self.error("Tick at least one kind of moment."); return None
        rs = self.selected_replays() if self.mq_scope.get() == "selected" else list(self.filtered)
        if not rs:
            self.error("No replays to search (filter or select replays in tab 1)."); return None
        self.searching = True
        cancel = threading.Event()
        self.search_cancel = cancel
        self.btn_search.config(state="disabled"); self.btn_search_cancel.config(state="normal")
        self.mq_progress.config(value=0, maximum=len(rs))
        append = self.mq_append.get()

        def work():
            try:
                clips = C.find_moments(rs, q, progress=lambda d, n: self.post(self._search_progress, d, n),
                                       cancel=cancel)
                self.post(self._searched, clips, append, None)
            except Exception as e:                          # noqa: BLE001
                self.post(self._searched, [], append, f"{type(e).__name__}: {e}")
        return self.bg(work, name="search")

    def _search_progress(self, done, total):
        self.mq_progress.config(value=done, maximum=max(total, 1))
        self.set_msg(f"searching {done}/{total} replays")

    def _searched(self, clips, append, err):
        self.searching = False
        self.btn_search.config(state="normal"); self.btn_search_cancel.config(state="disabled")
        self.set_msg("")
        if err:
            self.error(f"search failed: {err}"); return
        if not append:
            self.clips = {}
            self.mo_tree.set_rows([])
        else:
            clips = C.renumber(clips, self.clips.values())
        self._add_clips(clips, check=False)
        self.set_msg(f"found {len(clips)} moments")

    def cancel_search(self):
        if self.search_cancel:
            self.search_cancel.set()

    def _add_clips(self, clips, check=False):
        for c in clips:
            self.clips[c.id] = c
        self.mo_tree.add_rows([(c.id, C.moment_row(c)) for c in clips], check=check)

    def checked_clips(self) -> list[J.Clip]:
        return [self.clips[i] for i in self.mo_tree.order if i in self.mo_tree.checked]

    def remove_checked(self):
        ids = list(self.mo_tree.checked)
        for i in ids:
            self.clips.pop(i, None)
        self.mo_tree.remove(ids)

    def add_overview_checked(self):
        cs = self.checked_clips()
        if not cs:
            self.info("Check some moments first."); return
        self._add_clips(C.overview_for(cs, self.clips.values()), check=True)

    def add_matches_checked(self):
        cs = self.checked_clips()
        names = list(dict.fromkeys(c.replay for c in cs))
        rs = [self.by_name[n] for n in names if n in self.by_name]
        if not rs:
            self.info("Check some moments first."); return
        q = self.current_query()
        self._add_clips(C.matches_for(rs, q.player, q.character, self.clips.values()), check=True)

    def save_clip_list(self, path=None):
        cs = self.checked_clips()
        if not cs:
            self.info("Check the moments to save first."); return None
        path = path or self.ask_save(title="Save clip list", defaultextension=".json",
                                     filetypes=[("Clip list", "*.json")], initialfile="clips.json")
        if not path:
            return None
        C.save_clip_list(cs, Path(path))
        self.set_msg(f"saved {len(cs)} clips to {path}")
        return path

    def load_clip_list(self, path=None):
        path = path or self.ask_open(title="Load clip list", filetypes=[("Clip list", "*.json"), ("All", "*.*")])
        if not path:
            return None
        try:
            clips = C.load_clip_list(Path(path))
        except C.GuiError as e:
            self.error(str(e)); return None
        clips = C.renumber(clips, self.clips.values())
        self._add_clips(clips, check=True)
        self.set_msg(f"loaded {len(clips)} clips from {path}")
        return clips

    # ================================================================ tab 3: export
    def _build_export_tab(self):
        t = self.tab_export
        pw = ttk.PanedWindow(t, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=4, pady=4)
        left = ttk.Frame(pw, padding=4); right = ttk.Frame(pw, padding=4)
        pw.add(left, weight=0); pw.add(right, weight=1)

        d = C.GuiSettings()
        self.v = {
            "quality": tk.StringVar(value=d.quality), "cq": tk.IntVar(value=d.cq),
            "encoder_flags": tk.StringVar(value=d.encoder_flags), "fps": tk.IntVar(value=d.fps),
            "resolution": tk.StringVar(value=d.resolution), "camera": tk.StringVar(value=d.camera),
            "x": tk.StringVar(), "y": tk.StringVar(), "zoom": tk.StringVar(),
            "speed": tk.StringVar(value=f"{d.speed:g}"), "convert": tk.StringVar(value=d.convert),
            "crf": tk.IntVar(value=d.crf), "output": tk.StringVar(value=str(SA.default_output_dir())),
            "workers": tk.IntVar(value=d.workers), "server": tk.BooleanVar(value=d.server),
            "snapshot": tk.BooleanVar(value=d.snapshot), "snapshot_at": tk.StringVar(value=f"{d.snapshot_at:g}"),
            "window": tk.StringVar(value=d.window), "hidden": tk.BooleanVar(value=d.hidden),
            "mute": tk.BooleanVar(value=d.mute),
        }
        self.v_flags = {k: tk.BooleanVar(value=J.DEFAULT_FLAGS[k]) for k in J.CHECKBOXES}

        row = 0
        def lab(text, r, c=0):
            ttk.Label(left, text=text).grid(row=r, column=c, sticky="w", pady=2)

        lf = ttk.LabelFrame(left, text="Presets", padding=4)
        lf.grid(row=row, column=0, columnspan=4, sticky="ew", pady=(0, 6)); row += 1
        self.preset_var = tk.StringVar()
        self.cb_preset = ttk.Combobox(lf, textvariable=self.preset_var, width=20, values=C.list_presets(self.presets_dir))
        self.cb_preset.pack(side="left")
        ttk.Button(lf, text="Load", command=self.load_preset_ui).pack(side="left", padx=2)
        ttk.Button(lf, text="Save", command=self.save_preset_ui).pack(side="left", padx=2)
        ttk.Button(lf, text="Defaults", command=lambda: self.set_gui_settings(C.GuiSettings(output=self.v["output"].get()))).pack(side="left", padx=2)

        lab("Quality", row); ttk.Combobox(left, textvariable=self.v["quality"], values=list(J.QUALITY), state="readonly", width=14).grid(row=row, column=1, sticky="w")
        lab("  CQ (nvenc)", row, 2); ttk.Spinbox(left, from_=0, to=51, textvariable=self.v["cq"], width=5).grid(row=row, column=3, sticky="w"); row += 1
        lab("Encoder flags", row); ttk.Entry(left, textvariable=self.v["encoder_flags"], width=40).grid(row=row, column=1, columnspan=3, sticky="ew"); row += 1
        lab("FPS", row); ttk.Combobox(left, textvariable=self.v["fps"], values=list(C.FPS_CHOICES), state="readonly", width=6).grid(row=row, column=1, sticky="w")
        lab("  Resolution", row, 2); ttk.Combobox(left, textvariable=self.v["resolution"], values=list(C.RESOLUTIONS), state="readonly", width=11).grid(row=row, column=3, sticky="w"); row += 1
        lab("Camera", row)
        cam = ttk.Combobox(left, textvariable=self.v["camera"], values=[C.PER_CLIP, *J.CAMERAS], state="readonly", width=14)
        cam.grid(row=row, column=1, sticky="w")
        cam.bind("<<ComboboxSelected>>", lambda ev: self._camera_changed())
        lab("  Slow motion / speed", row, 2); ttk.Combobox(left, textvariable=self.v["speed"], values=[f"{s:g}" for s in J.SPEEDS], state="readonly", width=6).grid(row=row, column=3, sticky="w"); row += 1
        pf = ttk.Frame(left); pf.grid(row=row, column=0, columnspan=4, sticky="w"); row += 1
        self.pos_entries = []
        for k in ("x", "y", "zoom"):
            ttk.Label(pf, text=f"{k}").pack(side="left", padx=(0, 2))
            e = ttk.Entry(pf, textvariable=self.v[k], width=7); e.pack(side="left", padx=(0, 8))
            self.pos_entries.append(e)
        ttk.Label(pf, text="(position: centre + visible width; frame: zoom = fixed width, empty = fit)").pack(side="left")

        cf = ttk.LabelFrame(left, text="In-game checkboxes", padding=4)
        cf.grid(row=row, column=0, columnspan=4, sticky="ew", pady=4); row += 1
        for i, k in enumerate(J.CHECKBOXES):
            ttk.Checkbutton(cf, text=k.replace("_", " "), variable=self.v_flags[k]).grid(row=i // 4, column=i % 4, sticky="w", padx=4)

        lab("Convert", row); ttk.Combobox(left, textvariable=self.v["convert"], values=list(C.CONVERT_MODES), state="readonly", width=8).grid(row=row, column=1, sticky="w")
        lab("  CRF", row, 2); ttk.Spinbox(left, from_=0, to=51, textvariable=self.v["crf"], width=5).grid(row=row, column=3, sticky="w"); row += 1
        sf = ttk.Frame(left); sf.grid(row=row, column=0, columnspan=4, sticky="w"); row += 1
        ttk.Checkbutton(sf, text="Snapshot PNG at", variable=self.v["snapshot"]).pack(side="left")
        ttk.Entry(sf, textvariable=self.v["snapshot_at"], width=5).pack(side="left", padx=2)
        ttk.Label(sf, text="s into each clip (stills always get one)").pack(side="left")
        lab("Output folder", row)
        of = ttk.Frame(left); of.grid(row=row, column=1, columnspan=3, sticky="ew"); row += 1
        ttk.Entry(of, textvariable=self.v["output"], width=34).pack(side="left", fill="x", expand=True)
        ttk.Button(of, text="...", width=3, command=self.browse_output).pack(side="left")
        lab("Workers", row); ttk.Spinbox(left, from_=1, to=3, textvariable=self.v["workers"], width=4).grid(row=row, column=1, sticky="w"); row += 1
        lab("Game window", row)
        ttk.Combobox(left, textvariable=self.v["window"], values=list(C.WINDOW_SIZES), width=11).grid(row=row, column=1, sticky="w")
        hm = ttk.Frame(left); hm.grid(row=row, column=2, columnspan=2, sticky="w"); row += 1
        ttk.Checkbutton(hm, text="hidden", variable=self.v["hidden"]).pack(side="left")
        ttk.Checkbutton(hm, text="mute game sound", variable=self.v["mute"]).pack(side="left", padx=(8, 0))
        ttk.Label(left, text="  (window size empty = the game's Config.txt mode; muting keeps the videos' sound)").grid(row=row, column=0, columnspan=4, sticky="w"); row += 1
        lab("Extra job lines", row)
        self.extra_text = tk.Text(left, height=3, width=34, font=("Consolas", 9))
        self.extra_text.grid(row=row, column=1, columnspan=3, sticky="ew", pady=2); row += 1
        ttk.Label(left, text="  (advanced: one directive per line, e.g. probe 1)").grid(row=row, column=0, columnspan=4, sticky="w"); row += 1

        sv = ttk.LabelFrame(left, text="Export server", padding=4)
        sv.grid(row=row, column=0, columnspan=4, sticky="ew", pady=4); row += 1
        ttk.Checkbutton(sv, text="use running export server(s)", variable=self.v["server"]).grid(row=0, column=0, columnspan=3, sticky="w")
        self.btn_srv_start = ttk.Button(sv, text="Start server", command=self.server_start)
        self.btn_srv_start.grid(row=1, column=0, sticky="w")
        self.btn_srv_stop = ttk.Button(sv, text="Stop servers", command=self.server_stop)
        self.btn_srv_stop.grid(row=1, column=1, sticky="w", padx=4)
        self.srv_label = ttk.Label(sv, text="servers: ?")
        self.srv_label.grid(row=2, column=0, columnspan=3, sticky="w")
        ttk.Label(sv, text="(Start uses the 'Workers' count; ~1.8 GB RAM per instance)").grid(row=3, column=0, columnspan=3, sticky="w")

        # right side: run + log + results
        rf = ttk.Frame(right); rf.pack(fill="x")
        self.btn_export = ttk.Button(rf, text="Export checked clips", command=self.start_export)
        self.btn_export.pack(side="left")
        self.btn_cancel = ttk.Button(rf, text="Cancel", command=self.cancel_export, state="disabled")
        self.btn_cancel.pack(side="left", padx=4)
        ttk.Button(rf, text="Open output folder", command=self.open_output).pack(side="left", padx=4)
        self.btn_redo = ttk.Button(rf, text="Re-export failed/dialog clips", command=self.reexport_failed, state="disabled")
        self.btn_redo.pack(side="left", padx=4)
        self.ex_count = ttk.Label(rf, text="0 checked clips will be exported")
        self.ex_count.pack(side="left", padx=10)
        pr = ttk.Frame(right); pr.pack(fill="x", pady=4)
        self.ex_progress = ttk.Progressbar(pr, mode="determinate")
        self.ex_progress.pack(side="left", fill="x", expand=True)
        self.ex_label = ttk.Label(pr, text="idle", width=36)
        self.ex_label.pack(side="left", padx=6)
        lp = ttk.PanedWindow(right, orient="vertical"); lp.pack(fill="both", expand=True)
        lf2 = ttk.LabelFrame(lp, text="Log", padding=2)
        self.log_text = tk.Text(lf2, height=16, wrap="none", state="disabled", font=("Consolas", 9))
        ls = ttk.Scrollbar(lf2, command=self.log_text.yview); self.log_text.configure(yscrollcommand=ls.set)
        self.log_text.pack(side="left", fill="both", expand=True); ls.pack(side="right", fill="y")
        rs = ttk.LabelFrame(lp, text="Results", padding=2)
        self.results_list = tk.Listbox(rs, height=8, font=("Consolas", 9))
        rss = ttk.Scrollbar(rs, command=self.results_list.yview); self.results_list.configure(yscrollcommand=rss.set)
        self.results_list.pack(side="left", fill="both", expand=True); rss.pack(side="right", fill="y")
        self.results_list.bind("<Double-Button-1>", lambda ev: self.open_result())
        lp.add(lf2, weight=3); lp.add(rs, weight=1)
        self.result_files: list[str] = []
        self._camera_changed()

    def _camera_changed(self):
        cam = self.v["camera"].get()
        for k, e in zip(("x", "y", "zoom"), self.pos_entries):    # frame: zoom = optional fixed frame size
            e.config(state="normal" if cam == "position" or (cam == "frame" and k == "zoom") else "disabled")

    def browse_output(self):
        d = self.ask_dir(title="Output folder", initialdir=self.v["output"].get() or None)
        if d:
            self.v["output"].set(d)

    def get_gui_settings(self) -> C.GuiSettings:
        def opt_float(k):
            s = self.v[k].get().strip()
            if not s:
                return None
            try:
                return float(s)
            except ValueError:
                raise C.GuiError(f"{k} must be a number") from None
        try:
            ints = {k: int(self.v[k].get()) for k in ("cq", "fps", "crf", "workers")}
        except (tk.TclError, ValueError):
            raise C.GuiError("cq, fps, crf and workers must be whole numbers") from None
        try:
            speed = float(self.v["speed"].get()); snap_at = float(self.v["snapshot_at"].get() or 0)
        except ValueError:
            raise C.GuiError("speed and snapshot time must be numbers") from None
        return C.GuiSettings(quality=self.v["quality"].get(), encoder_flags=self.v["encoder_flags"].get(),
                             resolution=self.v["resolution"].get(), camera=self.v["camera"].get(),
                             x=opt_float("x"), y=opt_float("y"), zoom=opt_float("zoom"), speed=speed,
                             flags={k: bool(v.get()) for k, v in self.v_flags.items()},
                             convert=self.v["convert"].get(), output=self.v["output"].get().strip(),
                             server=bool(self.v["server"].get()), snapshot=bool(self.v["snapshot"].get()),
                             snapshot_at=snap_at, window=self.v["window"].get().strip(),
                             hidden=bool(self.v["hidden"].get()), mute=bool(self.v["mute"].get()),
                             extra=[ln for ln in self.extra_text.get("1.0", "end").splitlines() if ln.strip()], **ints)

    def set_gui_settings(self, s: C.GuiSettings):
        for k in ("quality", "encoder_flags", "resolution", "camera", "convert", "output"):
            self.v[k].set(getattr(s, k))
        for k in ("cq", "fps", "crf", "workers"):
            self.v[k].set(int(getattr(s, k)))
        for k in ("x", "y", "zoom"):
            val = getattr(s, k)
            self.v[k].set("" if val is None else f"{val:g}")
        self.v["speed"].set(f"{float(s.speed):g}"); self.v["snapshot_at"].set(f"{float(s.snapshot_at):g}")
        self.v["server"].set(bool(s.server)); self.v["snapshot"].set(bool(s.snapshot))
        for k, var in self.v_flags.items():
            var.set(bool(s.flags.get(k, J.DEFAULT_FLAGS[k])))
        self.v["window"].set(s.window or ""); self.v["hidden"].set(bool(s.hidden))
        self.v["mute"].set(bool(getattr(s, "mute", True)))
        self.extra_text.delete("1.0", "end")
        if s.extra:
            self.extra_text.insert("1.0", "\n".join(s.extra))
        self._camera_changed()

    def save_preset_ui(self, name=None):
        name = name or self.preset_var.get().strip() or self.ask_string("Preset name:")
        if not name:
            return None
        try:
            p = C.save_preset(name, self.get_gui_settings(), self.presets_dir)
        except C.GuiError as e:
            self.error(str(e)); return None
        self.cb_preset.config(values=C.list_presets(self.presets_dir))
        self.preset_var.set(p.stem)
        self.set_msg(f"preset saved: {p}")
        return p

    def load_preset_ui(self, name=None):
        name = name or self.preset_var.get().strip()
        if not name:
            self.info("Choose a preset."); return None
        try:
            s = C.load_preset(name, self.presets_dir)
        except C.GuiError as e:
            self.error(str(e)); return None
        self.set_gui_settings(s)
        self.set_msg(f"preset loaded: {name}")
        return s

    # -- export server
    def _server_tick(self):
        try:
            if not self.server_busy:
                sts = S.status()
                alive = [s for s in sts if s["alive"]]
                txt = (f"servers: {len(alive)} running" + (f" (pids {', '.join(str(s['pid']) for s in alive)})" if alive else "")
                       + (f", {sum(s['pending_jobs'] for s in alive)} jobs pending" if alive else ""))
                self.srv_label.config(text=txt)
        except Exception as e:                              # noqa: BLE001
            self.srv_label.config(text=f"servers: status error {e}")
        self.root.after(5000, self._server_tick)

    def _server_action(self, label, fn):
        if self.server_busy:
            return None
        self.server_busy = True
        self.btn_srv_start.config(state="disabled"); self.btn_srv_stop.config(state="disabled")
        self.srv_label.config(text=label)

        def work():
            err = None
            try:
                fn()
            except SystemExit as e:
                err = str(e.code)
            except Exception as e:                          # noqa: BLE001
                err = f"{type(e).__name__}: {e}"
            self.post(self._server_done, err)
        return self.bg(work, name="server")

    def _server_done(self, err):
        self.server_busy = False
        self.btn_srv_start.config(state="normal"); self.btn_srv_stop.config(state="normal")
        if err:
            self.log(f"server: {err}")
            self.error(err)
        self.srv_label.config(text="servers: ...")
        self.root.after(10, self._server_tick_once)

    def _server_tick_once(self):
        sts = [s for s in S.status() if s["alive"]]
        self.srv_label.config(text=f"servers: {len(sts)} running")

    def server_start(self):
        if not self.game:
            self.error("Game folder not found."); return None
        try:
            n = int(self.v["workers"].get())
        except (tk.TclError, ValueError):
            n = 1
        n = max(1, min(3, n))
        game = self.game
        kw = self._server_window_kwargs()                   # read the tk variables here, not in the thread
        return self._server_action(f"starting {n} server(s), this takes ~1 min ...",
                                   lambda: S.start(n, game, wait=True, log=lambda m: self.post(self.log, f"server: {m}"),
                                                   **kw))

    def _server_window_kwargs(self) -> dict:
        """window/hidden for server.start, if this version of the package supports them."""
        import inspect
        params = inspect.signature(S.start).parameters
        kw = {"window": self.v["window"].get().strip(), "hidden": bool(self.v["hidden"].get())}
        return {k: v for k, v in kw.items() if k in params}

    def server_stop(self):
        if not self.confirm("Stop all export servers (game instances started with 'server start')?"):
            return None
        return self._server_action("stopping servers ...", lambda: S.stop(log=lambda m: self.post(self.log, f"server: {m}")))

    # -- export
    def log(self, line):
        self.log_text.config(state="normal")
        self.log_text.insert("end", time.strftime("%H:%M:%S ") + str(line) + "\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def start_export(self, clips=None, ask=True):
        """Export the checked clips (or `clips`). Returns the ExportRunner (tests wait on runner.thread)."""
        if self.runner and self.runner.running():
            self.error("An export is already running."); return None
        clips = list(clips) if clips is not None else self.checked_clips()
        if not clips:
            self.error("Nothing to export: check some moments in tab 2."); return None
        if not self.game:
            self.error("Game folder not found."); return None
        self.refresh_status()
        if C.steam_running() is False:
            self.log("Steam is not running - exporting in offline mode (the 'Connecting to Steam' popup is closed)")
        try:
            gs = self.get_gui_settings()
            settings = gs.to_settings(self.game)
        except C.GuiError as e:
            self.error(str(e)); return None
        bad = [c for c in clips if c.version is not None and c.version not in G.PLAYABLE_VERSIONS]
        if bad:
            if ask and not self.confirm(f"{len(bad)} clips are from replay versions build 423 can't play. Skip them?"):
                return None
            clips = [c for c in clips if c not in bad]
            if not clips:
                return None
        if len({c.id for c in clips}) < len(clips):          # ids must be unique for export()
            clips = C.renumber(copy.deepcopy(clips))
        clips = gs.apply_to_clips(clips)
        if settings.server and not S.running_queues():
            self.error("No export server is running - start one or untick 'use running export server'."); return None
        self.results_list.delete(0, "end"); self.result_files = []
        self.ex_progress.config(value=0, maximum=len(clips))
        self.ex_label.config(text=f"0/{len(clips)} done")
        self.log(f"export {len(clips)} clips -> {settings.output} (quality {settings.quality}, {settings.resolution}, "
                 f"{settings.fps} fps, workers {settings.workers}{', server' if settings.server else ''})")
        self.runner = C.ExportRunner(
            clips, settings,
            on_log=lambda line: self.post(self.log, line),
            on_progress=lambda d, f, n: self.post(self._export_progress, d, f, n),
            on_finished=lambda res, err: self.post(self._export_finished, res, err))
        self.btn_export.config(state="disabled"); self.btn_cancel.config(state="normal")
        self.btn_redo.config(state="disabled")
        self.runner.start()
        self.nb.select(self.tab_export)
        return self.runner

    def _export_progress(self, done, failed, total):
        self.ex_progress.config(value=done + failed, maximum=max(total, 1))
        self.ex_label.config(text=f"{done}/{total} done" + (f", {failed} failed" if failed else ""))

    def _export_finished(self, results, err):
        self.btn_export.config(state="normal"); self.btn_cancel.config(state="disabled")
        self.refresh_status()
        r = self.runner
        sm = r.summary() if r else {"ok": {}, "bad": {}, "error": err, "cancelled": False}
        self.results_list.delete(0, "end"); self.result_files = []
        for cid, v in sm["ok"].items():
            self.results_list.insert("end", f"OK      {cid}: {Path(v['file']).name}" + ("  + png" if v.get("snapshot") else ""))
            self.result_files.append(v["file"])
        for cid, v in sm["bad"].items():
            st = v.get("status", "?")
            self.results_list.insert("end", f"{st.upper():8}{cid}: " + (Path(v["file"]).name + " - " if v.get("file") else "")
                                     + v.get("error", ""))
            if st == "dialog":
                self.results_list.itemconfig("end", foreground="#b36b00")
            elif st != "ok":
                self.results_list.itemconfig("end", foreground="#b00020")
            self.result_files.append(v.get("file", ""))
        self.btn_redo.config(state="normal" if sm["bad"] and r and r.redo_clips() else "disabled")
        total = len(r.clips) if r else 0
        state = "cancelled" if sm["cancelled"] else ("error" if err else "finished")
        self.ex_label.config(text=f"{state}: {len(sm['ok'])}/{total} ok")
        if err:
            self.log(f"export error: {err}")
            self.error(f"Export failed: {err}")
        else:
            self.log(f"export {state}: {len(sm['ok'])} ok, {len(sm['bad'])} not exported"
                     + (f" ({len(sm.get('dialog', {}))} with the connection dialog recorded - re-export them)"
                        if sm.get("dialog") else ""))

    def reexport_failed(self):
        """Export the clips of the last run that failed, went missing or recorded the connection dialog."""
        if not self.runner:
            return None
        clips = self.runner.redo_clips()
        if not clips:
            self.info("Nothing to re-export."); return None
        return self.start_export(clips=clips)

    def cancel_export(self):
        if self.runner and self.runner.running():
            self.runner.cancel()
            self.ex_label.config(text="cancelling ...")

    def open_output(self):
        out = Path(self.v["output"].get())
        if out.exists():
            os.startfile(str(out))                          # noqa: S606 - Windows "open folder"
        else:
            self.info(f"{out} does not exist yet.")

    def open_result(self):
        sel = self.results_list.curselection()
        if sel and sel[0] < len(self.result_files) and self.result_files[sel[0]]:
            os.startfile(self.result_files[sel[0]])         # noqa: S606

    # ================================================================ shutdown
    def close(self):
        if self.runner and self.runner.running():
            if not self.confirm("An export is running. Cancel it and quit?"):
                return
            self.runner.cancel()
        if self.cc_runner and self.cc_runner.running():
            if not self.confirm("A close-call job is running. Stop it and quit?"):
                return
            self.cc_runner.stop()
        try:
            C.save_preset("_last", self.get_gui_settings(), self.presets_dir)
        except Exception:                                   # noqa: BLE001
            pass
        self.root.destroy()


# ================================================================ self test / main
def wait_until(app: App, cond, timeout=120.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.root.update()
        app.pump()
        if cond():
            return True
        time.sleep(0.02)
    return False


def write_sample_moments(replays, path: Path, n: int = 6) -> Path:
    """A moments.json in closecall.py's format built from real kills (for tests without the analysis data)."""
    import json
    from nautsexport import events as E
    out = []
    for r in reversed(replays):
        if r.version not in G.PLAYABLE_VERSIONS or not r.local_player:
            continue
        for k in E.kills_by(r, r.local_player.name)[:2]:
            i = len(out)
            out.append({"replay": r.name, "replay_id": r.replay_id, "victim": k.victim, "victim_class": "Spy",
                        "chat_time": k.time, "time": k.time + 0.42, "final_hit_damage": 70,
                        "victim_hp_before": 60 if i % 3 else 200, "victim_maxhp": 1400,
                        "overkill": 10 if i % 3 else -130, "player_hp": 200, "player_maxhp": 1400,
                        "ability": "attack", "kinds": ["single", "just_enough"] if i % 3 else ["single"]})
        if len(out) >= n:
            break
    if not out:
        raise RuntimeError("no playable replay with kills found")
    if out[0].get("overkill", 0) < -10:
        out[0]["hp_estimate_unreliable"] = True
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return path


def selftest(game_dir=None) -> int:
    import tempfile
    root = tk.Tk()
    tmp = Path(tempfile.mkdtemp(prefix="nautsgui_"))
    app = App(root, game_dir, presets_dir=tmp / "presets")
    app.info = app.error = lambda msg: print("dialog:", msg)
    app.confirm = lambda msg: True
    ok = True
    try:
        assert wait_until(app, lambda: not app.loading and app.replays), "replays did not load"
        print(f"loaded {len(app.replays)} replays, {len(app.filtered)} after default filter")
        app.rep_tree.sort_by("length", rev=True)
        app.f_version.set("423"); app.apply_filter()
        print(f"version 423: {len(app.filtered)}")
        app.mq_kinds["kills"].set(True)
        t = app.search_moments()
        assert t is not None, "search did not start"
        assert wait_until(app, lambda: not app.searching, 300), "search did not finish"
        app.mo_tree.flush()
        print(f"moments: {len(app.clips)}; {app.mo_count.cget('text')}")
        app.mo_tree.set_checked(app.mo_tree.order[:3])
        app.add_overview_checked()
        print(f"after stills: {app.mo_count.cget('text')}")
        # close calls: a small moments.json in the closecall.py format, from real kill-feed kills
        mpath = write_sample_moments(app.replays, tmp / "moments.json")
        for k, var in app.cc_kinds.items():
            var.set(k in ("single", "just_enough"))
        cc = app.load_closecalls(str(mpath))
        assert cc, "no close calls loaded"
        assert all(C.kind_label(c) == "close call" and c.version and c.player for c in cc), "close-call clips incomplete"
        print(f"close calls: {len(cc)} loaded; e.g. {app.mo_tree.rows[cc[0].id]['details']}")
        app.v["window"].set("960x540"); app.v["hidden"].set(True)
        app.extra_text.insert("1.0", "probe 1")
        st = app.get_gui_settings().to_settings(app.game)
        assert (getattr(st, "window", "960x540"), getattr(st, "hidden", True), getattr(st, "extra", ["probe 1"])) ==             ("960x540", True, ["probe 1"]), "window/hidden/extra not passed to Settings"
        app.save_preset_ui("selftest")
        assert app.load_preset_ui("selftest") is not None
        assert wait_until(app, lambda: bool(app.status), 60), "status probe did not finish"
        print("status:", app.st_game.cget("text"), "|", app.st_dll.cget("text"), "|", app.st_ffmpeg.cget("text"),
              "|", app.st_replays.cget("text"))
    except AssertionError as e:
        print("SELFTEST FAILED:", e); ok = False
    if app.callback_errors:
        print(f"SELFTEST FAILED: {len(app.callback_errors)} callback errors"); ok = False
    root.destroy()
    print("selftest", "ok" if ok else "FAILED")
    return 0 if ok else 1


def _attach_stdout():
    """The packaged app has no console: write to the pipe/handles the parent process gave us, if any."""
    if sys.stdout is not None:
        return
    import ctypes
    import msvcrt
    for n, attr in ((-11, "stdout"), (-12, "stderr")):
        h = ctypes.windll.kernel32.GetStdHandle(n)
        if h and h != -1:
            try:
                setattr(sys, attr, open(msvcrt.open_osfhandle(h, 0), "w", buffering=1, encoding="utf-8",
                                        errors="replace"))
            except OSError:
                pass


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--closecall"]:              # packaged app: run the close-call script (see core)
        _attach_stdout()
        sys.path.insert(0, str(C.CLOSECALL_SCRIPT.parent))
        import closecall                                     # noqa: E402
        closecall.main(argv[1:])
        return
    if argv[:1] == ["--cli"]:                     # packaged app: the command-line tool (python -m nautsexport ...)
        _attach_stdout()
        from nautsexport.cli import main as cli_main
        cli_main(argv[1:])
        return
    if argv[:1] == ["--uninstall"]:               # Windows "Installed apps" > Uninstall
        root = tk.Tk(); root.withdraw()
        if messagebox.askyesno(SA.APP_NAME, f"Uninstall {SA.APP_NAME}?\n\nThis removes the app, its shortcuts and "
                                            "the exporter from the game (the game itself stays as it is)."):
            try:
                SA.uninstall_app()
                messagebox.showinfo(SA.APP_NAME, f"{SA.APP_NAME} was removed.")
            except Exception as e:                           # noqa: BLE001
                messagebox.showerror(SA.APP_NAME, f"Uninstalling failed:\n{e}")
        root.destroy()
        return
    ap = argparse.ArgumentParser(description="Awesomenauts replay exporter GUI")
    ap.add_argument("--game-dir")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--autoclose", type=float)
    a = ap.parse_args(argv)
    if a.selftest:
        sys.exit(selftest(a.game_dir))
    try:                                          # own taskbar button/icon instead of python.exe's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NautsReplayExporter.GUI")
    except Exception:                                       # noqa: BLE001
        pass
    root = tk.Tk()
    if SA.frozen() and not SA.running_installed():
        root.withdraw()
        if SA.welcome_install(root, __version__):
            root.destroy(); return
        root.deiconify()
    app = App(root, a.game_dir)
    last = app.presets_dir / "_last.json"
    if last.exists():
        try:
            app.set_gui_settings(C.load_preset(last))
        except C.GuiError:
            pass
    root.protocol("WM_DELETE_WINDOW", app.close)
    if a.autoclose:
        root.after(int(a.autoclose * 1000), root.destroy)
    root.mainloop()


if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()
    main()
