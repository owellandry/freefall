"""Synthetic grab/encode barriers. No display, event tap or native session."""

import threading
from types import SimpleNamespace

import pytest
from PIL import Image

from freefall.capture import capturer as mod
from freefall.clock import SessionClock


@pytest.mark.parametrize("when", ["grab", "encode", "unchanged"])
def test_stop_pending_discards_old_generation_and_keeps_thread(monkeypatch, when):
    blocked, release = threading.Event(), threading.Event()
    recorded, emitted = [], threading.Event()
    img = Image.new("RGB", (32, 32))

    def block(result):
        blocked.set()
        assert release.wait(5)
        return result

    def emit(frame):
        recorded.append(frame)
        emitted.set()

    backend = SimpleNamespace(name="fixture", grab=lambda *_: img)
    cap = mod.Capturer(backend, None, SessionClock(), on_frame=emit)
    baseline = cap.capture_once() if when == "unchanged" else None
    emitted.clear()
    if when == "grab":
        backend.grab = lambda *_: block(img)
    elif when == "encode":
        monkeypatch.setattr(mod, "encode_jpeg", lambda *_: block(b"fixture"))
    else:
        check = cap.gate.check
        monkeypatch.setattr(cap.gate, "check", lambda *a: block(check(*a)))
    cap.start()
    worker = cap._thread
    try:
        assert blocked.wait(3)
        assert not cap.stop(timeout=0.01)
        assert cap._thread is worker
        with pytest.raises(RuntimeError, match="stopping"):
            cap.start()
    finally:
        release.set()
        worker.join(3)
    assert cap.stop(0) and cap.stop(0)
    assert cap.ring.seq == len(recorded) == int(baseline is not None)
    if baseline:
        assert "verified_t" not in baseline.meta
    # Same pixels as the cancelled encode, now observed in a new generation.
    cap.start()
    try:
        assert emitted.wait(3)
        assert cap.ring.newest().changed
    finally:
        assert cap.stop()


def test_callback_can_request_stop_without_deadlock():
    called = threading.Event()
    backend = SimpleNamespace(name="fixture", grab=lambda *_: Image.new("RGB", (32, 32)))
    cap = mod.Capturer(backend, None, SessionClock())
    outcomes = []

    def callback(frame):
        outcomes.append(cap.stop())
        called.set()

    cap.on_frame = callback
    cap.start()
    assert called.wait(2)
    assert cap.stop() and outcomes == [False]
    assert cap.ring.seq == 1
