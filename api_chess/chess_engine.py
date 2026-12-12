# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Minimal, dependency-free chess engine (first-party, Apache-2.0).

Why this exists: the product spec asked for python-chess (BSD-2-Clause),
but every release of python-chess / chess available on PyPI (verified
2026-12-11, including the real pypi.org metadata) is licensed GPL-3.0+,
which violates the hard "permissive licenses only" constraint. This module
implements the subset the app needs - legal move generation and validation,
Standard Algebraic Notation (SAN) parsing/formatting, FEN, and the game-end
conditions (checkmate, stalemate, insufficient material, 50-move rule) -
using nothing but the Python standard library, and it is verified against
the published perft numbers (see tests/test_engine.py).

Board representation: 0x88. Square index = rank * 16 + file with file
0 = 'a' and rank 0 = rank 1. Pieces are encoded as (color << 3) | type
with color 0 = WHITE, 1 = BLACK and type 1..6 = P N B R Q K.
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

WHITE, BLACK = 0, 1
PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = 1, 2, 3, 4, 5, 6

FILE_NAMES = "abcdefgh"

# Castling rights bits.
WK, WQ, BK_, BQ = 1, 2, 4, 8

_KNIGHT_OFFSETS = ((1, 2), (2, 1), (2, -1), (1, -2),
                   (-1, -2), (-2, -1), (-2, 1), (-1, 2))
_KING_OFFSETS = ((1, 0), (1, 1), (0, 1), (-1, 1),
                 (-1, 0), (-1, -1), (0, -1), (1, -1))
_BISHOP_DIRS = ((1, 1), (1, -1), (-1, -1), (-1, 1))
_ROOK_DIRS = ((1, 0), (0, 1), (-1, 0), (0, -1))

_PIECE_LETTERS = {PAWN: "", KNIGHT: "N", BISHOP: "B",
                  ROOK: "R", QUEEN: "Q", KING: "K"}
_LETTER_PIECES = {"N": KNIGHT, "B": BISHOP, "R": ROOK, "Q": QUEEN, "K": KING}

_FEN_PIECES = {"P": (WHITE, PAWN), "N": (WHITE, KNIGHT), "B": (WHITE, BISHOP),
               "R": (WHITE, ROOK), "Q": (WHITE, QUEEN), "K": (WHITE, KING),
               "p": (BLACK, PAWN), "n": (BLACK, KNIGHT), "b": (BLACK, BISHOP),
               "r": (BLACK, ROOK), "q": (BLACK, QUEEN), "k": (BLACK, KING)}


def color_of(value: int) -> int:
    return value >> 3


def type_of(value: int) -> int:
    return value & 7


def square_name(index: int) -> str:
    return FILE_NAMES[index & 15] + str((index >> 4) + 1)


def parse_square_name(name: str) -> int:
    return (ord(name[0]) - ord("a")) + (int(name[1]) - 1) * 16


def square(file_index: int, rank_index: int) -> int:
    """0x88 square index from file (0=a..7=h) and rank index (0=1..7=8)."""
    return rank_index * 16 + file_index


def make_move_obj(from_square: int, to_square: int,
                  promotion: int = 0) -> "Move":
    return Move(from_square, to_square, promotion)


class Move:
    """A move: from square, to square, optional promotion piece type."""

    __slots__ = ("from_square", "to_square", "promotion")

    def __init__(self, from_square: int, to_square: int,
                 promotion: int = 0) -> None:
        self.from_square = from_square
        self.to_square = to_square
        self.promotion = promotion

    def __eq__(self, other):
        return (isinstance(other, Move)
                and self.from_square == other.from_square
                and self.to_square == other.to_square
                and self.promotion == other.promotion)

    def __hash__(self):
        return hash((self.from_square, self.to_square, self.promotion))

    def __repr__(self):  # pragma: no cover
        return "Move(%s%s%s)" % (square_name(self.from_square),
                                 square_name(self.to_square),
                                 "=Q" if self.promotion == QUEEN else "")


class Outcome:
    """Result of a finished game: winner (or None for a draw) + reason."""

    __slots__ = ("winner", "termination")

    def __init__(self, winner: Optional[int], termination: str) -> None:
        self.winner = winner
        self.termination = termination

    def __repr__(self):  # pragma: no cover
        return "Outcome(winner=%r, termination=%r)" % (self.winner,
                                                       self.termination)


