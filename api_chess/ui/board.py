# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""2D chessboard rendering on a Tkinter Canvas.

Orientation (Michal, 2026-12-11): white pieces at the top, black at the
bottom; rank 1 at the top, rank 8 at the bottom, file a at the left. Pieces are drawn
with Unicode chess glyphs (filled silhouettes tinted white/black) - no
external image assets. The board scales with the window.
"""

from __future__ import annotations

import tkinter as tk
from typing import Optional

from api_chess import chess_engine
from api_chess.chess_engine import (BISHOP, KING, KNIGHT, PAWN, QUEEN, ROOK,
                                    WHITE, Board, square)

# Filled Unicode glyph per piece type; colour is applied via the text fill.
GLYPHS = {
    KING: "\u265a",   # ♚
    QUEEN: "\u265b",  # ♛
    ROOK: "\u265c",   # ♜
    BISHOP: "\u265d", # ♝
    KNIGHT: "\u265e", # ♞
    PAWN: "\u265f",   # ♟
}

LIGHT_SQUARE = "#f0d9b5"
DARK_SQUARE = "#b58863"
WHITE_PIECE = "#ffffff"
BLACK_PIECE = "#1a1a1a"
BORDER = "#3d3d3d"
LABEL_COLOR = "#e8e8e8"


class BoardView(tk.Frame):
    """Canvas that draws the board; call set_position() after every move."""

    def __init__(self, master, **kwargs):
        super().__init__(master, bg=BORDER, **kwargs)
        self._board: Optional[Board] = None
        self.canvas = tk.Canvas(self, bg=BORDER, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda event: self._redraw())

    def set_position(self, board: Board) -> None:
        self._board = board
        self._redraw()

    def _redraw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 2 or height <= 2:
            return  # not mapped yet; <Configure> will redraw
        size = min(width, height)
        offset_x = (width - size) // 2
        offset_y = (height - size) // 2
        square_size = size / 8.0
        font_size = max(8, int(square_size * 0.72))
        label_font = max(7, int(square_size * 0.22))

        board = self._board
        for row in range(8):          # row 0 = rank 1 (top; white up)
            for col in range(8):      # col 0 = file a (left)
                x1 = offset_x + col * square_size
                y1 = offset_y + row * square_size
                x2 = x1 + square_size
                y2 = y1 + square_size
                color = LIGHT_SQUARE if (row + col) % 2 == 1 else DARK_SQUARE
                canvas.create_rectangle(x1, y1, x2, y2, fill=color, width=0)
                if board is not None:
                    sq = square(col, row)
                    piece = board.piece_at(sq)
                    if piece is not None:
                        piece_color, piece_type = piece
                        canvas.create_text(
                            (x1 + x2) / 2, (y1 + y2) / 2,
                            text=GLYPHS[piece_type],
                            fill=WHITE_PIECE if piece_color == WHITE
                            else BLACK_PIECE,
                            font=("TkDefaultFont", font_size),
                        )
                # File letters on the bottom row, rank numbers on the left.
                if row == 7:
                    canvas.create_text((x1 + x2) / 2, y2 - label_font / 2 - 1,
                                       text=chess_engine.FILE_NAMES[col],
                                       fill=DARK_SQUARE if (row + col) % 2 == 1
                                       else LIGHT_SQUARE,
                                       font=("TkDefaultFont", label_font, "bold"))
                if col == 0:
                    canvas.create_text(x1 + label_font / 2 + 1,
                                       (y1 + y2) / 2,
                                       text=str(row + 1),
                                       fill=DARK_SQUARE if (row + col) % 2 == 1
                                       else LIGHT_SQUARE,
                                       font=("TkDefaultFont", label_font, "bold"))