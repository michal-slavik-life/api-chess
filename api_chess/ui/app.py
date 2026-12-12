# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Main application window for API Chess.

Layout (single window, 1200x820 initial, resizable):
  LEFT   - analog chess clocks (top), game record table (bottom)
  CENTER - 2D chessboard (white at bottom, rank 8 at top)
  RIGHT  - WHITE section (endpoint URL, model, optional API key),
           BLACK section (same), Start/Pause/Stop/Export buttons

All LLM calls run in a background worker thread; UI updates are delivered
through a queue polled with root.after, so the UI never freezes.
"""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk
from typing import Dict, Optional

from api_chess import __contact__, __license__, __version__
from api_chess import client as api_client
from api_chess import config as config_mod
from api_chess.chess_engine import Board
from api_chess.clock import ChessClock
from api_chess.export import format_game_text
from api_chess.game import Engine, Runner
from api_chess.ui.board import BoardView
from api_chess.ui.clocks import ClockPanel
from api_chess.ui.record import RecordView

POLL_MS = 100  # UI poll interval for worker events


class ChessApp:
    """Builds and controls the single main window."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("API Chess")
        root.geometry("1200x820")
        root.minsize(900, 650)  # sane minimum; freely resizable larger

        self.cfg: Dict = config_mod.load()
        self.runner: Optional[Runner] = None
        self.worker: Optional[threading.Thread] = None
        self.events: "queue.Queue[dict]" = queue.Queue()
        self.last_result: Optional[str] = None
        self.last_reason: str = ""

        self._build_menu()
        self._build_layout()
        self._poll_events()

    # ------------------------------------------------------------------ UI
    # Menu structure kept as data so it can be verified without poking at
    # Tk internals (some Tk builds reject entrycget on menu items).
    MENU_STRUCTURE = {
        "File": ["Save game as text file\u2026", "Save settings\u2026", "Quit"],
        "Help": ["About"],
    }

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)
        commands = {
            "Save game as text file\u2026": self.save_game_text,
            "Save settings\u2026": self.save_settings,
            "Quit": self.root.destroy,
            "About": self.show_about,
        }
        for top_label, items in self.MENU_STRUCTURE.items():
            submenu = tk.Menu(menubar, tearoff=0)
            for item in items:
                if item == "Quit":
                    submenu.add_separator()
                submenu.add_command(label=item, command=commands[item])
            menubar.add_cascade(label=top_label, menu=submenu)
        self.root.config(menu=menubar)
        self.menubar = menubar

    def _side_fields(self, parent, title: str, side: str) -> Dict[str, tk.Entry]:
        """One side block: title, endpoint URL, model, optional API key."""
        frame = ttk.LabelFrame(parent, text=title, padding=6)
        frame.pack(fill="x", padx=8, pady=6)
        fields: Dict[str, tk.Entry] = {}
        for key, label, show in (
            ("url", "API endpoint URL", None),
            ("model", "Model", None),
            ("api_key", "API key (optional)", "\u2022"),
        ):
            ttk.Label(frame, text=label).pack(anchor="w")
            entry = ttk.Entry(frame, show=show or "")
            entry.pack(fill="x", pady=(0, 4))
            fields[key] = entry
        return fields

    def _build_layout(self) -> None:
        main = ttk.Frame(self.root, padding=4)
        main.pack(fill="both", expand=True)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)

        # LEFT: clocks on top, game record below.
        left = ttk.Frame(main, width=280)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 4))
        left.grid_propagate(False)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)

        minutes = self.cfg.get("time_minutes", 10)
        self.clock_panel = ClockPanel(left, minutes * 60)
        self.clock_panel.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        record_frame = ttk.LabelFrame(left, text="Game record (SAN)",
                                      padding=4)
        record_frame.grid(row=1, column=0, sticky="nsew")
        record_frame.rowconfigure(0, weight=1)
        record_frame.columnconfigure(0, weight=1)
        self.record_view = RecordView(record_frame)
        self.record_view.grid(row=0, column=0, sticky="nsew")

        # CENTER: board.
        self.board_view = BoardView(main)
        self.board_view.grid(row=0, column=1, sticky="nsew")
        self.board_view.set_position(Board())

        # RIGHT: white/black configuration and buttons.
        right = ttk.Frame(main, width=320)
        right.grid(row=0, column=2, sticky="ns", padx=(4, 0))
        right.grid_propagate(False)
        self.white_fields = self._side_fields(right, "WHITE pieces", "w")
        self.black_fields = self._side_fields(right, "BLACK pieces", "b")

        buttons = ttk.Frame(right)
        buttons.pack(side="bottom", fill="x", pady=8, padx=8)
        for column, (text, command) in enumerate((
            ("Start", self.start_game),
            ("Pause", self.toggle_pause),
            ("Stop", self.stop_game),
            ("Export", self.save_game_text),
        )):
            ttk.Button(buttons, text=text, command=command)\
                .grid(row=0, column=column, sticky="ew", padx=2)
            buttons.columnconfigure(column, weight=1)

        # Load saved configuration into the fields.
        for side, fields in (("white", self.white_fields),
                             ("black", self.black_fields)):
            for key in ("url", "model", "api_key"):
                fields[key].insert(0, self.cfg[side][key])

        # Status bar.
        self.status = ttk.Label(self.root, text="Ready. Configure both sides, "
                                                "then press Start.",
                                anchor="w", padding=(8, 3),
                                relief="sunken")
        self.status.pack(fill="x", side="bottom")

    # ------------------------------------------------------------- actions
    def _collect_side(self, fields: Dict[str, tk.Entry]) -> Dict[str, str]:
        return {key: fields[key].get().strip()
                for key in ("url", "model", "api_key")}

    def start_game(self) -> None:
        """Start a NEW game from the standard initial position.

        Documented semantics: Start always begins a fresh game; an
        unfinished previous game is not resumed.
        """
        if self.worker is not None and self.worker.is_alive():
            messagebox.showinfo("API Chess",
                                "A game is already running. Stop it first.")
            return
        white = self._collect_side(self.white_fields)
        black = self._collect_side(self.black_fields)
        for name, side in (("White", white), ("Black", black)):
            if not side["url"] or not side["model"]:
                messagebox.showerror(
                    "API Chess",
                    "%s needs both an API endpoint URL and a model." % name)
                return

        # Persist endpoint/model/key changes back into the in-memory config.
        self.cfg["white"], self.cfg["black"] = white, black

        board = Board()
        clock = ChessClock(self.cfg["time_minutes"] * 60,
                           self.cfg["time_increment"])
        engine = Engine(client=self._make_client(white, black),
                        retry_limit=self.cfg["retry_limit"])
        self.runner = Runner(board, clock, engine, notify=self.events.put)
        self.worker = threading.Thread(target=self.runner.run, daemon=True,
                                       name="api-chess-worker")
        self.record_view.clear()
        self.board_view.set_position(board)
        self.last_result = None
        self.last_reason = ""
        self.clock_panel.set_base_seconds(self.cfg["time_minutes"] * 60)
        self.worker.start()
        self._set_status("Game started: %d min + %d s per side. White to move."
                         % (self.cfg["time_minutes"], self.cfg["time_increment"]))

    def _make_client(self, white: Dict[str, str],
                     black: Dict[str, str]):
        """Build the per-side LLM call used by the engine."""
        def call(side: str, messages):
            cfg = white if side == "w" else black
            return api_client.call_chat_completion(
                cfg["url"], cfg["model"], messages, api_key=cfg["api_key"])
        return call

    def toggle_pause(self) -> None:
        # Only pause a game that is actually running; pausing a finished,
        # stopped or not-yet-started game would show a misleading "Paused"
        # status while a later Start runs the clock anyway.
        if self.runner is None or self.worker is None \
                or not self.worker.is_alive() \
                or self.runner.stop_event.is_set():
            return
        if self.runner.pause_event.is_set():
            self.runner.set_pause(False)
            self._set_status("Resumed.")
        else:
            self.runner.set_pause(True)
            self._set_status("Paused - clocks frozen.")

    def stop_game(self) -> None:
        """End the game immediately; no resume afterwards."""
        if self.runner is not None:
            self.runner.request_stop()
            # Freeze the dials right away: the worker may still be inside a
            # long retry loop (network down), and the clock must not keep
            # counting on a game that is being stopped.
            self.runner.clock.pause()
            self._set_status("Stopped.")

    # -------------------------------------------------------------- export
    def _export_text(self) -> str:
        runner = self.runner
        records = runner.records if runner else []
        return format_game_text(
            records,
            time_control="%d min + %d s per side"
                         % (self.cfg["time_minutes"], self.cfg["time_increment"]),
            white_endpoint=self.white_fields["url"].get().strip(),
            white_model=self.white_fields["model"].get().strip(),
            black_endpoint=self.black_fields["url"].get().strip(),
            black_model=self.black_fields["model"].get().strip(),
            result=self.last_result,
            result_reason=self.last_reason,
        )

    def save_game_text(self) -> None:
        default_name = "api-chess-%s.txt" % datetime.now().strftime("%Y%m%d-%H%M")
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Save game as text file",
            defaultextension=".txt", initialfile=default_name,
            filetypes=[("Text file", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self._export_text())
        except OSError as exc:
            messagebox.showerror("API Chess", "Could not save file:\n%s" % exc)
            return
        self._set_status("Game saved to %s" % path)

    def save_settings(self) -> None:
        default_path = config_mod.config_path()
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Save settings",
            defaultextension=".json", initialfile="config.json",
            initialdir=str(default_path.parent),
            filetypes=[("JSON config", "*.json"), ("All files", "*.*")])
        if not path:
            return
        cfg = dict(self.cfg)
        cfg["white"] = self._collect_side(self.white_fields)
        cfg["black"] = self._collect_side(self.black_fields)
        try:
            config_mod.save(cfg, path=path)
        except OSError as exc:
            messagebox.showerror("API Chess", "Could not save settings:\n%s" % exc)
            return
        self._set_status("Settings saved to %s" % path)

    def show_about(self) -> None:
        messagebox.showinfo(
            "About API Chess",
            "API Chess\nVersion %s\nLicense: %s\nContact: %s"
            % (__version__, __license__, __contact__))

    # ------------------------------------------------------- worker events
    def _poll_events(self) -> None:
        """Drain worker events; scheduled with root.after (UI never blocks)."""
        try:
            while True:
                event = self.events.get_nowait()
                self._handle_event(event)
        except queue.Empty:
            pass
        # Keep clock dials live between move events.
        if self.runner is not None:
            self.clock_panel.update_clocks(
                self.runner.clock.display_remaining(),
                self.runner.clock.side_to_move,
                self.runner.clock.running and not self.runner.pause_event.is_set())
        self.root.after(POLL_MS, self._poll_events)

    def _handle_event(self, event: dict) -> None:
        kind = event.get("type")
        stamp = datetime.now().strftime("%H:%M:%S")
        if kind == "move":
            rec = event["record"]
            sys.stderr.write("[app %s] move %s%d %s (%s tok)\n"
                             % (stamp, rec.side, rec.number, rec.san, rec.tokens))
            sys.stderr.flush()
            self.record_view.add_record(event["record"])
            self.board_view.set_position(Board(fen=event["fen"]))
        elif kind == "finished":
            self.last_result = event.get("result")
            self.last_reason = event.get("reason", "")
            sys.stderr.write("[app %s] FINISHED result=%r reason=%r\n"
                             % (stamp, self.last_result, self.last_reason))
            sys.stderr.flush()
            text = "Game finished."
            if self.last_result:
                text += " Result: %s" % self.last_result
            if self.last_reason:
                text += " (%s)" % self.last_reason
            self._set_status(text)
        elif kind == "stopped":
            sys.stderr.write("[app %s] STOPPED\n" % stamp)
            sys.stderr.flush()
            self._set_status("Stopped. Game ended without a result.")

    def _set_status(self, text: str) -> None:
        self.status.config(text=text)