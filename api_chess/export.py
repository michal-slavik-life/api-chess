# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Plain-text export of the game record (File menu / Export button)."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from api_chess.game import MoveRecord


def format_token_count(tokens: Optional[int]) -> str:
    """Token column value: the number, or 'n/a' when the provider gave none."""
    return "n/a" if tokens is None else str(tokens)


def format_record_row(record: MoveRecord) -> str:
    """One game-record line: move number, side marker, SAN, tokens."""
    return "%3d. %s %-8s %s" % (record.number, record.side, record.san,
                                format_token_count(record.tokens))


def format_game_text(
    records: List[MoveRecord],
    date: Optional[datetime] = None,
    time_control: str = "",
    white_endpoint: str = "",
    white_model: str = "",
    black_endpoint: str = "",
    black_model: str = "",
    result: Optional[str] = None,
    result_reason: str = "",
) -> str:
    """Build the full export text: header, move list, final result if any."""
    now = date or datetime.now()
    lines: List[str] = []
    lines.append("API Chess - game record")
    lines.append("Date: %s" % now.strftime("%Y-%m-%d %H:%M"))
    if time_control:
        lines.append("Time control: %s" % time_control)
    lines.append("White: %s (%s)" % (white_endpoint or "not configured",
                                     white_model or "not configured"))
    lines.append("Black: %s (%s)" % (black_endpoint or "not configured",
                                     black_model or "not configured"))
    lines.append("")
    lines.append("  No. Side Move     Tokens")
    for record in records:
        lines.append(format_record_row(record))
    if result is not None:
        lines.append("")
        if result_reason:
            lines.append("Result: %s (%s)" % (result, result_reason))
        else:
            lines.append("Result: %s" % result)
    return "\n".join(lines) + "\n"