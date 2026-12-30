import asyncio
import os
import sys

import pytest

from freefall.opencode_windows import FIELDS, exercise, windows_test
from freefall.providers.base import ProviderError

PLAN = ["click 195 140", 'type "ALPHA"', "press tab", 'type "BETA"', "click 607 136", 'type "BRAVO"', "click 195 136"]


class Script:
    def __init__(self, commands):
        self.commands = iter(commands)

    async def stream(self, messages, *, images, max_tokens):
        assert images[0].width == 800
        yield next(self.commands)


class Desktop:
    native = False
    geometry = None

    def __init__(self):
        self.values = ["", "", ""]
        self.focus = None
        self.events = []

    def post(self, event):
        self.events.append(event)
        if event.kind == "mouse_up":
            self.focus = next(i for i, (x, y) in enumerate(FIELDS) if x <= event.x < x + 290 and y <= event.y < y + 55)
        if event.kind == "unicode":
            self.values[self.focus] += event.text
        if event.kind == "key_down" and event.key == "tab":
            self.focus += 1

    async def settle(self):
        pass

    def check(self, expected, focus):
        assert self.values == expected and self.focus == focus


def test_windows_sequence():
    assert asyncio.run(exercise(Script(PLAN), Desktop()))


@pytest.mark.parametrize("command", ["press win+r", "click 500 120", "double 190 137", "type secret"])
def test_wrong_action(command):
    d = Desktop()
    assert not asyncio.run(exercise(Script([command]), d))
    assert not d.events


def test_no_partial_plan():
    d = Desktop()
    with pytest.raises(ProviderError):
        asyncio.run(exercise(Script(["click 195 140\npress win+r"]), d))
    assert not d.events


@pytest.mark.skipif(
    sys.platform != "win32" or os.getenv("FREEFALL_WINDOWS_INPUT_TEST") != "1", reason="dedicated Windows desktop"
)
def test_native_windows():
    assert asyncio.run(windows_test(Script(PLAN)))
