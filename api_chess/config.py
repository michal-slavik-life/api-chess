# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Configuration handling: defaults, platform config dir, JSON load/save.

Documented defaults (per product spec):
- time control: 10 minutes per side, 0 second increment
- retry limit for invalid model moves: 3
- API keys are optional (empty by default for local servers like Ollama)
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

APP_NAME = "api-chess"

#: Default configuration values. Every key can be overridden in the JSON file.
DEFAULTS: Dict[str, Any] = {
    # Per-side settings. "side" is "w" (white) or "b" (black).
    "white": {
        "url": "",
        "model": "",
        # Optional; sent as "Authorization: Bearer <key>" only when non-empty.
        "api_key": "",
    },
    "black": {
        "url": "",
        "model": "",
        "api_key": "",
    },
    # Time control in seconds per side plus per-move increment.
    "time_minutes": 10,
    "time_increment": 0,
    # Maximum number of attempts (initial + retries) to get a legal move.
    "retry_limit": 3,
}


def config_dir() -> Path:
    """Return the platform-specific user configuration directory.

    Linux:   ~/.config/api-chess/           (honours XDG_CONFIG_HOME)
    macOS:   ~/Library/Application Support/api-chess/
    Windows: %APPDATA%\\api-chess
    """
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    return base / APP_NAME


def config_path() -> Path:
    """Full path of the configuration file (created on save, read on start)."""
    return config_dir() / "config.json"


def _side(raw: Any) -> Dict[str, str]:
    """Normalise one side block, filling missing keys with defaults."""
    side = dict(DEFAULTS["white"])
    if isinstance(raw, dict):
        for key in ("url", "model", "api_key"):
            if isinstance(raw.get(key), str):
                side[key] = raw[key]
    return side


def load(path: Optional[Path] = None) -> Dict[str, Any]:
    """Load configuration from *path* (default: platform config path).

    Missing file or invalid JSON yields the documented defaults. Unknown
    keys are ignored; known keys keep their default when absent.
    """
    cfg: Dict[str, Any] = json.loads(json.dumps(DEFAULTS))  # deep copy
    target = Path(path) if path is not None else config_path()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return cfg
    if not isinstance(raw, dict):
        return cfg
    cfg["white"] = _side(raw.get("white"))
    cfg["black"] = _side(raw.get("black"))
    for key in ("time_minutes", "time_increment", "retry_limit"):
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            cfg[key] = max(0, int(value))
    if cfg["retry_limit"] < 1:
        cfg["retry_limit"] = 1
    return cfg


def save(cfg: Dict[str, Any], path: Optional[Path] = None) -> Path:
    """Write configuration as JSON to *path*; parent dirs are created."""
    target = Path(path) if path is not None else config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    # Only persist the documented keys, never stray data.
    data = {
        "white": _side(cfg.get("white")),
        "black": _side(cfg.get("black")),
        "time_minutes": int(cfg.get("time_minutes", DEFAULTS["time_minutes"])),
        "time_increment": int(cfg.get("time_increment", DEFAULTS["time_increment"])),
        "retry_limit": max(1, int(cfg.get("retry_limit", DEFAULTS["retry_limit"]))),
    }
    target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return target