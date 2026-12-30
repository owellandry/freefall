import asyncio
import base64
import io
import json
import os
import unittest
from unittest.mock import patch

import httpx
from PIL import Image

from freefall.cli import build_parser
from freefall.config import Config, ConfigError
from freefall.opencode_desktop import evaluate
from freefall.providers.base import Provider, ProviderError
from freefall.providers.opencode_fixture import SPEC, TOKENS, Broker
from freefall.providers.opencode_text import GO
from freefall.providers.opencode_vision import GoPlanner, ServerPlanner
from freefall.safety.egress import OpenCodeNotQualified, require_qualified_routes
from freefall.types import Frame, Message

ORIGIN = "https://127.0.0.1:4096"
KIMI = "opencode-go:kimi-k3"


def click(uri):
    with Image.open(io.BytesIO(base64.b64decode(uri.split(",")[1]))) as image:
        left, top, right, bottom = image.getchannel("R").point(lambda n: 255 if n < 50 else 0).getbbox()
    return f"click {(left + right) // 2} {(top + bottom) // 2}"


def reply(text):
    return {
        "model": "kimi-k3",
        "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 20, "completion_tokens": 5},
    }


def server(handle):
    binding = (ORIGIN, httpx.BasicAuth("opencode", "synthetic"), True)
    with patch("freefall.providers.opencode_vision._connection", return_value=binding):
        return ServerPlanner(SPEC, Config(), ORIGIN, transport=httpx.MockTransport(handle))


@patch.dict(os.environ, {"OPENCODE_GO_API_KEY": "synthetic"}, clear=True)
class VisualTests(unittest.IsolatedAsyncioTestCase):
    async def test_server_brain_gate_executor(self):
        broker = Broker()
        paths = []

        def handle(req):
            paths.append(req.url.path)
            self.assertTrue(req.headers["authorization"].startswith("Basic "))
            if req.url.path.endswith("/generate"):
                body = json.loads(req.content)
                self.assertIn("blue square", body["prompt"])
                text = click(body["files"][0]["uri"])
                return httpx.Response(200, json={"data": {"text": text, "tokens": TOKENS, "cost": 0}})
            return broker.handle(req)

        planner = server(handle)
        self.assertIsInstance(planner, Provider)
        self.assertTrue(await evaluate(planner))
        self.assertIsNone(broker.sid)
        self.assertEqual(len(paths), 5)
        self.assertTrue(paths[3].endswith("/generate"))

    async def test_go_brain_gate_executor(self):
        def handle(req):
            self.assertEqual(str(req.url), GO)
            self.assertEqual(req.headers["authorization"], "Bearer synthetic")
            body = json.loads(req.content)
            self.assertNotIn("tools", body)
            self.assertEqual(body["max_tokens"], 600)
            system, user = body["messages"]
            self.assertEqual(system["role"], "system")
            self.assertIn("blue square", user["content"][0]["text"])
            return httpx.Response(200, json=reply(click(user["content"][1]["image_url"]["url"])))

        planner = GoPlanner(KIMI, "go", transport=httpx.MockTransport(handle))
        self.assertIsInstance(planner, Provider)
        self.assertTrue(await evaluate(planner))

    async def test_server_cancellation_cleans_up(self):
        broker = Broker()

        async def handle(req):
            if req.url.path.endswith("/generate"):
                raise asyncio.CancelledError
            return broker.handle(req)

        with self.assertRaises(asyncio.CancelledError):
            await self.plan(server(handle))
        self.assertIsNone(broker.sid)

    async def plan(self, planner):
        messages = [Message("system", "rules"), Message("user", "task")]
        frame = Frame(b"\xff\xd8abc\xff\xd9", 1, 1, 0)
        async for _ in planner.stream(messages, images=[frame]):
            self.fail("partial command escaped")

    async def test_go_rejects_bad_replies_before_dispatch(self):
        for failure in ("tool", "limit", "wrong model", "redirect", "truncated", "network"):

            def handle(req, failure=failure):
                data = reply("click 1 1")
                if failure == "tool":
                    data["choices"][0]["message"]["tool_calls"] = [{}]
                elif failure == "limit":
                    data["usage"]["completion_tokens"] = 9999
                elif failure == "wrong model":
                    data["model"] = "other"
                elif failure == "redirect":
                    return httpx.Response(307, headers={"location": "https://example.org"})
                elif failure == "network":
                    raise httpx.ReadError("interrupted")
                else:
                    data["choices"][0]["finish_reason"] = "length"
                return httpx.Response(200, json=data)

            with self.subTest(failure=failure), self.assertRaises(ProviderError):
                await self.plan(GoPlanner(KIMI, "go", transport=httpx.MockTransport(handle)))

    async def test_go_default_and_override(self):
        parser = build_parser()
        argv = ["opencode", "--send-to", "go", "--visual-test"]
        self.assertEqual(parser.parse_args(argv).model, "opencode-go:deepseek-v4.1-flash")
        selected = "opencode-go:another-model-1.2"
        self.assertEqual(parser.parse_args(argv + ["--model", selected]).model, selected)

        def handle(req):
            body = json.loads(req.content)
            plan = reply(click(body["messages"][1]["content"][1]["image_url"]["url"]))
            plan["model"] = body["model"]
            return httpx.Response(200, json=plan)

        for spec in (parser.parse_args(argv).model, selected):
            planner = GoPlanner(spec, "go", transport=httpx.MockTransport(handle))
            self.assertTrue(await evaluate(planner))

    def test_invalid_models(self):
        for spec in ("opencode-go:", "opencode-go:wrong id", "opencode-go:../model", "other:kimi-k3"):
            with self.assertRaises(ConfigError):
                GoPlanner(spec, "go")

    def test_no_live_or_implicit_destination(self):
        for route in (SPEC, KIMI, "structured:" + KIMI, "split:local|" + KIMI):
            with self.assertRaises(OpenCodeNotQualified):
                require_qualified_routes(route)
        with self.assertRaises(ConfigError):
            GoPlanner(KIMI, ORIGIN)
        with self.assertRaises(ConfigError):
            ServerPlanner(SPEC, Config(), "go")
