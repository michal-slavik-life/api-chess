# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""OpenAI-compatible chat completions client.

POST {url}/chat/completions with JSON {"model": ..., "messages": [...],
"temperature": 0.7}. URLs that already include /v1 or /chat/completions are
handled gracefully. The optional API key is sent as
"Authorization: Bearer <key>" only when non-empty.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests

DEFAULT_TEMPERATURE = 0.7
DEFAULT_TIMEOUT = 120  # seconds


class ApiError(Exception):
    """Raised when the endpoint is unreachable or returns an error."""


def chat_completions_url(base_url: str) -> str:
    """Return the chat-completions URL for a user-supplied base URL.

    Examples:
        http://host            -> http://host/v1/chat/completions
        http://host/v1         -> http://host/v1/chat/completions
        http://host/v1/        -> http://host/v1/chat/completions
        http://host/chat/completions -> unchanged
        http://host/api        -> http://host/api/v1/chat/completions
    """
    url = (base_url or "").strip().rstrip("/")
    if not url:
        raise ValueError("empty API URL")
    if url.endswith("/chat/completions"):
        return url
    path = urlparse(url).path.rstrip("/")
    last = path.rsplit("/", 1)[-1] if "/" in path else path
    if re.fullmatch(r"v\d+(alpha|beta)?", last):
        # Last path segment looks like a version (v1, v2, v3beta, ...).
        return url + "/chat/completions"
    return url + "/v1/chat/completions"


def extract_tokens(usage: Any) -> Optional[int]:
    """Total tokens from a usage object, or None when absent/incomplete.

    Prefers "total_tokens"; otherwise sums prompt_tokens + completion_tokens
    when both are present.
    """
    if not isinstance(usage, dict):
        return None
    total = usage.get("total_tokens")
    if isinstance(total, int) and total >= 0:
        return total
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    if isinstance(prompt, int) and isinstance(completion, int):
        return prompt + completion
    return None


def build_headers(api_key: str = "") -> Dict[str, str]:
    """HTTP headers for a chat-completions request.

    The optional API key is sent as "Authorization: Bearer <key>" only
    when non-empty; no Authorization header is set otherwise (local
    servers like Ollama need none).
    """
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    return headers


def call_chat_completion(
    base_url: str,
    model: str,
    messages: List[Dict[str, str]],
    api_key: str = "",
    temperature: float = DEFAULT_TEMPERATURE,
    timeout: float = DEFAULT_TIMEOUT,
    session: Optional[requests.Session] = None,
) -> Tuple[str, Optional[int]]:
    """Call the chat completions endpoint; return (text, tokens-or-None).

    Raises ApiError on transport failures, non-2xx responses, malformed
    JSON, or a response without a message content.
    """
    url = chat_completions_url(base_url)
    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    headers = build_headers(api_key)

    http = session or requests
    try:
        response = http.post(url, json=payload, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        raise ApiError("request to %s failed: %s" % (url, exc)) from exc

    if response.status_code != 200:
        raise ApiError("HTTP %d from %s: %s"
                       % (response.status_code, url, response.text[:200]))

    try:
        data = response.json()
    except ValueError as exc:
        raise ApiError("invalid JSON from %s" % url) from exc

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ApiError("response has no choices[0].message.content") from exc

    if content is None:
        content = ""
    return str(content), extract_tokens(data.get("usage"))