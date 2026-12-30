import json
import os
import unittest
from unittest.mock import patch

import httpx

from freefall.config import Config, ConfigError
from freefall.providers.base import ProviderError
from freefall.providers.opencode_fixture import Broker
from freefall.providers.opencode_text import GO, ask

ORIGIN = "https://127.0.0.1:4096"
LOCAL = "opencode:fixture/demo-vision"


@patch.dict(os.environ, {"OPENCODE_GO_API_KEY": "synthetic-go"}, clear=True)
class TextRoutes(unittest.TestCase):
    def test_go(self):
        def handle(req):
            self.assertEqual(str(req.url), GO)
            self.assertEqual(req.headers["authorization"], "Bearer synthetic-go")
            self.assertTrue(req.headers["x-opencode-session"])
            self.assertTrue(req.headers["user-agent"].startswith("Freefall/"))
            self.assertEqual(json.loads(req.content)["model"], "kimi-k3")
            choice = {"finish_reason": "stop", "message": {"content": "ok"}}
            return httpx.Response(200, json={"choices": [choice]})

        self.assertEqual(ask("opencode-go:kimi-k3", "test", "go", Config(), transport=httpx.MockTransport(handle)), "ok")

    def test_server(self):
        broker = Broker()
        paths = []

        def handle(req):
            paths.append(req.url.path)
            self.assertTrue(req.headers["authorization"].startswith("Basic "))
            self.assertNotIn("x-opencode-session", req.headers)
            if req.method == "POST":
                self.assertEqual(json.loads(req.content), {"model": broker.model, "prompt": "test"})
                return httpx.Response(200, json={"data": {"text": "ok"}})
            return broker.handle(req)

        binding = (ORIGIN, httpx.BasicAuth("opencode", "fixture"), True)
        with patch("freefall.providers.opencode_text._connection", return_value=binding):
            self.assertEqual(ask(LOCAL, "test", ORIGIN, Config(), transport=httpx.MockTransport(handle)), "ok")
        self.assertEqual(paths, ["/api/info", "/api/model", "/api/experimental/generate/text"])

    def test_wrong_destination(self):
        for spec, target in [(LOCAL, "go"), ("opencode-go:m", ORIGIN)]:
            with self.assertRaises(ConfigError):
                ask(spec, "test", target, Config(), transport=httpx.MockTransport(self.fail))

    def test_no_retry_or_redirect(self):
        calls = []

        def handle(req):
            calls.append(req.url)
            return httpx.Response(307, headers={"location": "https://example.org/"})

        with self.assertRaises(ProviderError):
            ask("opencode-go:m", "test", "go", Config(), transport=httpx.MockTransport(handle))
        self.assertEqual(calls, [httpx.URL(GO)])
