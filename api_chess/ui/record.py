# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Game record table: move number, side marker (W/B), SAN, token count."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Optional

from api_chess.export import format_token_count
from api_chess.game import MoveRecord


class RecordView(ttk.Frame):
    """Scrollable table of recorded moves."""

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        columns = ("no", "side", "move", "tokens")
        self.tree = ttk.Treeview(self, columns=columns, show="headings",
                                 height=12)
        self.tree.heading("no", text="No.")
        self.tree.heading("side", text="Side")
        self.tree.heading("move", text="Move")
        self.tree.heading("tokens", text="Tokens")
        self.tree.column("no", width=40, anchor="center", stretch=False)
        self.tree.column("side", width=40, anchor="center", stretch=False)
        self.tree.column("move", width=90, anchor="w")
        self.tree.column("tokens", width=70, anchor="e")
        scrollbar = ttk.Scrollbar(self, orient="vertical",
                                  command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def add_record(self, record: MoveRecord) -> None:
        self.tree.insert("", "end", values=(
            record.number, record.side, record.san,
            format_token_count(record.tokens)))
        self.tree.yview_moveto(1.0)

    def clear(self) -> None:
        for item_id in self.tree.get_children():
            self.tree.delete(item_id)