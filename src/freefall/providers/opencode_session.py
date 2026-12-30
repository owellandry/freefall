"""V2 generation and mock-only streaming.

A version string, model listing,
"deny" permissions and even a successful fixture cannot attest OS isolation.
The API accepts an image and user text, NOT arbitrary system/history roles or
a max-output-token constraint. Neither path is a Freefall Drive provider.
"""

from __future__ import annotations

import asyncio
import base64
import json
import uuid
from collections.abc import Sequence
from contextlib import asynccontextmanager
from typing import Any

import httpx

from ..catalog import CatalogError
from ..config import ConfigError, parse_opencode_spec
from .base import StreamTiming
from .opencode import BLOCKED, MAX_METADATA, _models, validate_info
from .opencode_events import MAX_FRAME, MAX_TEXT, Turn, events, invalid


@asynccontextmanager
async def _bounded_turn(seconds=8):
    try:
        async with asyncio.timeout(seconds):
            yield
    except (httpx.HTTPError, TimeoutError, UnicodeError, RecursionError):
        raise invalid() from None


class _GenerationSession:
    supports_ax_history = False
    request_timeout = 25
    turn_timeout = 30

    def __init__(self, spec, origin, auth, verify, transport):
        provider, model = parse_opencode_spec(spec)
        self.model = {"providerID": provider, "id": model}
        self.origin, self.auth, self.verify = origin, auth, verify
        self.transport = transport
        self.timing = StreamTiming()

    async def _json(self, client, method, path, body=None, status=200) -> Any:
        client.cookies.clear()
        async with client.stream(method, path, json=body) as resp:
            if resp.status_code != status or resp.headers.get("content-encoding", "identity") != "identity":
                raise invalid()
            limit = MAX_METADATA if path == "/api/model" else MAX_FRAME
            buf = bytearray()
            async for chunk in resp.aiter_bytes():
                if len(buf) + len(chunk) > limit:
                    raise invalid()
                buf.extend(chunk)
            if status == 204:
                return None
            try:
                data = json.loads(buf)
            except (ValueError, RecursionError):
                raise invalid() from None
            if not isinstance(data, dict):
                raise invalid()
            return data

    @asynccontextmanager
    async def _session(self):
        async with httpx.AsyncClient(
            base_url=self.origin,
            auth=self.auth,
            verify=self.verify,
            transport=self.transport,
            trust_env=False,
            follow_redirects=False,
            timeout=self.request_timeout,
            headers={"accept-encoding": "identity"},
        ) as client:
            try:
                validate_info(await self._json(client, "GET", "/api/info"))
                rows = _models(await self._json(client, "GET", "/api/model"))
            except CatalogError:
                raise invalid() from None
            ident = self.model["providerID"] + "/" + self.model["id"]
            if not any(m.id == ident and m.vision for m in rows):
                raise ConfigError("OpenCode: the exact enabled visual chat model was not found")
            sid = "ses_" + uuid.uuid4().hex
            body = {
                "id": sid,
                "title": "Freefall fixture",
                "agent": "freefall-planner",
                "model": self.model,
                "permissions": [{"action": "*", "resource": "*", "effect": "deny"}],
            }
            rec = (await self._json(client, "POST", "/api/session", body)).get("data")
            if (
                not isinstance(rec, dict)
                or rec.get("id") != sid
                or rec.get("model") != self.model
                or rec.get("agent") != body["agent"]
                or rec.get("parentID") is not None
                or rec.get("permissions") != body["permissions"]
            ):
                raise invalid()  # never interrupt/delete a mismatched or borrowed session
            path = "/api/session/" + sid
            try:
                yield client, path, sid
            except BaseException:
                # Bounded best effort. Never mask cancellation, re-POST or follow a foreign id.
                try:
                    async with asyncio.timeout(1):
                        await self._json(client, "POST", path + "/interrupt?resume=false")
                except Exception:
                    pass
                try:
                    async with asyncio.timeout(1):
                        await self._json(client, "DELETE", path, status=204)
                except Exception:
                    pass
                raise
            else:
                async with asyncio.timeout(1):
                    await self._json(client, "DELETE", path, status=204)

    @staticmethod
    def _files(images: bytes | Sequence[bytes]):
        frames = (images,) if isinstance(images, bytes) else images
        if not isinstance(frames, (tuple, list)) or not 1 <= len(frames) <= 2:
            raise ConfigError("OpenCode fixture needs one or two in-memory JPEGs")
        files = []
        for index, jpeg in enumerate(frames, 1):
            if (
                not isinstance(jpeg, bytes)
                or not 4 < len(jpeg) <= 512 * 1024
                or not jpeg.startswith(b"\xff\xd8")
                or not jpeg.endswith(b"\xff\xd9")
            ):
                raise ConfigError("OpenCode fixture needs bounded JPEGs")
            files.append(
                {
                    "name": f"fixture-{index}.jpg",
                    "uri": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii"),
                }
            )
        return files

    async def _generate(self, jpeg: bytes | Sequence[bytes], prompt: str) -> str:
        attachment = self._files(jpeg)
        async with _bounded_turn(self.turn_timeout), self._session() as (client, path, _):
            result = await self._json(
                client,
                "POST",
                path + "/generate",
                {"prompt": prompt, "files": attachment},
            )
            data = result.get("data")
            if not isinstance(data, dict):
                raise invalid()
            tokens, cost, text = data.get("tokens"), data.get("cost"), data.get("text")
            cache = tokens.get("cache") if isinstance(tokens, dict) else None
            if (
                not isinstance(text, str)
                or not text.strip()
                or len(text.encode("utf-8")) > MAX_TEXT
                or type(cost) not in (int, float)
                or not 0 <= cost <= 2**53 - 1
                or not isinstance(cache, dict)
                or not all(
                    type(n) is int and 0 <= n <= 2**53 - 1
                    for n in (
                        tokens.get("input"),
                        tokens.get("output"),
                        tokens.get("reasoning"),
                        cache.get("read"),
                        cache.get("write"),
                    )
                )
            ):
                raise invalid()
            self.timing.input_tokens = tokens["input"]
            self.timing.output_tokens = tokens["output"]
            return text


