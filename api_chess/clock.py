# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Chess clock logic: countdown for the side to move, pause, flag detection.

The clock runs only for the side to move. While paused, no time is consumed
by either side (the reference timestamp is re-based on resume). When a
clock reaches zero, that side has flagged and loses the game.
"""

from __future__ import annotations

import time
from typing import Callable, Dict, Optional


class ChessClock:
    """Two-sided countdown clock with pause/resume and flag detection."""

    def __init__(
        self,
        base_seconds: float,
        increment: float = 0,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        if base_seconds <= 0:
            raise ValueError("base_seconds must be positive")
        self.base_seconds = float(base_seconds)
        self.increment = float(increment)
        self._time_fn = time_fn
        self.remaining: Dict[str, float] = {"w": float(base_seconds),
                                            "b": float(base_seconds)}
        self.side_to_move = "w"
        self._running = False
        self._last = time_fn()

    # -- control ----------------------------------------------------------
    def start(self) -> None:
        """Start counting for the side to move (white by default)."""
        self._running = True
        self._last = self._time_fn()

    def pause(self) -> None:
        """Freeze both clocks; time stops accumulating."""
        self._running = False

    def resume(self) -> None:
        """Resume; paused wall-clock time is NOT charged to either side."""
        self._running = True
        self._last = self._time_fn()

    @property
    def running(self) -> bool:
        return self._running

    # -- time -------------------------------------------------------------
    def tick(self) -> Optional[str]:
        """Advance the running clock by elapsed wall time.

        Returns the side that flagged ("w" or "b"), or None. When paused,
        does nothing and returns None.
        """
        if not self._running:
            return None
        now = self._time_fn()
        elapsed = now - self._last
        self._last = now
        if elapsed <= 0:
            return None
        side = self.side_to_move
        self.remaining[side] -= elapsed
        if self.remaining[side] <= 0:
            self.remaining[side] = 0.0
            self._running = False  # flag freezes the clock
            return side
        return None

    def note_move(self, side: str) -> None:
        """Apply the increment for the side that just moved and switch sides."""
        if side not in self.remaining:
            raise ValueError("unknown side %r" % side)
        if self.increment:
            self.remaining[side] += self.increment
        self.side_to_move = "b" if side == "w" else "w"
        self._last = self._time_fn()

    def remaining_for(self, side: str) -> float:
        return self.remaining[side]

    def display_remaining(self) -> Dict[str, float]:
        """Snapshot for display: like ``remaining`` but the time elapsed since
        the last tick is charged to the side to move, so the dials count down
        smoothly in real time between moves instead of jumping per move.
        Read-only — it never alters the clock's state.
        """
        rem = dict(self.remaining)
        if self._running:
            elapsed = self._time_fn() - self._last
            if elapsed > 0:
                rem[self.side_to_move] = max(
                    0.0, rem[self.side_to_move] - elapsed)
        return rem

    def flagged_side(self) -> Optional[str]:
        """Side whose clock is at zero, if any."""
        for side in ("w", "b"):
            if self.remaining[side] <= 0:
                return side
        return None