"""A closed visual test: generated screen, real planner loop, in-memory input events."""

from __future__ import annotations

import io
import secrets

from PIL import Image, ImageDraw

from .act.executor import Executor
from .brain import Brain, BrainConfig
from .capture.ring import FrameRing
from .clock import SessionClock
from .decide.local import LocalDecider
from .safety.gate import SafetyGate
from .types import DisplayGeometry, Frame


class _Desktop:
    def __init__(self):
        self.events = []

    def post(self, event):
        self.events.append(event)


async def evaluate(provider):
    clock = SessionClock()
    ring = FrameRing()
    desktop = _Desktop()
    x, y = 80 + secrets.randbelow(640), 80 + secrets.randbelow(320)
    image = Image.new("RGB", (800, 480), "white")
    ImageDraw.Draw(image).rectangle((x - 32, y - 32, x + 32, y + 32), fill="blue")
    jpeg = io.BytesIO()
    image.save(jpeg, "JPEG")
    display = DisplayGeometry(1, -400, 0, 400, 240, 2)
    ring.push(Frame(jpeg.getvalue(), 800, 480, clock.now(), display=display))
    decider = LocalDecider()
    executor = Executor(desktop, clock, live=False)
    brain = Brain(
        provider=provider,
        decider=decider,
        gate=SafetyGate(decider),
        ring=ring,
        executor=executor,
        clock=clock,
        printer=lambda line: None,
        config=BrainConfig(max_turns=1, dry_run=True, verify_done=False, early_done_threshold=None),
    )
    result = await brain.run("Click the center of the blue square once. Return only one click command.")
    clicks = [event for event in desktop.events if event.kind != "mouse_move"]
    if result.status in {"error", "stopped", "timeout"} or [e.kind for e in clicks] != ["mouse_down", "mouse_up"]:
        return False
    return all(e.button == "left" and abs((e.x + 400) * 2 - x) <= 32 and abs(e.y * 2 - y) <= 32 for e in clicks)
