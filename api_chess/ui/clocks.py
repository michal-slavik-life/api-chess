# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Analog chess clocks: circular dial faces, one hand per player.

The dial of the side to move runs; pause freezes both dials. A hand
sweeps clockwise from 12 o'clock, its angle proportional to the remaining
time. When a clock flags, the game ends (handled by the runner).
"""

from __future__ import annotations

import math
import tkinter as tk

DIAL_BG = "#2b2b2b"
DIAL_FACE = "#f5f5f0"
DIAL_RIM = "#555555"
HAND_COLOR = "#c0392b"
ACTIVE_COLOR = "#27ae60"
TEXT_COLOR = "#222222"


def format_clock(seconds: float) -> str:
    """Format remaining seconds as M:SS (or H:MM:SS when over an hour)."""
    total = max(0, int(round(seconds)))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return "%d:%02d:%02d" % (hours, minutes, secs)
    return "%d:%02d" % (minutes, secs)


class ClockDial(tk.Canvas):
    """One analog dial for one player."""

    def __init__(self, master, label: str, **kwargs):
        super().__init__(master, bg=DIAL_BG, highlightthickness=0, **kwargs)
        self.label_text = label
        self.bind("<Configure>", lambda event: self._draw(0.0, "", False))

    def update_dial(self, fraction: float, time_text: str, active: bool) -> None:
        self._draw(fraction, time_text, active)

    def _draw(self, fraction: float, time_text: str, active: bool) -> None:
        self.delete("all")
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 2 or height <= 2:
            return
        cx, cy = width / 2, height / 2
        radius = min(width, height) / 2 - 6
        if radius <= 4:
            return
        rim = ACTIVE_COLOR if active else DIAL_RIM
        # Dial face and rim.
        self.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                         fill=DIAL_FACE, outline=rim, width=3)
        # Tick marks at 12/3/6/9.
        for angle in (0, 90, 180, 270):
            rad = math.radians(angle - 90)
            x1 = cx + (radius - 6) * math.cos(rad)
            y1 = cy + (radius - 6) * math.sin(rad)
            x2 = cx + (radius - 1) * math.cos(rad)
            y2 = cy + (radius - 1) * math.sin(rad)
            self.create_line(x1, y1, x2, y2, fill=TEXT_COLOR, width=2)
        # Hand: angle proportional to remaining fraction, clockwise from top.
        fraction = max(0.0, min(1.0, fraction))
        angle = math.radians(fraction * 360 - 90)
        hand_len = radius - 10
        self.create_line(cx, cy, cx + hand_len * math.cos(angle),
                         cy + hand_len * math.sin(angle),
                         fill=HAND_COLOR, width=3)
        self.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=TEXT_COLOR,
                         width=0)
        # Remaining time in the centre, player label above.
        if time_text:
            self.create_text(cx, cy + radius / 2.4, text=time_text,
                             fill=TEXT_COLOR,
                             font=("TkDefaultFont", max(9, int(radius / 4)),
                                   "bold"))
        self.create_text(cx, 10, text=self.label_text, fill="#dddddd",
                         font=("TkDefaultFont", 9, "bold"))


class ClockPanel(tk.Frame):
    """Two dials stacked vertically: white on top of black (board order)."""

    def __init__(self, master, base_seconds: float, **kwargs):
        super().__init__(master, bg=DIAL_BG, **kwargs)
        self.base_seconds = max(1.0, float(base_seconds))
        self.white_dial = ClockDial(self, "WHITE")
        self.black_dial = ClockDial(self, "BLACK")
        self.white_dial.pack(fill="both", expand=True, padx=4, pady=4)
        self.black_dial.pack(fill="both", expand=True, padx=4, pady=4)

    def set_base_seconds(self, base_seconds: float) -> None:
        self.base_seconds = max(1.0, float(base_seconds))

    def update_clocks(self, remaining: dict, side_to_move: str,
                      running: bool) -> None:
        """remaining: {"w": seconds, "b": seconds}; side_to_move: "w"/"b"."""
        for side, dial in (("w", self.white_dial), ("b", self.black_dial)):
            seconds = float(remaining.get(side, self.base_seconds))
            fraction = seconds / self.base_seconds if self.base_seconds else 0.0
            dial.update_dial(fraction, format_clock(seconds),
                             active=(side == side_to_move and running))