"""Linux XTEST integration check. Only the dedicated test window is captured."""

import io
import secrets

from PIL import Image

from .act.executor import Executor
from .brain import Brain, BrainConfig
from .capture.ring import FrameRing
from .clock import SessionClock
from .config import ConfigError
from .decide.local import LocalDecider
from .safety.gate import SafetyGate
from .types import Frame


async def evaluate_x11(provider):
    try:
        from Xlib import X, display, error
        from Xlib.ext import xtest
    except ImportError:
        raise ConfigError("Install python-xlib for the dedicated X11 test") from None

    try:
        d = display.Display()
    except error.DisplayError:
        raise ConfigError("Cannot connect to the dedicated X11 display") from None
    try:
        root = d.screen().root
        if not d.has_extension("XTEST") or root.query_tree().children or d.screen().root_depth != 24:
            raise ConfigError("Use an empty, dedicated 24-bit X11 display with XTEST")
        window = root.create_window(
            0,
            0,
            800,
            480,
            0,
            24,
            X.InputOutput,
            X.CopyFromParent,
            background_pixel=0xFFFFFF,
            override_redirect=True,
            event_mask=X.ButtonPressMask | X.ButtonReleaseMask,
        )
        window.map()
        x, y = 100 + secrets.randbelow(600), 100 + secrets.randbelow(280)
        window.fill_rectangle(window.create_gc(foreground=0x0000FF), x - 40, y - 40, 80, 80)
        d.sync()

        def capture():
            raw = window.get_image(0, 0, 800, 480, X.ZPixmap, 0xFFFFFF)
            return Image.frombytes("RGB", (800, 480), raw.data, "raw", "BGRX")

        initial = capture()
        jpeg = io.BytesIO()
        initial.save(jpeg, "JPEG")
        clock = SessionClock()
        ring = FrameRing()
        ring.push(Frame(jpeg.getvalue(), 800, 480, clock.now()))

        class Input:
            complete = False
            pressed = None

            def post(self, event):
                if self.complete or event.button != "left":
                    raise ValueError("Only one left click permitted")
                if event.kind == "mouse_move":
                    return
                if event.kind == "mouse_down":
                    self.pressed = (event.x, event.y)
                    return
                if event.kind != "mouse_up" or self.pressed != (event.x, event.y):
                    raise ValueError("Expected a paired click")
                px, py = int(event.x), int(event.y)
                if not (0 <= px < 800 and 0 <= py < 480):
                    raise ValueError("Outside test window")
                d.grab_server()
                try:
                    if root.query_tree().children != [window] or capture().tobytes() != initial.tobytes():
                        raise ValueError("Test window changed")
                    xtest.fake_input(d, X.MotionNotify, x=px, y=py)
                    if root.query_pointer().child != window:
                        raise ValueError("Unexpected pointer target")
                    xtest.fake_input(d, X.ButtonPress, 1)
                    xtest.fake_input(d, X.ButtonRelease, 1)
                    d.sync()
                    self.complete = True
                finally:
                    d.ungrab_server()
                    d.flush()

        backend = Input()
        decider = LocalDecider()
        brain = Brain(
            provider=provider,
            decider=decider,
            gate=SafetyGate(decider, live=True),
            ring=ring,
            executor=Executor(backend, clock, live=True),
            clock=clock,
            printer=lambda line: None,
            config=BrainConfig(
                max_turns=1,
                dry_run=False,
                verify_done=False,
                early_done_threshold=None,
                replan_check=False,
                app_response_timeout_s=0.1,
            ),
        )
        result = await brain.run("Click the center of the blue square once. Return only one click command.")
        if not backend.complete or result.status in {"error", "stopped", "timeout"}:
            return False
        events = [d.next_event() for _ in range(d.pending_events())]
        if [e.type for e in events] != [X.ButtonPress, X.ButtonRelease]:
            return False
        if not all(
            e.window == window and e.detail == 1 and abs(e.event_x - x) < 40 and abs(e.event_y - y) < 40 for e in events
        ):
            return False
        window.fill_rectangle(window.create_gc(foreground=0x00FF00), x - 40, y - 40, 80, 80)
        return capture().getpixel((x, y)) == (0, 255, 0)
    finally:
        d.close()
