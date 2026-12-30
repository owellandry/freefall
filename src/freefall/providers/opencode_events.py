"""Bounded, single-turn V2 event decoder. Volatile SSE: EOF is not success."""

from __future__ import annotations

import hashlib
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from .base import Delta, ProviderError, StreamTiming

MAX_EVENTS = 2048
MAX_FRAME = 96 * 1024
MAX_STREAM = 2 * 1024 * 1024
MAX_TEXT = 32 * 1024


def invalid() -> ProviderError:
    # No exceptions containing upstream body, locations, ids, prompts or headers.
    exc = ProviderError("OpenCode: interrupted or invalid V2 turn; not resubmitted")
    exc.retryable = False  # even an HTTP/network error in the cause chain is not safe to retry
    return exc


async def events(response: httpx.Response) -> AsyncIterator[dict[str, Any]]:
    if response.status_code != 200 or response.headers.get("content-type", "").split(";")[0] != "text/event-stream":
        raise invalid()
    if response.headers.get("content-encoding", "identity") != "identity":
        raise invalid()
    buffer = bytearray()
    payload: list[bytes] = []
    kind = ""
    total = size = count = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > MAX_STREAM:
            raise invalid()
        buffer.extend(chunk)
        while (end := buffer.find(b"\n")) != -1:
            line = bytes(buffer[:end]).removesuffix(b"\r")
            del buffer[: end + 1]
            size += end + 1
            if size > MAX_FRAME:
                raise invalid()
            if not line:
                if payload:
                    try:
                        item = json.loads(b"\n".join(payload))
                    except (ValueError, RecursionError):
                        raise invalid() from None
                    count += 1
                    if (
                        count > MAX_EVENTS
                        or not isinstance(item, dict)
                        or not isinstance(item.get("data"), dict)
                        or not isinstance(item.get("type"), str)
                        or not isinstance(item.get("id"), str)
                        or not item["id"].startswith("evt_")
                        or len(item["id"]) > 256
                        or kind not in ("", "message", item["type"])
                    ):
                        raise invalid()
                    yield item
                kind, size, payload = "", 0, []
            elif line.startswith(b"data:"):
                payload.append(line[5:].removeprefix(b" "))
            elif line.startswith(b"event:"):
                try:
                    kind = line[6:].strip().decode("ascii")
                except UnicodeError:
                    raise invalid() from None
        if len(buffer) + size > MAX_FRAME:
            raise invalid()
    if buffer or payload:
        raise invalid()


class Turn:
    """One fresh session, one acknowledged user message, one assistant step and terminal outcome."""

    def __init__(self, sid: str, model: dict[str, str], timing: StreamTiming):
        self.sid, self.model, self.timing = sid, model, timing
        self.ids: dict[str, bytes] = {}
        self.phase = "queued"
        self.message: str | None = None
        self.part: int | None = None
        self.last_part = -1
        self.offset = self.text_bytes = 0
        self.part_text: list[str] = []

    def accept(self, event: dict[str, Any]) -> Delta | None:
        kind, rec, event_id = event["type"], event["data"], event["id"]
        if kind in {"server.connected", "server.heartbeat"} or rec.get("sessionID") != self.sid:
            return None
        # Identical redelivery is harmless; conflicting reuse (including a
        # tool/failure under an already seen id) cannot be discarded as replay.
        digest = hashlib.sha256(json.dumps([kind, rec], sort_keys=True).encode()).digest()
        if event_id in self.ids:
            if self.ids[event_id] != digest:
                raise invalid()
            return None
        self.ids[event_id] = digest
        if len(self.ids) > MAX_EVENTS:
            raise invalid()
        if kind == "session.execution.started":
            if self.phase != "queued":
                raise invalid()
            self.phase = "running"
        elif kind == "session.step.started":
            if self.phase != "running" or rec.get("model") != self.model or rec.get("agent") != "freefall-planner":
                raise invalid()
            msg = rec.get("assistantMessageID")
            if not isinstance(msg, str) or not msg.startswith("msg_") or len(msg) > 256:
                raise invalid()
            self.message, self.phase = msg, "step"
        elif kind.startswith("session.text."):
            ord_ = rec.get("ordinal")
            if self.phase != "step" or rec.get("assistantMessageID") != self.message or type(ord_) is not int:
                raise invalid()
            if kind == "session.text.started":
                if self.part is not None or ord_ <= self.last_part:
                    raise invalid()
                self.part = self.last_part = ord_
                self.part_text = []
            elif self.part is None or self.part != ord_:
                raise invalid()
            elif kind == "session.text.delta":
                text = rec.get("delta")
                if not isinstance(text, str):
                    raise invalid()
                if text:
                    try:
                        self.text_bytes += len(text.encode("utf-8"))
                    except UnicodeError:
                        raise invalid() from None
                    if self.text_bytes > MAX_TEXT:
                        raise invalid()
                    self.part_text.append(text)
                    result = Delta(text, self.offset)
                    self.offset += len(text)
                    self.timing.mark_token()
                    return result
            elif kind == "session.text.ended" and rec.get("text") == "".join(self.part_text):
                self.part = None
                self.part_text = []
            else:
                raise invalid()
        elif kind == "session.step.ended":
            if (
                self.phase != "step"
                or rec.get("assistantMessageID") != self.message
                or self.part is not None
                or not self.offset
                or rec.get("finish") not in ("stop", "length")
            ):
                raise invalid()
            self.timing.truncated = rec["finish"] == "length"
            tokens = rec.get("tokens")
            if isinstance(tokens, dict):
                for key, attr in (("input", "input_tokens"), ("output", "output_tokens")):
                    n = tokens.get(key)
                    if type(n) is int and 0 <= n <= 2**53 - 1:
                        setattr(self.timing, attr, n)
            # OpenCode estimates cost from the model's catalog; not provider billing.
            self.phase = "finished"
        elif kind == "session.execution.succeeded":
            if self.phase != "finished":
                raise invalid()
            self.timing.mark_done()
            self.phase = "succeeded"
        elif kind.startswith(("session.reasoning.", "session.inbox.")) or kind in {
            "session.step.first-token",
            "session.step.streamed",
            "session.updated",
        }:
            pass  # never send internal reasoning, inbox text or model metadata to the brain
        else:
            raise invalid()  # includes tools, permission requests, interruption and unknown transitions
        return None
