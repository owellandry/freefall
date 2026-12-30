"""Built-in deterministic optical + SSE diagnostic. No network, screenshots or filesystem media."""

from __future__ import annotations

import base64
import io
import json

import httpx
from PIL import Image, ImageDraw

from ..config import parse_opencode_spec
from .base import ProviderError
from .opencode_session import FixtureSession

SPEC = "opencode:fixture/demo-vision"
TOKENS = {"input": 8, "output": 1, "reasoning": 0, "cache": {"read": 0, "write": 0}}


def marker_image(color="blue") -> bytes:
    image = Image.new("RGB", (1600, 900), "white")
    ImageDraw.Draw(image).rectangle((1214, 197, 1254, 237), fill=color)
    out = io.BytesIO()
    image.save(out, "JPEG")
    return out.getvalue()


def read_marker(file) -> str:
    # The fake upstream derives an answer from the received pixels, not the
    # question, filename or model id. Only called on our generated image.
    data = file["uri"].removeprefix("data:image/jpeg;base64,")
    with Image.open(io.BytesIO(base64.b64decode(data, validate=True))) as img:
        if img.format != "JPEG" or img.size != (1600, 900):
            raise AssertionError("invalid synthetic image")
        color = img.getpixel((1234, 217))
    return ("red", "green", "blue")[color.index(max(color))]


class _Stream(httpx.AsyncByteStream):
    def __init__(self, broker):
        self.broker = broker

    async def __aiter__(self):
        serial = 0
        for kind, rec in self.broker.scenario():
            serial += 1
            item = {"type": kind, "id": "evt_" + str(serial), "data": rec}
            if kind != "server.connected":
                item["created"] = serial
                if kind != "session.text.delta":
                    item["durable"] = {"aggregateID": self.broker.sid, "seq": serial, "version": 1}
            yield b"data: " + json.dumps(item, ensure_ascii=False).encode() + b"\r\n\r\n"


class Broker:
    """One in-memory synthetic server shared by the decoder tests and the CLI."""

    def __init__(self):
        self.sid = self.answer = None
        self.model = {"providerID": "fixture", "id": "demo-vision"}

    def scenario(self):
        yield "server.connected", {}
        if self.answer is None:
            raise AssertionError("client consumed model output before prompt acknowledgement")
        session = {"sessionID": self.sid}
        step = {**session, "assistantMessageID": "msg_fixture"}
        part = {**step, "ordinal": 0}
        yield "session.execution.started", session
        yield "session.step.started", {**step, "started": 1, "agent": "freefall-planner", "model": self.model}
        yield "session.text.started", part
        yield "session.text.delta", {**part, "delta": self.answer}
        yield "session.text.ended", {**part, "text": self.answer}
        yield "session.step.ended", {**step, "finish": "stop", "tokens": TOKENS, "cost": 0}
        yield "session.execution.succeeded", session

    def handle(self, request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path
        if (method, path) == ("GET", "/api/info"):
            data = {"version": "2.7.0", "pid": 1, "urls": [], "paths": {"tmp": "/fixture"}}
        elif (method, path) == ("GET", "/api/model"):
            data = {
                "location": {"directory": "/fixture"},
                "data": [
                    {
                        **self.model,
                        "type": "chat",
                        "enabled": True,
                        "modelID": "synthetic/raw",
                        "name": "Synthetic",
                        "variants": [],
                        "time": {"released": 0},
                        "cost": [],
                        "status": "active",
                        "limit": {"context": 1000, "output": 8},
                        "capabilities": {"input": ["text", "image"], "output": ["text"], "tools": False},
                    }
                ],
            }
        elif (method, path) == ("POST", "/api/session") and self.sid is None:
            rec = json.loads(request.content)
            self.sid = rec["id"]
            data = {
                "data": {
                    **{k: rec[k] for k in ("id", "agent", "model", "permissions")},
                    "projectID": "fixture",
                    "tokens": TOKENS,
                    "cost": 0,
                    "time": {"created": 0, "updated": 0},
                    "location": {"directory": "/fixture"},
                }
            }
        elif (method, path) == ("GET", "/api/event") and self.sid:
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=_Stream(self))
        elif self.sid and method == "POST" and path == f"/api/session/{self.sid}/interrupt":
            data = {"interrupted": True}
        elif (
            self.sid
            and method == "POST"
            and path in {f"/api/session/{self.sid}/generate", f"/api/session/{self.sid}/prompt"}
        ):
            rec = json.loads(request.content)
            self.answer = ", ".join(read_marker(f) for f in rec["files"])
            data = (
                {"data": {"text": self.answer, "tokens": TOKENS, "cost": 0}}
                if path.endswith("/generate")
                else {
                    "data": {
                        "sessionID": self.sid,
                        "id": rec["id"],
                        "type": "user",
                        "time": {"created": 1},
                        "delivery": "steer",
                        "payload": {"text": rec["text"]},
                    }
                }
            )
        elif self.sid and (method, path) == ("DELETE", "/api/session/" + self.sid):
            self.sid = self.answer = None
            return httpx.Response(204)
        else:
            return httpx.Response(404)
        return httpx.Response(200, json=data)


async def run_fixture(spec: str) -> None:
    parse_opencode_spec(spec)
    broker = Broker()
    wire = FixtureSession(spec, httpx.MockTransport(broker.handle))
    if await wire.generate([marker_image("red"), marker_image("blue")]) != "red, blue":
        raise ProviderError("OpenCode: synthetic image contract failed")
    output = [str(d) async for d in wire.stream(marker_image("blue"))]
    if "".join(output) != "blue" or broker.sid is not None or wire.timing.done_at is None:
        raise ProviderError("OpenCode: synthetic stream contract failed")
