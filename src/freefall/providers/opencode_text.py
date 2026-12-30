"""Opt-in coding questions. Never hand responses to Freefall's action parser."""

from __future__ import annotations

import json
import os
import re
import uuid

import httpx

from .. import __version__
from ..config import Config, ConfigError, parse_opencode_spec
from .base import ProviderError
from .opencode import MAX_METADATA, _connection, _models, validate_info

GO = "https://opencode.ai/inference/go/openai/v1/chat/completions"
DEFAULT_GO = "opencode-go:deepseek-v4.1-flash"
MAX_PROMPT = 32768


def go_model(spec: str, target: str) -> str:
    vendor, _, model = spec.partition(":")
    if vendor != "opencode-go" or target != "go" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,191}", model):
        raise ConfigError("Expected opencode-go:<model> and --send-to go")
    return model


def _request(client, method, url, body=None):
    client.cookies.clear()
    with client.stream(method, url, json=body) as response:
        if response.status_code != 200:
            raise ProviderError(f"OpenCode HTTP {response.status_code}. No retry.")
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ProviderError("Unexpected OpenCode response encoding")
        buf = bytearray()
        for chunk in response.iter_bytes():
            if len(buf) + len(chunk) > MAX_METADATA:
                raise ProviderError("OpenCode response too large")
            buf.extend(chunk)
        result = json.loads(buf)
        if not isinstance(result, dict) or "error" in result:
            raise ProviderError("Invalid OpenCode response")
        return result


def ask(spec: str, prompt: str, consent: str, config: Config, *, transport=None) -> str:
    """One conversation per invocation. Never share upstream and server credentials."""
    if not prompt.strip() or len(prompt.encode()) > MAX_PROMPT:
        raise ConfigError("Expected 1–32768 bytes of nonblank UTF-8 input")
    headers = {"User-Agent": f"Freefall/{__version__}", "Accept-Encoding": "identity"}
    go = spec.startswith("opencode-go:")
    auth, verify = None, True
    if go:
        model = go_model(spec, consent)
        key = os.getenv("OPENCODE_GO_API_KEY", "")
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            raise ConfigError("Set OPENCODE_GO_API_KEY to your Go key")
        headers.update({"Authorization": f"Bearer {key}", "x-opencode-session": str(uuid.uuid4())})
    else:
        provider, model = parse_opencode_spec(spec)
        origin, auth, verify = _connection(config)
        if consent != origin or auth is None:
            raise ConfigError("Use an authenticated dedicated HTTPS server and --send-to <exact-origin>")
    try:
        with httpx.Client(
            headers=headers,
            auth=auth,
            verify=verify,
            timeout=60,
            trust_env=False,
            follow_redirects=False,
            transport=transport,
        ) as client:
            if go:
                body = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 2048}
                result = _request(client, "POST", GO, body)
                choice = result["choices"][0]
                if choice["finish_reason"] != "stop" or choice["message"].get("tool_calls"):
                    raise ProviderError("Incomplete or unexpected Go response")
                answer = choice["message"]["content"]
            else:
                validate_info(_request(client, "GET", origin + "/api/info"))
                rows = _models(_request(client, "GET", origin + "/api/model"))
                if not any(row.id == f"{provider}/{model}" for row in rows):
                    raise ConfigError("OpenCode chat model unavailable")
                body = {"model": {"providerID": provider, "id": model}, "prompt": prompt}
                result = _request(client, "POST", origin + "/api/experimental/generate/text", body)
                answer = result["data"]["text"]
            if not isinstance(answer, str) or not answer.strip() or len(answer.encode()) > 65536:
                raise ProviderError("Invalid OpenCode text")
            return answer
    except (httpx.HTTPError, KeyError, IndexError, TypeError, AttributeError, ValueError, RecursionError):
        raise ProviderError("OpenCode request failed or response malformed. No retry.") from None
