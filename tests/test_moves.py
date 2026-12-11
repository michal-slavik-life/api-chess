# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""SAN move parsing/validation round-trips and engine retry behaviour."""

import pytest

from api_chess.chess_engine import BLACK, Board
from api_chess.game import Engine, MoveError


def make_engine(script, retry_limit=3):
    """Engine whose client replays *script* (list of (text, tokens))."""
    calls = {"n": 0}

    def client(side, messages):
        index = min(calls["n"], len(script) - 1)
        calls["n"] += 1
        return script[index]

    return Engine(client=client, retry_limit=retry_limit), calls


def test_parse_legal_moves_from_start():
    board = Board()
    engine, _ = make_engine([("e4", 10)])
    san, tokens = engine.play_next_move(board, [])
    assert san == "e4"
    assert tokens == 10
    board.push_san(san)
    assert board.fullmove_number == 1 and board.turn == BLACK


def test_san_round_trip_series():
    """A scripted opening plays back and re-serialises identically."""
    sans = ["e4", "e5", "Nf3", "Nc6", "Bb5", "Nf6", "O-O", "Be7"]
    board = Board()
    for san in sans:
        move = board.parse_san(san)
        assert board.san(move) == san  # canonical SAN round-trip
        board.push(move)
    assert board.fullmove_number == 5


def test_castling_both_sides():
    board = Board("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/"
                  "PPPBBPPP/R3K2R w KQkq - 0 1")
    move = board.parse_san("O-O")
    assert board.san(move) == "O-O"
    board.push(move)
    board2 = Board("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/"
                   "PPPBBPPP/R3K2R b KQkq - 0 1")
    move2 = board2.parse_san("O-O-O")
    assert board2.san(move2) == "O-O-O"


def test_promotion_and_en_passant():
    # Promotion a7-a8=Q gives check along the eighth rank (black king e8).
    board = Board("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    move = board.parse_san("a8=Q")
    assert board.san(move) == "a8=Q+"
    # En passant: after 1.e4 a6 2.e5 d5 the capture is exd6.
    board2 = Board()
    for san in ("e4", "a6", "e5", "d5"):
        board2.push_san(san)
    move2 = board2.parse_san("exd6")
    assert board2.san(move2) == "exd6"
    board2.push(move2)
    from api_chess.chess_engine import parse_square_name
    assert board2.pieces[parse_square_name("d5")] == 0  # captured pawn gone
    assert board2.pieces[parse_square_name("d6")] != 0  # white pawn landed


def test_invalid_move_raises_move_error_after_retries():
    board = Board()
    engine, calls = make_engine([("Qxh9", None), ("not-a-move", None),
                                 ("blahblah", None)])
    with pytest.raises(MoveError):
        engine.play_next_move(board, [])
    assert calls["n"] == 3  # exactly retry_limit attempts


def test_retry_sends_error_back_and_succeeds():
    board = Board()
    engine, calls = make_engine([("Zz9", None), ("e4", None), ("e4", None)])
    san, tokens = engine.play_next_move(board, [])
    assert san == "e4"
    assert calls["n"] == 2  # first attempt invalid, second accepted


def test_retry_limit_of_one_stops_immediately():
    board = Board()
    engine, calls = make_engine([("garbage", None)], retry_limit=1)
    with pytest.raises(MoveError):
        engine.play_next_move(board, [])
    assert calls["n"] == 1


def test_api_error_is_retried_too():
    board = Board()
    attempts = {"n": 0}

    def flaky_client(side, messages):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("connection refused")
        return ("d4", None)

    engine = Engine(client=flaky_client, retry_limit=3)
    san, tokens = engine.play_next_move(board, [])
    assert san == "d4"
    assert attempts["n"] == 2


def test_tokens_none_when_client_returns_none():
    board = Board()
    engine, _ = make_engine([("Nf3", None)])
    san, tokens = engine.play_next_move(board, [])
    assert san == "Nf3"
    assert tokens is None