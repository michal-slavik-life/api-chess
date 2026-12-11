# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Game-record formatting: W/B side markers, SAN, token columns, export."""

from datetime import datetime

from api_chess.export import (format_game_text, format_record_row,
                              format_token_count)
from api_chess.game import MoveRecord


def test_token_column_na_when_missing():
    assert format_token_count(None) == "n/a"
    assert format_token_count(0) == "0"
    assert format_token_count(1234) == "1234"


def test_record_row_columns():
    record = MoveRecord(number=1, side="W", san="e4", tokens=105)
    row = format_record_row(record)
    assert row.startswith("  1. W")
    assert "e4" in row
    assert row.endswith("105")
    black = MoveRecord(number=1, side="B", san="e5", tokens=None)
    row_b = format_record_row(black)
    assert " B " in row_b
    assert row_b.endswith("n/a")


def test_game_text_header_moves_result():
    records = [
        MoveRecord(1, "W", "f3", 105),
        MoveRecord(1, "B", "e5", None),
        MoveRecord(2, "W", "g4", 105),
        MoveRecord(2, "B", "Qh4#", 105),
    ]
    text = format_game_text(
        records,
        date=datetime(2026, 12, 11, 14, 30),
        time_control="10 min + 0 s per side",
        white_endpoint="http://white.local:11434",
        white_model="qwen2.5:7b",
        black_endpoint="http://black.local/v1",
        black_model="llama3",
        result="0-1",
        result_reason="game over (CHECKMATE)",
    )
    lines = text.splitlines()
    assert lines[0] == "API Chess - game record"
    assert "Date: 2026-12-11 14:30" in text
    assert "Time control: 10 min + 0 s per side" in text
    assert "White: http://white.local:11434 (qwen2.5:7b)" in text
    assert "Black: http://black.local/v1 (llama3)" in text
    # Move list rows with number, side, SAN, tokens.
    assert any(line.startswith("  1. W") and "f3" in line for line in lines)
    assert any(" B " in line and "e5" in line and line.endswith("n/a")
               for line in lines)
    assert any("Qh4#" in line for line in lines)
    assert "Result: 0-1 (game over (CHECKMATE))" in text


def test_game_text_without_result():
    text = format_game_text([], date=datetime(2026, 1, 1, 0, 0))
    assert "Result:" not in text
    assert "API Chess - game record" in text