class FixtureSession(_GenerationSession):
    request_timeout = 3
    turn_timeout = 8

    def __init__(self, spec: str, transport: httpx.MockTransport):
        if type(transport) is not httpx.MockTransport:
            raise ConfigError(BLOCKED)
        super().__init__(spec, "http://127.0.0.1:4096", None, True, transport)

    async def generate(self, jpeg: bytes | Sequence[bytes]) -> str:
        return await self._generate(jpeg, "Name the marker colors in input image order.")

    async def stream(self, jpeg: bytes | Sequence[bytes]):
        """One POST; no implicit retry, resume or duplicate terminal snapshot emission."""
        attachment = self._files(jpeg)
        self.timing = StreamTiming()
        async with _bounded_turn(), self._session() as (client, path, sid):
            client.cookies.clear()
            async with client.stream("GET", "/api/event", headers={"accept": "text/event-stream"}) as resp:
                reader = events(resp)
                try:
                    first = await anext(reader, None)
                    if not first or first["type"] != "server.connected":
                        raise invalid()
                    self.timing.mark_headers()
                    mid = "msg_" + uuid.uuid4().hex
                    queued = (
                        await self._json(
                            client,
                            "POST",
                            path + "/prompt",
                            {
                                "id": mid,
                                "text": "Name the synthetic marker colors in input image order. Reply only with text.",
                                "files": attachment,
                            },
                        )
                    ).get("data")
                    if not isinstance(queued, dict) or (
                        queued.get("id"),
                        queued.get("sessionID"),
                        queued.get("type"),
                    ) != (mid, sid, "user"):
                        raise invalid()
                    turn = Turn(sid, self.model, self.timing)
                    async for event in reader:
                        delta = turn.accept(event)
                        if delta is not None:
                            yield delta
                        if turn.phase == "succeeded":
                            return
                    raise invalid()  # disconnection without terminal confirmation
                finally:
                    await reader.aclose()
