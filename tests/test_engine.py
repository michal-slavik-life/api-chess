# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Perft verification and SAN round-trips for the first-party chess engine.

The expected perft counts below are the standard, published values for the
initial chess position and the well-known test positions; matching them
proves the move generator (including castling, en passant, promotions and
pins/checks) is correct.
"""

import pytest

from api_chess.chess_engine import Board

# Published perft values (standard reference numbers).
PERFT_INITIAL = {1: 20, 2: 400, 3: 8902, 4: 197281}
PERFT_POS1 = {1: 48, 2: 2039, 3: 97862}          # Kiwipete
PERFT_POS2 = {1: 14, 2: 191, 3: 2812, 4: 43238}  # position 3 from perft results
PERFT_POS3 = {1: 6, 2: 264, 3: 9467}             # position 4 (en passant heavy)
PERFT_POS4 = {1: 44, 2: 1486, 3: 62379}           # position 5


@pytest.mark.parametrize("depth", [1, 2, 3, 4])
def test_perft_initial_position(depth):
    assert Board().perft(depth) == PERFT_INITIAL[depth]


@pytest.mark.parametrize(("fen", "table"), [
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
     PERFT_POS1),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", PERFT_POS2),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
     PERFT_POS3),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", PERFT_POS4),
])
def test_perft_known_positions(fen, table):
    board = Board(fen)
    for depth, expected in table.items():
        assert board.perft(depth) == expected, (fen, depth)


def test_san_roundtrip_opening():
    board = Board()
    for san in ("e4", "e5", "Nf3", "Nc6", "Bb5", "Nf6", "O-O", "Be7"):
        move = board.parse_san(san)
        assert board.san(move) == san
        board.push(move)


def test_san_fools_mate():
    board = Board()
    for san in ("f3", "e5", "g4", "Qh4#"):
        move = board.parse_san(san)
        assert board.san(move) == san
        board.push(move)
    outcome = board.outcome()
    assert outcome is not None
    assert outcome.termination == "CHECKMATE"
    assert outcome.winner == 1  # black (BLACK == 1)


def test_invalid_san_rejected():
    board = Board()
    for bad in ("", "e9", "Zz9", "Qxh5", "O-O-O", "e4 e5"):
        with pytest.raises(ValueError):
            board.parse_san(bad)


def test_fen_roundtrip():
    board = Board()
    assert board.fen() == Board().fen()
    board.push_san("e4")
    board.push_san("e5")
    board.push_san("Nf3")
    fen = board.fen()
    clone = Board(fen)
    assert clone.fen() == fen


def test_insufficient_material():
    assert Board("8/8/8/4k3/8/8/8/4K3 w - - 0 1").is_insufficient_material()
    assert Board("8/8/8/4k3/8/8/8/B3K3 w - - 0 1").is_insufficient_material()
    assert not Board("8/8/8/4k3/8/8/8/4KR2 w - - 0 1").is_insufficient_material()


def test_fifty_move_rule():
    board = Board("8/8/8/4k3/8/8/8/R3K3 w - - 99 80")
    assert not board.is_fifty_moves()
    board.push_san("Ra2")  # quiet rook move, clock hits 100
    assert board.is_fifty_moves()
    outcome = board.outcome()
    assert outcome is not None and outcome.termination == "FIFTY_MOVES_RULE"


def test_stalemate():
    # Classic stalemate: black king h8, white queen f7, white king g6.
    # Black has no legal move and is not in check.
    board = Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    outcome = board.outcome()
    assert outcome is not None
    assert outcome.termination == "STALEMATE"
    assert outcome.winner is None