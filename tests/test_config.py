# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Config save/load round-trip and documented defaults."""

import json
import sys
from pathlib import Path

import pytest

from api_chess import config


def test_defaults_documented():
    cfg = config.load(path=Path("/nonexistent/config.json"))
    assert cfg["time_minutes"] == 10
    assert cfg["time_increment"] == 0
    assert cfg["retry_limit"] == 3
    assert cfg["white"]["api_key"] == ""
    assert cfg["black"]["api_key"] == ""
    assert cfg["white"]["url"] == ""


def test_save_load_round_trip(tmp_path):
    path = tmp_path / "nested" / "config.json"
    cfg = {
        "white": {"url": "http://white.example:11434", "model": "model-a",
                  "api_key": "sk-w"},
        "black": {"url": "http://black.example/v1", "model": "model-b",
                  "api_key": ""},
        "time_minutes": 5,
        "time_increment": 3,
        "retry_limit": 2,
    }
    config.save(cfg, path=path)
    loaded = config.load(path=path)
    assert loaded == cfg


def test_load_ignores_unknown_keys_and_bad_types(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({
        "white": {"url": "http://x", "model": "m", "api_key": "",
                  "stray": 1},
        "time_minutes": "not-a-number",
        "unknown_section": {"a": 1},
    }), encoding="utf-8")
    cfg = config.load(path=path)
    assert cfg["white"]["url"] == "http://x"
    assert "stray" not in cfg["white"]
    assert cfg["time_minutes"] == 10  # default kept for bad value
    assert "unknown_section" not in cfg


def test_load_invalid_json_yields_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    cfg = config.load(path=path)
    assert cfg["time_minutes"] == 10


def test_config_dir_platform_selection(monkeypatch, tmp_path):
    fake_home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: fake_home)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(sys, "platform", "linux")
    assert config.config_dir() == tmp_path / "xdg" / "api-chess"

    monkeypatch.setattr(sys, "platform", "darwin")
    assert config.config_dir() == (fake_home / "Library" / "Application Support"
                                   / "api-chess")

    # Windows: sys.platform == "win32" selects %APPDATA%.
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert config.config_dir() == tmp_path / "roaming" / "api-chess"