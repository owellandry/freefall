"""Check the synthetic client's requests/responses against a locally supplied upstream V2 schema.

Usage: PYTHONPATH=src python scripts/check_opencode_contract.py /path/to/v2.7.0/openapi.json
Does not fetch a specification, launch OpenCode, open a socket or contact an inference provider.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
from pathlib import Path

import httpx
from jsonschema import Draft202012Validator

from freefall.providers.opencode_fixture import SPEC, Broker, marker_image
from freefall.providers.opencode_session import FixtureSession

DIGEST = "49f93571eb6bb5e4974926a0f9b25da4c1150d37c61c6bbd03a820409abcc7b6"


async def check(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Supply the unmodified v2.7.0 packages/protocol/openapi.json")
    document = json.loads(raw)
    components = document["components"]
    broker = Broker()
    exchanges = event_count = 0

    def validate(value, schema):
        Draft202012Validator({"components": components, **schema}).validate(value)

    class Wire(httpx.AsyncByteStream):
        def __init__(self, upstream):
            self.upstream = upstream

        async def __aiter__(self):
            nonlocal event_count
            async for packet in self.upstream:
                item = json.loads(packet.removeprefix(b"data: "))
                name = "V2Event.server.connected" if item["type"] == "server.connected" else item["type"]
                validate(item, {"$ref": "#/components/schemas/" + name})
                event_count += 1
                yield packet

    def handle(request):
        nonlocal exchanges
        route = re.sub(r"/ses_[0-9a-f]+(?=/|$)", "/{sessionID}", request.url.path)
        op = document["paths"][route][request.method.lower()]
        if "requestBody" in op:
            validate(json.loads(request.content), op["requestBody"]["content"]["application/json"]["schema"])
        elif request.content:
            raise ValueError("unexpected body")
        response = broker.handle(request)
        if route == "/api/event":
            response.stream = Wire(response.stream)
        else:
            declared = op["responses"][str(response.status_code)]
            if response.status_code != 204:
                validate(response.json(), declared["content"]["application/json"]["schema"])
        exchanges += 1
        return response

    client = FixtureSession(SPEC, httpx.MockTransport(handle))
    img = marker_image()
    if await client.generate([img, img]) != "blue, blue" or [d async for d in client.stream(img)] != ["blue"]:
        raise ValueError("fixture mismatch")
    return exchanges, event_count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schema", type=Path)
    requests, events = asyncio.run(check(parser.parse_args().schema))
    print(f"OpenCode 2.7.0: {requests} synthetic HTTP exchanges and {events} SSE events match the pinned contract.")
