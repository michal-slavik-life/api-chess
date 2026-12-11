# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""GUI smoke test: build the window, verify widgets, destroy it.

Skipped automatically when no display is available (run under xvfb-run
on headless Linux to execute it).
"""

import os
import sys

import pytest

tk = pytest.importorskip("tkinter")

from api_chess.ui.app import ChessApp  # noqa: E402


def _display_available() -> bool:
    if sys.platform.startswith("linux"):
        return bool(os.environ.get("DISPLAY"))
    return True  # Windows/macOS always have a display session


pytestmark = pytest.mark.skipif(
    not _display_available(),
    reason="no display available (run under xvfb-run to test the GUI)")


def test_app_builds_and_has_required_widgets(monkeypatch, tmp_path):
    # Deterministic config: documented defaults, nothing on disk.
    from api_chess import config as config_mod
    monkeypatch.setattr(config_mod, "load",
                        lambda path=None: config_mod.DEFAULTS.copy())

    root = tk.Tk()
    try:
        app = ChessApp(root)
        root.update_idletasks()

        # Window geometry per spec.
        assert root.winfo_reqwidth() > 0
        assert root.title() == "API Chess"

        # Menu structure per spec (exposed as data on the app object).
        structure = app.MENU_STRUCTURE
        assert "File" in structure and "Help" in structure
        assert any("Save game as text file" in s for s in structure["File"])
        assert any("Save settings" in s for s in structure["File"])
        assert any("About" in s for s in structure["Help"])

        # Clocks, board, record table, side fields, buttons exist.
        assert app.clock_panel.white_dial is not None
        assert app.clock_panel.black_dial is not None
        assert app.board_view.canvas is not None
        assert app.record_view.tree is not None
        for fields in (app.white_fields, app.black_fields):
            assert set(fields) == {"url", "model", "api_key"}
        # Default config leaves fields empty (no hardcoded keys/endpoints).
        assert app.white_fields["url"].get() == ""
        assert app.black_fields["api_key"].get() == ""

        # About dialog content is built from package metadata.
        from api_chess import __contact__, __license__, __version__
        assert __version__ == "1.0"
        assert __license__ == "Apache-2.0"
        assert __contact__ == "michal@slavik.life"
    finally:
        root.destroy()


def test_board_renders_initial_position(monkeypatch):
    from api_chess import config as config_mod
    monkeypatch.setattr(config_mod, "load",
                        lambda path=None: config_mod.DEFAULTS.copy())

    root = tk.Tk()
    try:
        root.geometry("900x650")
        app = ChessApp(root)
        root.update()  # forces mapping so the canvas gets a real size
        from api_chess.chess_engine import Board
        app.board_view.set_position(Board())
        root.update()
        items = app.board_view.canvas.find_all()
        # 64 squares + pieces + labels were drawn.
        assert len(items) >= 64
    finally:
        root.destroy()