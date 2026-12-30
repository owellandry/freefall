import asyncio

import pytest

from freefall.audio.utterance import clean_transcript, is_stop
from freefall.audio.voice import VoicePipeline


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("abre (audio guía)", "abre (audio guía)"),
        ("type (music theory)", "type (music theory)"),
        ("abre (2024)", "abre (2024)"),
        ("oye (upbeat music)", "oye"),
        ("go [BLANK_AUDIO]", "go"),
        ("[noise] (coughing)", ""),
    ],
)
def test_noise_phrases_match_whole_annotation(raw, clean):
    assert clean_transcript(raw) == clean


def test_stop_requires_the_whole_clean_command():
    assert is_stop(clean_transcript("stop [BLANK_AUDIO]"))
    assert not is_stop(clean_transcript("stop the timer (music theory)"))


def test_emit_waits_for_future_task_and_custom_awaitable_and_preserves_errors():
    async def go():
        pipe = VoicePipeline(None, None)
        seen = []
        future = asyncio.get_running_loop().create_future()
        emission = asyncio.create_task(pipe._emit(lambda _: future, "fixture"))
        await asyncio.sleep(0)
        assert not emission.done()
        future.set_result(None)
        await emission

        class Custom:
            def __await__(self):
                seen.append("custom")
                yield from asyncio.sleep(0).__await__()

        await pipe._emit(lambda _: Custom(), "fixture")
        await pipe._emit(lambda _: seen.append("sync"), "fixture")
        assert seen == ["custom", "sync"]

        async def fail():
            raise ValueError("callback failed")

        with pytest.raises(ValueError, match="callback failed"):
            await pipe._emit(lambda _: asyncio.create_task(fail()), "fixture")

    asyncio.run(go())
