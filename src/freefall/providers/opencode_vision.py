"""Experimental visual planners. Only the isolated virtual desktop constructs these."""

from __future__ import annotations

import asyncio
import json
import os
import uuid

import httpx

from .. import __version__
from ..config import ConfigError
from .base import ProviderError, StreamTiming
from .opencode import _connection
from .opencode_events import MAX_TEXT, invalid
from .opencode_session import _GenerationSession
from .opencode_text import GO


class _VisualPlanner:
    supports_images = True
    supports_audio_in = False
    supports_ax_history = False
    coordinate_space = "pixels"

    async def stream(self, messages, *, images=(), tools=(), max_tokens=800):
        if tools or len(images) != 1 or not 1 <= max_tokens <= 4096:
            raise invalid()
        if [m.role for m in messages] != ["system", "user"]:
            raise invalid()
        self.timing = StreamTiming()
        try:
            async with asyncio.timeout(30):
                text = await self._plan(messages, images[0], max_tokens)
            used = self.timing.output_tokens
            if type(used) is not int or not 0 < used <= max_tokens:
                raise invalid()
            if not isinstance(text, str) or not text.strip() or len(text.encode()) > MAX_TEXT:
                raise invalid()
        except (httpx.HTTPError, TimeoutError, ValueError, TypeError, LookupError, AttributeError, RecursionError):
            raise invalid() from None
        # Brain dispatches complete lines immediately. Never expose an unverified prefix.
        self.timing.mark_token()
        self.timing.mark_done()
        yield text


class ServerPlanner(_VisualPlanner):
    def __init__(self, spec, config, target, *, transport=None):
        origin, auth, verify = _connection(config)
        if target != origin or auth is None:
            raise ConfigError("Require authenticated dedicated HTTPS and exact --send-to origin")
        self.name = spec
        self.session = _GenerationSession(spec, origin, auth, verify, transport)

    async def _plan(self, messages, frame, limit):
        # V2 generate has no separate role or server-enforced token budget.
        # Keep this evaluation separate from actual Drive.
        prompt = messages[0].content + "\n\nTask context:\n" + messages[1].content
        self.session.timing = self.timing
        return await self.session._generate(frame.jpeg, prompt)


class GoPlanner(_VisualPlanner):
    def __init__(self, spec, target, *, transport=None):
        if target != "go" or spec != "opencode-go:kimi-k3":
            raise ConfigError("Visual Go evaluation requires opencode-go:kimi-k3 and --send-to go")
        self._key()
        self.name = spec
        self.transport = transport
        self.session_id = str(uuid.uuid4())

    @staticmethod
    def _key():
        key = os.getenv("OPENCODE_GO_API_KEY", "")
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            raise ProviderError("Set OPENCODE_GO_API_KEY", retryable=False)
        return key

    async def _plan(self, messages, frame, limit):
        key = self._key()
        headers = {
            "User-Agent": f"Freefall/{__version__}",
            "Authorization": f"Bearer {key}",
            "x-opencode-session": self.session_id,
            "Accept-Encoding": "identity",
        }
        parts = [
            {"type": "text", "text": messages[1].content},
            {"type": "image_url", "image_url": {"url": frame.data_url()}},
        ]
        body = {
            "model": self.name.partition(":")[2],
            "max_tokens": limit,
            "messages": [{"role": "system", "content": messages[0].content}, {"role": "user", "content": parts}],
        }
        async with httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False) as client:
            async with client.stream("POST", GO, headers=headers, json=body, timeout=25) as response:
                self.timing.mark_headers()
                if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                    raise invalid()
                buf = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(buf) + len(chunk) > 256 * 1024:
                        raise invalid()
                    buf.extend(chunk)
        result = json.loads(buf)
        if "error" in result or result["model"] != "kimi-k3" or len(result["choices"]) != 1:
            raise invalid()
        choice = result["choices"][0]
        msg = choice["message"]
        if choice["finish_reason"] != "stop" or msg["role"] != "assistant":
            raise invalid()
        if msg.get("tool_calls") or msg.get("function_call") or msg.get("refusal"):
            raise invalid()
        self.timing.input_tokens = result["usage"]["prompt_tokens"]
        if type(self.timing.input_tokens) is not int or self.timing.input_tokens < 0:
            raise invalid()
        self.timing.output_tokens = result["usage"]["completion_tokens"]
        return msg["content"]
