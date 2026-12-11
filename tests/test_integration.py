# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Full scripted game against the local mock OpenAI-compatible server.

Verifies moves, token counts (including 'n/a' when usage is missing),
retry-on-invalid-move over real HTTP, the final result, and file export.
No real LLM API is contacted.
"""

import queue
import threading

from api_chess.chess_engine import Board
from api_chess.client import call_chat_completion
from api_chess.clock import ChessClock
from api_chess.export import format_game_text
from api_chess.game import Engine, Runner
from tests.conftest import make_script

# Fool's mate: 1. f3 e5 2. g4 Qh4#  (black delivers mate)
SCRIPTED_MOVES = ["f3", "e5", "g4", "Qh4#"]


def test_full_scripted_game_with_mock_server(scripted_server, tmp_path):
    # First reply is invalid to exercise the retry path over HTTP.
    # usage_every=2 -> usage block on scripted replies 0 and 2 (f3, g4).
    script = [{"content": "Zz9"}] + make_script(SCRIPTED_MOVES,
                                                usage_every=2)
    server = scripted_server(script)

    def client(side, messages):
        return call_chat_completion(server.base_url, "mock-model", messages)

    board = Board()
    clock = ChessClock(600)
    engine = Engine(client=client, retry_limit=3)
    events = queue.Queue()
    runner = Runner(board, clock, engine, notify=events.put)

    runner.run()  # blocking; ends on checkmate

    # Moves recorded with correct numbers, side markers and tokens.
    records = [(r.number, r.side, r.san, r.tokens) for r in runner.records]
    assert records == [
        (1, "W", "f3", 105),    # invalid 'Zz9' reply consumed no record
        (1, "B", "e5", None),   # no usage block -> None -> 'n/a'
        (2, "W", "g4", 105),
        (2, "B", "Qh4#", None),
    ]
    assert runner.result == "0-1"
    assert runner.error is None
    outcome = board.outcome()
    assert outcome is not None and outcome.termination == "CHECKMATE"

    # The invalid first answer was sent back and retried (5 requests total).
    assert len(server.requests) == 5
    first_body = server.requests[0]["body"]
    assert first_body["model"] == "mock-model"
    assert first_body["temperature"] == 0.7
    # Second request contains the error feedback about 'Zz9'.
    second_messages = server.requests[1]["body"]["messages"]
    assert any("Zz9" in m.get("content", "") for m in second_messages)
    # Position context (FEN) is sent to the model.
    assert any("FEN" in m.get("content", "") for m in first_body["messages"])

    # Final event carries the result.
    final = None
    while not events.empty():
        final = events.get()
    assert final["type"] == "finished"
    assert final["result"] == "0-1"

    # File export contains header, move list and result.
    text = format_game_text(
        runner.records,
        time_control="10 min + 0 s per side",
        white_endpoint=server.base_url, white_model="mock-model",
        black_endpoint=server.base_url, black_model="mock-model",
        result=runner.result, result_reason="game over (CHECKMATE)",
    )
    out = tmp_path / "api-chess-test.txt"
    out.write_text(text, encoding="utf-8")
    content = out.read_text(encoding="utf-8")
    assert "API Chess - game record" in content
    assert "f3" in content and "Qh4#" in content
    assert "n/a" in content
    assert "Result: 0-1" in content


def test_runner_stop_request(scripted_server):
    """Stop ends the game immediately; the worker thread exits."""
    script = make_script(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"],
                         usage_every=1)
    server = scripted_server(script)

    def client(side, messages):
        return call_chat_completion(server.base_url, "mock-model", messages)

    board = Board()
    clock = ChessClock(600)
    engine = Engine(client=client, retry_limit=3)
    events = queue.Queue()
    runner = Runner(board, clock, engine, notify=events.put)
    thread = threading.Thread(target=runner.run, daemon=True)
    thread.start()

    # Wait for at least one move event, then stop.
    first = events.get(timeout=10)
    assert first["type"] == "move"
    runner.request_stop()
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert runner.result is None  # stopped without a result
    # A terminal event ('stopped' or 'finished') was emitted.
    kinds = []
    while not events.empty():
        kinds.append(events.get()["type"])
    assert kinds and kinds[-1] in ("stopped", "finished")


def test_clock_flag_ends_game_with_loss():
    """When a side's clock is at zero, that side loses and the result is set."""
    board = Board()
    clock = ChessClock(600)
    # Simulate white having already flagged (clock at zero) before the run.
    clock.remaining["w"] = -0.5
    engine = Engine(client=lambda side, messages: ("e4", None), retry_limit=3)
    runner = Runner(board, clock, engine)
    runner.run()
    assert runner.result == "0-1"  # white flagged -> black wins
    assert runner.records == []    # game ended before any move