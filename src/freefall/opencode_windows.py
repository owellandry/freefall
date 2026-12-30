"""Windows planning and bounded SendInput qualification. Never reads the user's screen."""

from __future__ import annotations

import asyncio
import io
import sys

from PIL import Image, ImageDraw, ImageFont

from .act.executor import Executor
from .brain.prompt import system_prompt
from .clock import SessionClock
from .commands import Command, LineParser
from .config import ConfigError
from .decide.local import LocalDecider
from .providers.base import Message, ProviderError
from .safety.acting import acting
from .safety.gate import SafetyGate
from .types import DisplayGeometry, Frame

SIZE = (800, 360)
FIELDS = ((50, 110), (50, 220), (460, 110))
VALUES = ("ALPHA", "BETA", "BRAVO")
STEPS = (
    ("Click the first white field in the left window.", "click", 0),
    ("Type the literal text ALPHA into the focused field.", "type", 0),
    ("Press Tab once to focus the next field.", "press", 1),
    ("Type the literal text BETA into the focused field.", "type", 1),
    ("Switch to the right window by clicking its white field.", "click", 2),
    ("Type the literal text BRAVO into the focused field.", "type", 2),
    ("Return to the left window by clicking its first white field.", "click", 0),
)


def scene(values, focus):
    image = Image.new("RGB", SIZE, "#cbd5e1")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=19)
    for left, title in ((0, "Editor"), (410, "Notes")):
        draw.rectangle((left, 0, left + 389, 359), fill="#eef2f6")
        draw.rectangle((left, 0, left + 389, 50), fill="#203556")
        draw.text((left + 20, 13), title, font=font, fill="white")
    for i, (x, y) in enumerate(FIELDS):
        draw.text((x, y - 32), ("Title", "Subtitle", "Note")[i], font=font, fill="#203556")
        draw.rectangle((x, y, x + 289, y + 54), fill="white", outline="blue" if focus == i else "gray", width=3)
        draw.text((x + 12, y + 15), values[i], font=font, fill="black")
    return image


async def plan(provider, frame, instruction):
    messages = [
        Message("system", system_prompt(platform="windows")),
        Message(
            "user",
            f"Windows screenshot {frame.width}x{frame.height}, pixel coordinates. "
            f"{instruction} Return exactly one Freefall command, no explanation or done line.",
        ),
    ]
    parser = LineParser(width=frame.width, height=frame.height)
    commands = []
    async for chunk in provider.stream(messages, images=[frame], max_tokens=600):
        commands.extend(parser.feed(chunk))
    commands.extend(parser.flush())
    if parser.prose or len(commands) != 1 or not isinstance(commands[0], Command):
        raise ProviderError("Expected one complete desktop command", retryable=False)
    return commands[0]


def matches(cmd, verb, index):
    if cmd.verb != verb:
        return False
    if verb == "type":
        return cmd.args["text"] == VALUES[index]
    if verb == "press":
        return cmd.args["keys"] == ["tab"]
    x, y = FIELDS[index]
    return (
        cmd.args["button"] == "left"
        and cmd.args["count"] == 1
        and x + 4 <= cmd.args["x"] < x + 286
        and y + 4 <= cmd.args["y"] < y + 51
    )


async def exercise(provider, desktop):
    clock = SessionClock()
    executor = Executor(desktop, clock, live=desktop.native)
    gate = SafetyGate(LocalDecider(), platform="windows", live=True)
    expected = ["", "", ""]
    focus = None
    try:
        for task, verb, index in STEPS:
            desktop.check(expected, focus)
            buf = io.BytesIO()
            scene(expected, focus).save(buf, "JPEG", quality=92)
            frame = Frame(buf.getvalue(), *SIZE, clock.now(), display=desktop.geometry)
            cmd = await plan(provider, frame, task)
            if not matches(cmd, verb, index):
                return False
            verdict = gate.ordered_verdict(cmd, await gate.assess(cmd, frame, request=task))
            if verdict.action != "allow":
                return False
            desktop.check(expected, focus)
            result = await executor.execute(cmd, frame)
            if result.error:
                return False
            if verb == "type":
                expected[index] = VALUES[index]
            focus = index
            await desktop.settle()
            desktop.check(expected, focus)
        return True
    finally:
        executor.release_all()


class WindowsTestDesktop:
    native = True

    def __init__(self):
        import tkinter as tk
        from PIL import ImageTk
        from .act.windows import WindowsBackend

        self.backend = WindowsBackend()
        self.root = tk.Tk()
        self.stopped = False
        self.entries = []
        self.windows = []
        self.images = []
        self.root.bind_all("<Escape>", self.stop)
        try:
            w, h = SIZE
            if self.root.winfo_screenwidth() < w + 40 or self.root.winfo_screenheight() < h + 80:
                raise ConfigError("The primary display is too small for this check")
            self.geometry = DisplayGeometry(1, 20, 40, w, h, 1)
            background = scene(["", "", ""], None)
            for i, left in enumerate((0, 410)):
                window = tk.Toplevel(self.root) if i else self.root
                self.windows.append(window)
                window.overrideredirect(True)
                window.attributes("-topmost", True)
                window.geometry(f"390x360+{left + 20}+40")
                photo = ImageTk.PhotoImage(background.crop((left, 0, left + 390, h)), master=window)
                self.images.append(photo)
                tk.Label(window, image=photo, borderwidth=0).place(x=0, y=0)
                for x, y in FIELDS:
                    if left <= x < left + 390:
                        entry = tk.Entry(window, font=("Segoe UI", 15))
                        entry.place(x=x - left, y=y, width=290, height=55)
                        self.entries.append(entry)
            self.root.update()
            self.root.focus_force()
            self.root.update()
        except BaseException:
            self.root.destroy()
            raise

    def stop(self, event):
        self.stopped = True

    def check(self, expected, focus):
        self.root.update()
        if self.stopped or [e.get() for e in self.entries] != expected:
            raise ConfigError("Stopped or unexpected Windows field contents")
        if focus is not None and self.root.focus_get() != self.entries[focus]:
            raise ConfigError("Windows focus changed")
        self.focus = focus

    def post(self, event):
        self.root.update()
        if self.stopped:
            raise ConfigError("Stopped")
        if event.kind.startswith("mouse"):
            target = self.root.winfo_containing(int(event.x), int(event.y))
            if target not in self.entries:
                raise ConfigError("Unexpected mouse target")
        elif event.kind != "key_up" and (self.focus is None or self.root.focus_get() != self.entries[self.focus]):
            raise ConfigError("Unexpected keyboard target")
        self.backend.post(event)

    async def settle(self):
        for _ in range(10):
            self.root.update()
            await asyncio.sleep(0.02)


async def windows_test(provider):
    if sys.platform != "win32":
        raise ConfigError("This check needs an interactive Windows desktop")
    with acting():
        desktop = WindowsTestDesktop()
        try:
            operation = asyncio.create_task(exercise(provider, desktop))
            try:
                while not operation.done():
                    desktop.root.update()
                    if desktop.stopped:
                        return False
                    await asyncio.sleep(0.02)
                return operation.result()
            finally:
                operation.cancel()
                await asyncio.gather(operation, return_exceptions=True)
        finally:
            desktop.root.destroy()
