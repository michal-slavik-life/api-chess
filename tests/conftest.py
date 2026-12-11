# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Shared fixtures: a local mock OpenAI-compatible chat completions server.

No real LLM API is ever called in tests. The server serves scripted
responses (SAN moves with or without a usage block) over real HTTP on
127.0.0.1 so the production requests-based client is exercised too.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional

import pytest


class ScriptedHandler(BaseHTTPRequestHandler):
    """Returns the next scripted response for every POST."""

    server_version = "MockOpenAI/1.0"

    def do_POST(self):  # noqa: N802 (http.server naming)
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length else b""
        try:
            request = json.loads(body) if body else {}
        except ValueError:
            request = {}
        state = self.server.state  # type: ignore[attr-defined]
        state["requests"].append({
            "path": self.path,
            "authorization": self.headers.get("Authorization"),
            "body": request,
        })
        scripted: List[dict] = state["script"]
        index = state["index"]
        state["index"] += 1
        if index < len(scripted):
            response = scripted[index]
        else:
            response = {"content": "invalid-move-xyz"}
        payload = {
            "choices": [{"message": {"role": "assistant",
                                     "content": response["content"]}}],
        }
        usage = response.get("usage")
        if usage is not None:
            payload["usage"] = usage
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # silence test output
        pass


class MockOpenAIServer:
    """Context manager wrapping a threaded mock server."""

    def __init__(self, script: List[dict]):
        self.script = script
        self.httpd: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None

    def __enter__(self) -> "MockOpenAIServer":
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), ScriptedHandler)
        self.httpd.state = {  # type: ignore[attr-defined]
            "script": self.script,
            "index": 0,
            "requests": [],
        }
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                       daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
        if self.thread is not None:
            self.thread.join(timeout=5)
        return False

    @property
    def base_url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return "http://%s:%d" % (host, port)

    @property
    def requests(self) -> List[dict]:
        return self.httpd.state["requests"]  # type: ignore[attr-defined]


def make_script(moves: List[str],
                usage_every: Optional[int] = None) -> List[dict]:
    """Build a script list; usage_every=k adds usage to every k-th reply."""
    script = []
    for i, san in enumerate(moves):
        entry: Dict = {"content": san}
        if usage_every is not None and i % usage_every == 0:
            entry["usage"] = {"prompt_tokens": 100, "completion_tokens": 5,
                              "total_tokens": 105}
        script.append(entry)
    return script


@pytest.fixture
def scripted_server():
    """Factory fixture: scripted_server(script) -> MockOpenAIServer."""
    servers: List[MockOpenAIServer] = []

    def _make(script: List[dict]) -> MockOpenAIServer:
        server = MockOpenAIServer(script)
        server.__enter__()
        servers.append(server)
        return server

    yield _make

    for server in servers:
        server.__exit__()