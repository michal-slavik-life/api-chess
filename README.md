# API Chess

API Chess is a cross-platform desktop application (Windows, macOS, Linux)
in which **two independent LLM models play one chess game against each
other**. Each side is configured with its own OpenAI-compatible chat
completions endpoint URL and model, so the two players can be completely
different providers and models.

The main window shows:

- **center** – a 2D chessboard (Unicode glyphs, no external assets),
  black pieces at the top, white at the bottom, scaling with the window;
- **left, top** – analog chess clocks (circular dial faces, one hand per
  player); the clock of the side to move runs, Pause freezes both, and a
  flagged clock ends the game;
- **left, bottom** – the game record in Standard Algebraic Notation (SAN)
  with columns: move number, side marker (W/B), the SAN move, and the
  number of tokens used for that move (from the API response `usage`;
  `n/a` when the provider returns none);
- **right** – configuration for the WHITE pieces (endpoint URL, model,
  optional API key) and the same for the BLACK pieces, plus the Start,
  Pause, Stop and Export buttons;
- **menu bar** – File → *Save game as text file…*, File → *Save
  settings…*, Help → *About*.

## How to run

Requires Python **3.9 or newer** (the macOS system/CLT Python 3.9.6 works;
the code deliberately avoids all Python 3.10+ syntax and stdlib features,
and it also runs unchanged on newer versions such as 3.14).

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m api_chess
```

### Windows

```bat
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m api_chess
```

Only the Python standard library (Tkinter) and `requests` are needed at
runtime; the chess rules engine is built into the app
(`api_chess/chess_engine.py`). On Linux, Tkinter may need to be installed
by your distribution (e.g. `sudo apt install python3-tk`).

## Configuration

Each side (White and Black) is configured independently in the right-hand
panel:

1. **API endpoint URL** – any OpenAI-compatible chat completions server,
   e.g. `http://localhost:11434` (Ollama), `https://api.example.com/v1`,
   or a full `.../chat/completions` URL. URLs that already include `/v1`
   or `/chat/completions` are handled gracefully.
2. **Model** – the model name expected by that endpoint.
3. **API key (optional)** – empty by default, which is correct for local
   servers like Ollama. When set, it is sent as
   `Authorization: Bearer <key>`; when empty, no Authorization header is
   sent. No keys or endpoints are hardcoded anywhere in the app.

Settings can be persisted with **File → Save settings…** to a JSON file
and are loaded again automatically at startup. The configuration file
lives in the platform user config directory:

- Linux: `~/.config/api-chess/config.json`
- macOS: `~/Library/Application Support/api-chess/config.json`
- Windows: `%APPDATA%\api-chess\config.json`

Example `config.json`:

```json
{
  "white": {"url": "http://localhost:11434", "model": "llama3.1", "api_key": ""},
  "black": {"url": "https://api.example.com/v1", "model": "gpt-4o-mini", "api_key": "***"},
  "time_minutes": 10,
  "time_increment": 0,
  "retry_limit": 3
}
```

## Documented defaults

- **Time control:** 10 minutes per side, 0 increment
  (`time_minutes` / `time_increment` in the settings file).
- **Retry limit:** 3 – an invalid or unparseable model answer is sent back
  to the model as an error and the call is retried, up to 3 attempts in
  total; after 3 failures the game stops and the reason is shown.
- **API key:** optional, empty by default (for local servers).
- **Start semantics:** *Start* always begins a new game from the standard
  initial position; an unfinished previous game is not resumed. *Stop*
  ends the game immediately with no resume.
- **Temperature:** 0.7 for model calls.
- **Game end:** checkmate, stalemate, insufficient material and the
  50-move rule are detected by the built-in chess engine; a flagged clock
  ends the game with a loss for the flagging side.

## Export

The **Export** button and **File → Save game as text file…** write a
plain-text file (default name `api-chess-YYYYMMDD-HHMM.txt`) containing a
header (app name, date, time control, white/black endpoint + model), the
move list (number, W/B, SAN, tokens) and the final result if the game
finished.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The test suite covers SAN parsing/validation round-trips, clock countdown
and flag logic, config save/load, game-record formatting, and a full
scripted game against a local mock OpenAI-compatible HTTP server (moves,
token counts, retry behaviour, file export). No real LLM API is ever
called during tests. The GUI smoke test runs when a display is available
(on headless Linux use `xvfb-run pytest`).

## License

- **Application:** Apache-2.0 (see `LICENSE`; SPDX headers are present in
  every source file).
- **Dependencies (all permissive):**
  - built-in chess engine (`api_chess/chess_engine.py`) – first-party,
    Apache-2.0, standard library only
  - `requests` – Apache-2.0
  - `pytest` (tests only) – MIT
  - Python standard library incl. Tkinter – PSF License

**Note on python-chess:** the original spec named python-chess
(BSD-2-Clause), but every release of python-chess / chess available on
PyPI (verified against the live PyPI metadata on 2026-12-11) is licensed
GPL-3.0+, which would violate the hard "permissive licenses only"
constraint. The app therefore embeds its own minimal chess engine instead;
it is verified against the published perft numbers in the test suite
(`tests/test_engine.py`).

Contact: michal@slavik.life