# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Chess clock: countdown, pause freezing, increment, flag detection."""

from api_chess.clock import ChessClock


class FakeTime:
    """Injectable monotonic clock for deterministic tests."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def test_countdown_runs_for_side_to_move():
    t = FakeTime()
    clock = ChessClock(600, time_fn=t)
    clock.start()
    t.advance(10)
    assert clock.tick() is None
    assert clock.remaining_for("w") == 590
    assert clock.remaining_for("b") == 600  # black untouched


def test_pause_freezes_both_clocks():
    t = FakeTime()
    clock = ChessClock(600, time_fn=t)
    clock.start()
    t.advance(5)
    clock.tick()
    clock.pause()
    t.advance(100)
    assert clock.tick() is None       # paused: nothing consumed
    assert clock.remaining_for("w") == 595
    clock.resume()
    t.advance(5)
    clock.tick()
    assert clock.remaining_for("w") == 590  # paused time NOT charged


def test_flag_ends_clock_and_identifies_side():
    t = FakeTime()
    clock = ChessClock(10, time_fn=t)
    clock.start()
    t.advance(9)
    assert clock.tick() is None
    t.advance(2)
    flagged = clock.tick()
    assert flagged == "w"
    assert clock.remaining_for("w") == 0
    assert clock.flagged_side() == "w"
    assert not clock.running  # flag freezes the clock


def test_switches_side_after_move_and_applies_increment():
    t = FakeTime()
    clock = ChessClock(600, increment=5, time_fn=t)
    clock.start()
    assert clock.side_to_move == "w"
    clock.note_move("w")
    assert clock.side_to_move == "b"
    assert clock.remaining_for("w") == 605  # increment added
    t.advance(3)
    clock.tick()
    assert clock.remaining_for("b") == 597
    assert clock.remaining_for("w") == 605


def test_zero_base_seconds_rejected():
    import pytest
    with pytest.raises(ValueError):
        ChessClock(0)