# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Core game logic: move engine with SAN validation + retries, game log,
and the runner loop shared by the GUI thread and the tests.

No GUI and no network imports here: the LLM call is injected as a callable
``client(side, messages) -> (text, tokens_or_None)`` so everything is
testable offline. Move legality uses the first-party chess_engine module
(see its docstring for why python-chess is not used).
"""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from api_chess import chess_engine
from api_chess.chess_engine import Board, WHITE

SYSTEM_PROMPT = (
    "You are playing a game of chess against an opponent. "
    "Respond with exactly one legal move in Standard Algebraic Notation "
    "(SAN) and nothing else. Do not add explanations, punctuation, or "
    "any other text."
)

Side = str  # "w" or "b"


def _log(msg: str) -> None:
    """Timestamped diagnostic line to stderr (nohup log)."""
    sys.stderr.write("[game %s] %s\n" % (time.strftime("%H:%M:%S"), msg))
    sys.stderr.flush()


@dataclass
class MoveRecord:
    """One entry of the game record: move number, side, SAN, tokens."""

    number: int
    side: Side          # "W" or "B"
    san: str
    tokens: Optional[int]


class MoveError(Exception):
    """A move could not be obtained after the configured retry limit."""


class Engine:
    """Produces one move per call, validated against the board position."""

    # Pause between move attempts (seconds). A short network blip then does
    # not exhaust the retry limit within milliseconds.
    RETRY_DELAY_SECONDS = 2.0

    def __init__(self, client: Callable[[Side, List[Dict[str, str]]],
                                       "tuple[str, Optional[int]]"],
                 retry_limit: int = 3) -> None:
        if retry_limit < 1:
            raise ValueError("retry_limit must be >= 1")
        self.client = client
        self.retry_limit = retry_limit

    @staticmethod
    def build_messages(board: Board, history: List[str]) -> List[Dict[str, str]]:
        """System prompt + position context for the model.

        The side to move is stated explicitly: small models otherwise
        guess the turn from the move list and regularly answer with a
        move for the wrong side, which ends the game after the retries.
        """
        moves_text = " ".join(history) if history else "none (starting position)"
        side = "White" if board.turn == WHITE else "Black"
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",
             "content": ("You are playing %s. Moves so far: %s\n"
                         "Current position FEN: %s\n"
                         "It is your move. Play your move now."
                         % (side, moves_text, board.fen()))},
        ]

    def play_next_move(self, board: Board,
                       history: List[str]) -> "tuple[str, Optional[int]]":
        """Return (san, tokens). Raises MoveError after retry_limit failures.

        Each failure (unparseable move, transport error, or HTTP error) is
        sent back to the model as an error message and the call is retried,
        up to ``retry_limit`` attempts in total.
        """
        messages = self.build_messages(board, history)
        last_error = "unknown error"
        for attempt in range(self.retry_limit):
            if attempt:
                # Brief wait before retrying so a short network blip does
                # not exhaust the retry limit within milliseconds.
                time.sleep(self.RETRY_DELAY_SECONDS)
            try:
                text, tokens = self.client("w" if board.turn == WHITE else "b",
                                           messages)
            except Exception as exc:  # ApiError or anything else
                last_error = "API error: %s" % exc
                _log("attempt %d/%d API error: %s"
                     % (attempt + 1, self.retry_limit, exc))
                messages = messages + [
                    {"role": "assistant", "content": "(no response received)"},
                    {"role": "user",
                     "content": ("Your previous answer could not be used "
                                 "(%s). Respond again with exactly one legal "
                                 "move in SAN." % last_error)},
                ]
                continue
            raw = (text or "").strip()
            try:
                move = board.parse_san(raw)
            except ValueError as exc:
                last_error = "'%s' is not a legal move (%s)" % (raw, exc)
                _log("attempt %d/%d illegal move %r: %s"
                     % (attempt + 1, self.retry_limit, raw, exc))
                messages = messages + [
                    {"role": "assistant", "content": raw},
                    {"role": "user",
                     "content": ("'%s' is not a legal move in this position "
                                 "(%s). Respond again with exactly one legal "
                                 "move in SAN and nothing else." % (raw, exc))},
                ]
                continue
            # Normalised SAN as produced by the engine (e.g. "Qh4#").
            return board.san(move), tokens
        raise MoveError("no legal move after %d attempt(s): %s"
                        % (self.retry_limit, last_error))


class Runner:
    """Drives one game: clocks, moves, end conditions. Runs in a thread.

    ``notify(dict)`` is called with events for the UI:
      {"type": "move", "record": MoveRecord, "fen": str, "clock": {...}}
      {"type": "finished", "result": str, "reason": str}
      {"type": "stopped"}
    """

    def __init__(
        self,
        board: Board,
        clock,
        engine: Engine,
        notify: Optional[Callable[[dict], None]] = None,
    ) -> None:
        self.board = board
        self.clock = clock
        self.engine = engine
        self.notify = notify or (lambda event: None)
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.records: List[MoveRecord] = []
        self.result: Optional[str] = None
        self.error: Optional[str] = None

    # -- control ----------------------------------------------------------
    def request_stop(self) -> None:
        self.stop_event.set()

    def set_pause(self, paused: bool) -> None:
        if paused:
            self.pause_event.set()
            self.clock.pause()
        else:
            self.pause_event.clear()
            self.clock.resume()

    # -- main loop ----------------------------------------------------------
    def run(self) -> None:
        """Run until game end, stop request, or fatal error. Blocking."""
        # Start the clock only when no pause is pending: pause may be set
        # before this thread reaches here (UI race), and starting the clock
        # anyway would make the dials count down while the game is paused.
        if not self.pause_event.is_set():
            self.clock.start()
        try:
            self._run_loop()
        finally:
            # Game over (checkmate, time flag, MoveError) or stop request:
            # freeze the dials so the clock never keeps counting down on a
            # finished game (the UI polls display_remaining for the dial).
            self.clock.pause()

    def _run_loop(self) -> None:
        while not self.stop_event.is_set():
            if self.pause_event.is_set():
                self.pause_event.wait(0.05)
                continue

            # Standard end conditions (checkmate, stalemate, insufficient
            # material, 50-move rule) via the chess engine.
            outcome = self.board.outcome()
            if outcome is not None:
                self.result = describe_outcome(outcome)
                self._emit_finished("game over (%s)" % outcome.termination)
                return

            flagged = self.clock.tick()
            if flagged is not None:
                winner = "b" if flagged == "w" else "w"
                self.result = "1-0" if winner == "w" else "0-1"
                self._emit_finished("time flag: %s lost on time"
                                    % ("White" if flagged == "w" else "Black"))
                return

            side: Side = "w" if self.board.turn == WHITE else "b"
            history = [rec.san for rec in self.records]
            try:
                san, tokens = self.engine.play_next_move(self.board, history)
            except MoveError as exc:
                self.error = str(exc)
                self._emit_finished("stopped: %s" % exc)
                return

            # The side to move thinks during the blocking LLM call above.
            # Charge that elapsed time to its clock now (before the move is
            # committed) and re-check the time flag: a side that runs out of
            # time while thinking loses, and the move it was making does not
            # count.
            flagged = self.clock.tick()
            if flagged is not None:
                winner = "b" if flagged == "w" else "w"
                self.result = "1-0" if winner == "w" else "0-1"
                self._emit_finished("time flag: %s lost on time"
                                    % ("White" if flagged == "w" else "Black"))
                return

            move = self.board.parse_san(san)
            self.board.push(move)
            number = len(self.records) // 2 + 1
            record = MoveRecord(number=number, side=side.upper(),
                                san=san, tokens=tokens)
            self.records.append(record)
            self.clock.note_move(side)
            self.notify({
                "type": "move",
                "record": record,
                "fen": self.board.fen(),
                "clock": dict(self.clock.remaining),
                "side_to_move": self.clock.side_to_move,
            })

        self.notify({"type": "stopped"})

    def _emit_finished(self, reason: str) -> None:
        self.notify({"type": "finished", "result": self.result,
                     "reason": reason})


def describe_outcome(outcome) -> str:
    """Standard result string for a finished-game Outcome."""
    if outcome.winner is None:
        return "1/2-1/2"
    return "1-0" if outcome.winner == WHITE else "0-1"