class Board:
    """Standard 8x8 chess position with full legal-move generation."""

    def __init__(self, fen: Optional[str] = None) -> None:
        self.pieces = [0] * 128
        self.turn = WHITE
        self.castling = 0
        self.ep_square = -1        # en-passant target square, or -1
        self.halfmove_clock = 0
        self.fullmove_number = 1
        if fen is None:
            fen = ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR "
                   "w KQkq - 0 1")
        self.load_fen(fen)

    # ---------------------------------------------------------------- FEN
    def load_fen(self, fen: str) -> None:
        parts = fen.split()
        if len(parts) < 1:
            raise ValueError("invalid FEN: %r" % fen)
        self.pieces = [0] * 128
        rows = parts[0].split("/")
        if len(rows) != 8:
            raise ValueError("invalid FEN board: %r" % fen)
        for row_index, row in enumerate(rows):          # row 0 = rank 8
            rank = 7 - row_index
            file_index = 0
            for char in row:
                if char.isdigit():
                    file_index += int(char)
                elif char in _FEN_PIECES:
                    color, ptype = _FEN_PIECES[char]
                    self.pieces[rank * 16 + file_index] = (color << 3) | ptype
                    file_index += 1
                else:
                    raise ValueError("invalid FEN piece %r" % char)
            if file_index != 8:
                raise ValueError("invalid FEN row %r" % row)
        self.turn = BLACK if len(parts) > 1 and parts[1] == "b" else WHITE
        castling = 0
        if len(parts) > 2 and parts[2] != "-":
            for flag in parts[2]:
                castling |= {"K": WK, "Q": WQ, "k": BK_, "q": BQ}.get(flag, 0)
        self.castling = castling
        self.ep_square = -1
        if len(parts) > 3 and parts[3] != "-":
            self.ep_square = parse_square_name(parts[3])
        self.halfmove_clock = int(parts[4]) if len(parts) > 4 else 0
        self.fullmove_number = int(parts[5]) if len(parts) > 5 else 1

    def fen(self) -> str:
        rows = []
        for rank in range(7, -1, -1):
            row = ""
            empty = 0
            for file_index in range(8):
                value = self.pieces[rank * 16 + file_index]
                if value == 0:
                    empty += 1
                    continue
                if empty:
                    row += str(empty)
                    empty = 0
                color, ptype = color_of(value), type_of(value)
                letter = {PAWN: "P", KNIGHT: "N", BISHOP: "B", ROOK: "R",
                          QUEEN: "Q", KING: "K"}[ptype]
                row += letter if color == WHITE else letter.lower()
            if empty:
                row += str(empty)
            rows.append(row)
        castling = ""
        if self.castling & WK:
            castling += "K"
        if self.castling & WQ:
            castling += "Q"
        if self.castling & BK_:
            castling += "k"
        if self.castling & BQ:
            castling += "q"
        ep = square_name(self.ep_square) if self.ep_square >= 0 else "-"
        return "/".join(rows) + " %s %s %s %d %d" % (
            "w" if self.turn == WHITE else "b",
            castling or "-", ep, self.halfmove_clock, self.fullmove_number)

    def copy(self) -> "Board":
        clone = Board()
        clone.pieces = self.pieces[:]
        clone.turn = self.turn
        clone.castling = self.castling
        clone.ep_square = self.ep_square
        clone.halfmove_clock = self.halfmove_clock
        clone.fullmove_number = self.fullmove_number
        return clone

    # ------------------------------------------------------------- attacks
    def _attacked(self, square: int, by_color: int) -> bool:
        """Is *square* attacked by *by_color* (pseudo-attack check)?"""
        rank, file_index = square >> 4, square & 15
        # Pawns: a WHITE pawn on sq attacks sq+16+-1, so *square* is attacked
        # by a white pawn sitting at square-16+-1 (and vice versa for black).
        pawn_dir = -16 if by_color == WHITE else 16
        for df in (-1, 1):
            sq = square + pawn_dir + df
            if 0 <= sq < 128 and (sq & 0x88) == 0:
                value = self.pieces[sq]
                if value and color_of(value) == by_color \
                        and type_of(value) == PAWN:
                    return True
        # Knights.
        for df, dr in _KNIGHT_OFFSETS:
            nf, nr = file_index + df, rank + dr
            if 0 <= nf < 8 and 0 <= nr < 8:
                sq = nr * 16 + nf
                value = self.pieces[sq]
                if value and color_of(value) == by_color \
                        and type_of(value) == KNIGHT:
                    return True
        # King.
        for df, dr in _KING_OFFSETS:
            nf, nr = file_index + df, rank + dr
            if 0 <= nf < 8 and 0 <= nr < 8:
                sq = nr * 16 + nf
                value = self.pieces[sq]
                if value and color_of(value) == by_color \
                        and type_of(value) == KING:
                    return True
        # Sliders: bishops/queens and rooks/queens.
        for df, dr in _BISHOP_DIRS:
            nf, nr = file_index + df, rank + dr
            while 0 <= nf < 8 and 0 <= nr < 8:
                sq = nr * 16 + nf
                value = self.pieces[sq]
                if value:
                    ptype = type_of(value)
                    if color_of(value) == by_color and \
                            ptype in (BISHOP, QUEEN):
                        return True
                    break
                nf += df
                nr += dr
        for df, dr in _ROOK_DIRS:
            nf, nr = file_index + df, rank + dr
            while 0 <= nf < 8 and 0 <= nr < 8:
                sq = nr * 16 + nf
                value = self.pieces[sq]
                if value:
                    ptype = type_of(value)
                    if color_of(value) == by_color and \
                            ptype in (ROOK, QUEEN):
                        return True
                    break
                nf += df
                nr += dr
        return False

    def piece_at(self, index: int):
        """Return (color, piece_type) at *index*, or None when empty."""
        value = self.pieces[index]
        if not value:
            return None
        return color_of(value), type_of(value)

    def king_square(self, color: int) -> int:
        for square in range(128):
            if square & 0x88:
                continue
            value = self.pieces[square]
            if value and color_of(value) == color and type_of(value) == KING:
                return square
        raise ValueError("no king of color %d on board" % color)

    def in_check(self, color: Optional[int] = None) -> bool:
        color = self.turn if color is None else color
        return self._attacked(self.king_square(color), 1 - color)

    # ------------------------------------------------------- move generation
    def _pseudo_moves(self, color: int) -> List[Move]:
        moves: List[Move] = []
        for square in range(128):
            if square & 0x88:
                continue
            value = self.pieces[square]
            if not value or color_of(value) != color:
                continue
            ptype = type_of(value)
            rank, file_index = square >> 4, square & 15
            if ptype == PAWN:
                direction = 16 if color == WHITE else -16
                start_rank = 1 if color == WHITE else 6
                promo_rank = 7 if color == WHITE else 0
                one = square + direction
                if not (one & 0x88) and self.pieces[one] == 0:
                    self._add_pawn(moves, square, one, promo_rank)
                    if rank == start_rank:
                        two = square + 2 * direction
                        if self.pieces[two] == 0:
                            moves.append(Move(square, two))
                for df in (-1, 1):
                    nf = file_index + df
                    if not (0 <= nf < 8):
                        continue
                    target = square + direction + df
                    if target & 0x88:
                        continue
                    target_value = self.pieces[target]
                    if target_value and color_of(target_value) != color:
                        self._add_pawn(moves, square, target, promo_rank)
                    elif target == self.ep_square:
                        moves.append(Move(square, target))
            elif ptype == KNIGHT:
                for df, dr in _KNIGHT_OFFSETS:
                    nf, nr = file_index + df, rank + dr
                    if 0 <= nf < 8 and 0 <= nr < 8:
                        target = nr * 16 + nf
                        target_value = self.pieces[target]
                        if not target_value or color_of(target_value) != color:
                            moves.append(Move(square, target))
            elif ptype == KING:
                for df, dr in _KING_OFFSETS:
                    nf, nr = file_index + df, rank + dr
                    if 0 <= nf < 8 and 0 <= nr < 8:
                        target = nr * 16 + nf
                        target_value = self.pieces[target]
                        if not target_value or color_of(target_value) != color:
                            moves.append(Move(square, target))
                moves.extend(self._castling_moves(color))
            else:
                directions = []
                if ptype in (BISHOP, QUEEN):
                    directions.extend(_BISHOP_DIRS)
                if ptype in (ROOK, QUEEN):
                    directions.extend(_ROOK_DIRS)
                for df, dr in directions:
                    nf, nr = file_index + df, rank + dr
                    while 0 <= nf < 8 and 0 <= nr < 8:
                        target = nr * 16 + nf
                        target_value = self.pieces[target]
                        if not target_value:
                            moves.append(Move(square, target))
                        else:
                            if color_of(target_value) != color:
                                moves.append(Move(square, target))
                            break
                        nf += df
                        nr += dr
        return moves

    @staticmethod
    def _add_pawn(moves: List[Move], source: int, target: int,
                  promo_rank: int) -> None:
        if target >> 4 == promo_rank:
            for promotion in (QUEEN, ROOK, BISHOP, KNIGHT):
                moves.append(Move(source, target, promotion))
        else:
            moves.append(Move(source, target))

    def _castling_moves(self, color: int) -> List[Move]:
        moves: List[Move] = []
        if color == WHITE:
            home, king_sq, rights = 0, 4, (WK, WQ)
            enemy = BLACK
        else:
            home, king_sq, rights = 112, 116, (BK_, BQ)
            enemy = WHITE
        if self.pieces[king_sq] != (color << 3) | KING:
            return moves
        if self.in_check(color):
            return moves
        # King-side.
        if self.castling & rights[0]:
            rook_sq = home + 7
            if self.pieces[rook_sq] == (color << 3) | ROOK \
                    and self.pieces[king_sq + 1] == 0 \
                    and self.pieces[king_sq + 2] == 0 \
                    and not self._attacked(king_sq, enemy) \
                    and not self._attacked(king_sq + 1, enemy) \
                    and not self._attacked(king_sq + 2, enemy):
                moves.append(Move(king_sq, king_sq + 2))
        # Queen-side.
        if self.castling & rights[1]:
            rook_sq = home
            if self.pieces[rook_sq] == (color << 3) | ROOK \
                    and self.pieces[king_sq - 1] == 0 \
                    and self.pieces[king_sq - 2] == 0 \
                    and self.pieces[king_sq - 3] == 0 \
                    and not self._attacked(king_sq, enemy) \
                    and not self._attacked(king_sq - 1, enemy) \
                    and not self._attacked(king_sq - 2, enemy):
                moves.append(Move(king_sq, king_sq - 2))
        return moves

    def legal_moves(self) -> List[Move]:
        """All legal moves for the side to move."""
        color = self.turn
        legal = []
        for move in self._pseudo_moves(color):
            clone = self.copy()
            clone.push(move)
            if not clone._attacked(clone.king_square(color), 1 - color):
                legal.append(move)
        return legal

    # ------------------------------------------------------------ make move
    def push(self, move: Move) -> None:
        """Apply *move* (assumed legal or pseudo-legal; updates state)."""
        color = self.turn
        value = self.pieces[move.from_square]
        ptype = type_of(value)
        captured = self.pieces[move.to_square]

        # En-passant capture removes the pawn behind the target square:
        # a white capturer (moving up) takes a black pawn at to-16,
        # a black capturer (moving down) takes a white pawn at to+16.
        if ptype == PAWN and move.to_square == self.ep_square \
                and not captured:
            captured_sq = move.to_square - (16 if color == WHITE else -16)
            captured = self.pieces[captured_sq]
            self.pieces[captured_sq] = 0

        self.pieces[move.from_square] = 0
        if move.promotion:
            self.pieces[move.to_square] = (color << 3) | move.promotion
        else:
            self.pieces[move.to_square] = value

        # Castling: also move the rook.
        if ptype == KING and abs(move.to_square - move.from_square) == 2:
            home = 0 if color == WHITE else 112
            if move.to_square == move.from_square + 2:   # king-side
                rook_from, rook_to = home + 7, home + 5
            else:                                        # queen-side
                rook_from, rook_to = home, home + 3
            self.pieces[rook_to] = self.pieces[rook_from]
            self.pieces[rook_from] = 0

        # Update castling rights.
        if ptype == KING:
            self.castling &= ~(WK | WQ) if color == WHITE else ~(BK_ | BQ)
        elif move.from_square == 0 or move.to_square == 0:
            self.castling &= ~WQ
        elif move.from_square == 7 or move.to_square == 7:
            self.castling &= ~WK
        elif move.from_square == 112 or move.to_square == 112:
            self.castling &= ~BQ
        elif move.from_square == 119 or move.to_square == 119:
            self.castling &= ~BK_

        # En-passant square for the next move.
        self.ep_square = -1
        if ptype == PAWN and abs(move.to_square - move.from_square) == 32:
            self.ep_square = move.from_square + (16 if color == WHITE else -16)

        # Halfmove clock: reset on pawn move or capture.
        if ptype == PAWN or captured:
            self.halfmove_clock = 0
        else:
            self.halfmove_clock += 1

        if color == BLACK:
            self.fullmove_number += 1
        self.turn = 1 - color

    # ------------------------------------------------------------------- SAN
    def san(self, move: Move) -> str:
        """Standard Algebraic Notation for a legal move of the side to move."""
        legal = self.legal_moves()
        if move not in legal:
            raise ValueError("move %r is not legal in this position" % move)
        value = self.pieces[move.from_square]
        ptype = type_of(value)
        capture = bool(self.pieces[move.to_square]) or \
            (ptype == PAWN and move.to_square == self.ep_square)

        if ptype == KING and abs(move.to_square - move.from_square) == 2:
            base = "O-O" if move.to_square > move.from_square else "O-O-O"
        elif ptype == PAWN:
            base = ""
            if capture:
                base = FILE_NAMES[move.from_square & 15] + "x"
            base += square_name(move.to_square)
            if move.promotion:
                base += "=" + _PIECE_LETTERS[move.promotion]
        else:
            base = _PIECE_LETTERS[ptype]
            # Disambiguation among same-type moves to the same square.
            others = [m for m in legal
                      if m.to_square == move.to_square
                      and m.from_square != move.from_square
                      and type_of(self.pieces[m.from_square]) == ptype]
            if others:
                same_file = [m for m in others
                             if (m.from_square & 15) == (move.from_square & 15)]
                same_rank = [m for m in others
                             if (m.from_square >> 4) == (move.from_square >> 4)]
                if not same_file:
                    base += FILE_NAMES[move.from_square & 15]
                elif not same_rank:
                    base += str((move.from_square >> 4) + 1)
                else:
                    base += FILE_NAMES[move.from_square & 15]
                    base += str((move.from_square >> 4) + 1)
            if capture:
                base += "x"
            base += square_name(move.to_square)

        # Check / mate suffix.
        clone = self.copy()
        clone.push(move)
        if clone.in_check():
            base += "#" if not clone.legal_moves() else "+"
        return base

    _SAN_RE = re.compile(
        r"^(?P<piece>[KQRBN])?(?P<dis>[a-h1-8]*)(x)?(?P<dest>[a-h][1-8])"
        r"(?:=(?P<promo>[KQRBN]))?$", re.IGNORECASE)

    # From-to coordinate notation, e.g. "e2e4", "e2-e4", "Qe2-e4", "Nf3-d4",
    # "e7-e8=Q". Small models drift into this instead of SAN; from+to is
    # unambiguous in chess, so it is accepted as a first-class input.
    _COORD_RE = re.compile(
        r"^(?P<piece>[KQRBN])?(?P<from>[a-h][1-8])-?(?P<to>[a-h][1-8])"
        r"(?:=(?P<promo>[KQRBN]))?$", re.IGNORECASE)

    def parse_san(self, san: str) -> Move:
        """Parse SAN into a legal Move; raises ValueError if invalid."""
        text = san.strip().replace(" ", "")
        # Models sometimes leak a "..." black-move prefix (e.g. "...b6").
        text = text.lstrip(".")
        if not text:
            raise ValueError("empty SAN string")
        # Strip check/mate suffixes.
        text = text.rstrip("+#")
        lowered = text.upper()

        if lowered in ("O-O", "0-0"):
            candidates = [m for m in self.legal_moves()
                          if type_of(self.pieces[m.from_square]) == KING
                          and abs(m.to_square - m.from_square) == 2
                          and m.to_square > m.from_square]
            if len(candidates) != 1:
                raise ValueError("castling not available/ambiguous: %r" % san)
            return candidates[0]
        if lowered in ("O-O-O", "0-0-0"):
            candidates = [m for m in self.legal_moves()
                          if type_of(self.pieces[m.from_square]) == KING
                          and abs(m.to_square - m.from_square) == 2
                          and m.to_square < m.from_square]
            if len(candidates) != 1:
                raise ValueError("queenside castling not available/ambiguous: %r"
                                 % san)
            return candidates[0]

        # From-to coordinate notation (models drift into this instead of SAN).
        coord = self._COORD_RE.match(text)
        if coord:
            from_square = parse_square_name(coord.group("from").lower())
            to_square = parse_square_name(coord.group("to").lower())
            candidates = [m for m in self.legal_moves()
                          if m.from_square == from_square
                          and m.to_square == to_square]
            if not candidates:
                raise ValueError("no legal move %s-%s in this position"
                                 % (coord.group("from").lower(),
                                    coord.group("to").lower()))
            if len(candidates) == 1:
                return candidates[0]
            # Several candidates only happen for promotion: honour the suffix
            # the model gave, else fall back to queen.
            promo_letter = (coord.group("promo") or "").upper()
            if promo_letter:
                want = {"K": KING, "Q": QUEEN, "R": ROOK, "B": BISHOP,
                        "N": KNIGHT}.get(promo_letter, 0)
                for m in candidates:
                    if m.promotion == want:
                        return m
            for m in candidates:
                if m.promotion == QUEEN:
                    return m
            return candidates[0]

        match = self._SAN_RE.match(text)
        if not match:
            raise ValueError("cannot parse SAN: %r" % san)
        piece = _LETTER_PIECES.get((match.group("piece") or "").upper(), PAWN)
        disambig = (match.group("dis") or "").lower()
        dest = parse_square_name(match.group("dest").lower())
        promo_letter = (match.group("promo") or "").upper()
        promo = {"K": KING, "Q": QUEEN, "R": ROOK, "B": BISHOP,
                 "N": KNIGHT}.get(promo_letter, 0)

        candidates = []
        for move in self.legal_moves():
            if type_of(self.pieces[move.from_square]) != piece:
                continue
            if move.to_square != dest:
                continue
            if disambig:
                ok = True
                for char in disambig:
                    if char in FILE_NAMES:
                        ok = ok and (move.from_square & 15) == FILE_NAMES.index(char)
                    else:
                        ok = ok and ((move.from_square >> 4) + 1) == int(char)
                if not ok:
                    continue
            if promo:
                if move.promotion != promo:
                    continue
            elif move.promotion and move.promotion != QUEEN:
                # Promotion without a suffix: only the queen is accepted.
                continue
            candidates.append(move)

        if not candidates:
            raise ValueError("no legal move matches SAN: %r" % san)
        if len(candidates) > 1:
            raise ValueError("ambiguous SAN: %r" % san)
        return candidates[0]

    def push_san(self, san: str) -> Move:
        move = self.parse_san(san)
        self.push(move)
        return move

    # ---------------------------------------------------------- game state
    def is_insufficient_material(self) -> bool:
        """Dead positions per FIDE-ish rules used by python-chess:
        K vs K, K+B vs K, K+N vs K, and K+B vs K+B with bishops on the
        same colour squares."""
        minors = {WHITE: [], BLACK: []}
        for square in range(128):
            if square & 0x88:
                continue
            value = self.pieces[square]
            if not value:
                continue
            color, ptype = color_of(value), type_of(value)
            if ptype == KING:
                continue
            if ptype in (PAWN, ROOK, QUEEN):
                return False
            minors[color].append((ptype, ((square >> 4) + (square & 15)) % 2,
                                  square))
        w, b = minors[WHITE], minors[BLACK]
        if len(w) == 0 and len(b) == 0:
            return True
        if len(w) == 1 and len(b) == 0 and w[0][0] in (KNIGHT, BISHOP):
            return True
        if len(b) == 1 and len(w) == 0 and b[0][0] in (KNIGHT, BISHOP):
            return True
        if len(w) == 1 and len(b) == 1 \
                and w[0][0] == BISHOP and b[0][0] == BISHOP \
                and w[0][1] == b[0][1]:
            return True
        return False

    def is_fifty_moves(self) -> bool:
        return self.halfmove_clock >= 100

    def outcome(self) -> Optional[Outcome]:
        """None while the game continues; an Outcome when it is finished.

        Covers checkmate, stalemate, insufficient material and the
        50-move rule (the spec's list; threefold repetition is not
        required by the spec and therefore not auto-detected).
        """
        if not self.legal_moves():
            if self.in_check():
                return Outcome(1 - self.turn, "CHECKMATE")
            return Outcome(None, "STALEMATE")
        if self.is_insufficient_material():
            return Outcome(None, "INSUFFICIENT_MATERIAL")
        if self.is_fifty_moves():
            return Outcome(None, "FIFTY_MOVES_RULE")
        return None

    # ---------------------------------------------------------------- perft
    def perft(self, depth: int) -> int:
        """Number of leaf nodes at *depth* (move-generation verification)."""
        if depth == 0:
            return 1
        nodes = 0
        for move in self.legal_moves():
            clone = self.copy()
            clone.push(move)
            nodes += clone.perft(depth - 1) if depth > 1 else 1
        return nodes