"""Exercise microphone callback backpressure entirely in memory; no microphone is opened."""

import asyncio
import sys
import threading
from types import SimpleNamespace

import pytest

from freefall.audio import sources


def test_buffer_preserves_order_and_coalesces_wakes_even_in_a_burst(monkeypatch):
    async def go():
        loop = asyncio.get_running_loop()
        buf = sources._MicBuffer(16_000, loop)
        task = asyncio.create_task(buf.get())
        await asyncio.sleep(0)
        calls = []
        real = loop.call_soon_threadsafe
        monkeypatch.setattr(loop, "call_soon_threadsafe", lambda cb: calls.append(1) or real(cb))

        def produce():
            for i in range(60):
                buf.put(i.to_bytes(2, "little") * 480)

        worker = threading.Thread(target=produce)
        worker.start()
        worker.join(2)
        chunks = [await task] + [await buf.get() for _ in range(59)]
        assert calls == [1] and [int.from_bytes(c[:2], "little") for c in chunks] == list(range(60))
        assert buf._size == 0
        buf.close()

    asyncio.run(go())


def test_variable_sized_chunks_are_bounded_by_samples_not_object_count(monkeypatch):
    async def go():
        loop = asyncio.get_running_loop()
        buf = sources._MicBuffer(16_000, loop)
        waiting = asyncio.create_task(buf.get())
        await asyncio.sleep(0)
        calls = []
        real = loop.call_soon_threadsafe
        monkeypatch.setattr(loop, "call_soon_threadsafe", lambda cb: calls.append(1) or real(cb))
        for i in range(400):
            buf.put(bytes(960 if i % 2 else 320))
            assert buf._size <= 16_000 * 2 * sources.MIC_BACKLOG_S
        assert buf._lost and not buf._queue and calls == [1]
        with pytest.raises(sources.MicrophoneDiscontinuity, match="repeat"):
            await waiting
        buf.close()
        buf.put(bytes(320))
        assert not buf._queue and calls == [1]

    asyncio.run(go())


def test_cli_reports_recoverable_discontinuity_and_closes_stream(monkeypatch):
    from freefall.cli import _voice_start

    opened = []

    class Burst:
        def __init__(self, callback, **kwargs):
            self.cb = callback
            self.closed = False
            opened.append(self)

        def __enter__(self):
            for _ in range(400):
                self.cb(bytes(960), 480, None, None)
            return self

        def __exit__(self, *args):
            self.closed = True

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(RawInputStream=Burst))

    async def go():
        brain = SimpleNamespace()
        with pytest.raises(sources.MicrophoneDiscontinuity, match="restart listening"):
            await asyncio.wait_for(
                _voice_start(
                    SimpleNamespace(voice_file=None),
                    SimpleNamespace(stt="fake:fixture", partial_every_s=1),
                    None,
                    brain,
                    lambda _: None,
                ),
                2,
            )
        await brain._voice_task
        assert len(opened) == 1 and opened[0].closed

    asyncio.run(go())


def test_cancelling_a_silent_mic_closes_and_ignores_late_callback(monkeypatch):
    async def go():
        live = asyncio.Event()
        closed = []

        class Silent:
            def __init__(self, callback, **kwargs):
                self.cb = callback

            def __enter__(self):
                live.set()

            def __exit__(self, *args):
                closed.append(self.cb)

        monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(RawInputStream=Silent))
        source = sources.mic_chunks()
        read = asyncio.create_task(anext(source))
        await asyncio.wait_for(live.wait(), 1)
        read.cancel()
        with pytest.raises(asyncio.CancelledError):
            await read
        assert len(closed) == 1
        closed[0](bytes(960), 480, None, None)
        await source.aclose()

    asyncio.run(go())
