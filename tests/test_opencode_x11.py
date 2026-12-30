"""Explicit integration test on an empty, disposable X server only."""

import asyncio
import io
import os

import pytest
from PIL import Image

from freefall.opencode_x11 import evaluate_x11
from freefall.providers.opencode_text import DEFAULT_GO
from freefall.providers.opencode_vision import GoPlanner


@pytest.mark.skipif(os.getenv("FREEFALL_TEST_X11") != "1", reason="requires dedicated empty X11")
def test_x11_click(monkeypatch):
    class OpticalPlanner(GoPlanner):
        async def _plan(self, messages, frame, limit):
            with Image.open(io.BytesIO(frame.jpeg)) as image:
                a, b, c, d = image.getchannel("R").point(lambda n: 255 if n < 50 else 0).getbbox()
            self.timing.output_tokens = 5
            return f"click {(a + c) // 2} {(b + d) // 2}"

    monkeypatch.setenv("OPENCODE_GO_API_KEY", "fixture")
    assert asyncio.run(evaluate_x11(OpticalPlanner(DEFAULT_GO, "go")))
