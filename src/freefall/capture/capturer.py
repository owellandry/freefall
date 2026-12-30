"""Continuous change-gated capture loop on a background thread."""

from __future__ import annotations

import threading
import time
from typing import Callable

from PIL import Image

from ..clock import SessionClock
from ..types import DisplayGeometry, Frame
from .gate import ChangeGate, encode_jpeg
from .ring import FrameRing


class Capturer:
    """Grabs the chosen display at up to `fps`, keeps changed (or heartbeat)
    frames, encodes them to JPEG and pushes them into a FrameRing."""

    def __init__(
        self,
        backend,
        display: DisplayGeometry,
        clock: SessionClock,
        ring: FrameRing | None = None,
        *,
        fps: float = 4.0,
        max_edge: int = 1280,
        jpeg_quality: int = 70,
        gate: ChangeGate | None = None,
        on_frame: Callable[[Frame], None] | None = None,
        on_capture_lost: Callable[[], None] | None = None,
    ):
        self.backend = backend
        self.display = display
        self.clock = clock
        self.ring = ring or FrameRing()
        self.fps = fps
        self.max_edge = max_edge
        self.jpeg_quality = jpeg_quality
        self.gate = gate or ChangeGate()
        self.on_frame = on_frame
        self.on_capture_lost = on_capture_lost
        self._lock = threading.Lock()  # lifecycle and final publication; never held across grab/encode/callback
        self._stop = threading.Event()
        self._active = False
        self._thread: threading.Thread | None = None
        self.stats = {"grabs": 0, "kept": 0, "errors": 0, "grab_ms": 0.0, "encode_ms": 0.0}
        self.last_error: str | None = None

    def capture_once(self) -> Frame | None:
        with self._lock:
            if self._stop.is_set() or self._active:
                return None
            stop = self._stop
            self._active = True
        try:
            return self._capture(stop)
        finally:
            with self._lock:
                self._active = False

    def _capture(self, stop: threading.Event) -> Frame | None:
        t = self.clock.now()
        t0 = time.monotonic()
        img: Image.Image = self.backend.grab(self.display, self.max_edge)
        if stop.is_set():
            return None
        t1 = time.monotonic()
        self.stats["grabs"] += 1
        self.stats["grab_ms"] = round((t1 - t0) * 1000, 1)
        keep, changed, score = self.gate.check(img, t)
        if not keep:
            # The screen still matches the newest kept frame: record that so the
            # observation clock measures real staleness, not gate hold time.
            with self._lock:
                if not stop.is_set() and (newest := self.ring.newest()) is not None:
                    newest.meta["verified_t"] = t
            return None
        jpeg = encode_jpeg(img, self.jpeg_quality)
        self.stats["encode_ms"] = round((time.monotonic() - t1) * 1000, 1)
        frame = Frame(
            jpeg=jpeg,
            width=img.width,
            height=img.height,
            t=t,
            display=self.display,
            changed=changed,
            diff=round(score, 2),
            meta={"grab_ms": self.stats["grab_ms"], "encode_ms": self.stats["encode_ms"], "backend": self.backend.name},
        )
        rect = getattr(self.gate, "rect", None)
        if rect is not None:
            # Where it changed ([] for a heartbeat), as the Mac client reports
            # it: the loop's caret, churn and small-change checks read it.
            frame.meta["changed_rect"] = list(rect)
        with self._lock:
            if stop.is_set():
                return None
            self.stats["kept"] += 1
            self.ring.push(frame)
        # Reserved in this active capture. stop() reports pending while
        # callbacks drain; they can themselves request a stop without a deadlock.
        if self.on_frame:
            self.on_frame(frame)
        return frame

    def _run(self, stop: threading.Event) -> None:
        period = 1.0 / max(self.fps, 0.1)
        while not stop.is_set():
            start = time.monotonic()
            try:
                self.capture_once()
            except Exception as exc:
                self.stats["errors"] += 1
                self.last_error = str(exc)
                # Before the first frame there is no stale observation to act on.
                if self.on_capture_lost is not None and not stop.is_set() and self.ring.newest() is not None:
                    self.on_capture_lost()
                    break
            elapsed = time.monotonic() - start
            stop.wait(max(0.0, period - elapsed))

    def start(self) -> "Capturer":
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                if self._stop.is_set():
                    raise RuntimeError("capture is still stopping")
                return self
            if self._active:
                raise RuntimeError("a capture is still in progress")
            if self._stop.is_set() or self._thread is not None:
                # A cancelled encode may have updated its change gate without
                # ever publishing; never inherit that baseline or cancel event.
                self.gate.reset()
                self._stop = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(self._stop,), name="freefall-capture", daemon=True)
            self._thread.start()
        return self

    def stop(self, timeout: float = 2.0) -> bool:
        """Cancel immediately; False means a grab or already-started callback is draining."""
        with self._lock:
            self._stop.set()
            worker = self._thread
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout)
        with self._lock:
            if worker is not None and worker.is_alive():
                return False
            if self._thread is worker:
                self._thread = None
            return not self._active
