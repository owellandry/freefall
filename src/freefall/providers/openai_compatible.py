"""OpenAI-compatible Chat Completions streaming: Ollama, LM Studio, vLLM, any
server that speaks /v1/chat/completions. OpenRouter subclasses this."""

from __future__ import annotations

from typing import AsyncIterator, Sequence
from urllib.parse import urlsplit

from ..commands import model_space
from ..config import _is_loopback
from ..redact import redact_provider_text
from ._http import sse_json
from .base import Frame, Message, ProviderError, StreamTiming, ToolSpec, billed_cost, prompt_cache_key
from .gemini import gemini_frame_image

OLLAMA_PORT = 11434
# Thinking off on Ollama. /v1/chat/completions reads `reasoning_effort`
# ("none" turns thinking off; GPT-OSS maps it to "low"); the native /api/chat
# reads `think`. Ollama ignores fields it does not know, so both are sent and
# whichever this Ollama version reads takes effect.
OLLAMA_THINK_OFF = {"reasoning_effort": "none", "think": False}


def _requires_unit_temperature(model: str) -> bool:
    # Moonshot's Kimi models (kimi-k2.5 and later, also as moonshotai/kimi-*
    # on OpenRouter) answer HTTP 400 "only 1 is allowed" to any other value.
    leaf = model.rsplit("/", 1)[-1].lower()
    return leaf.startswith("kimi-")


def _image_url(frame: Frame, model: str) -> str:
    # Gemini 3.5/3.6 served through OpenRouter or another OpenAI-compatible
    # gateway (google/gemini-3.6-flash) hit the same 41x26 patch-grid cliff as
    # on Google's own API; other models get the frame unchanged.
    mime, data = gemini_frame_image(frame, model)
    return f"data:{mime};base64,{data}"


def build_payload(model: str, messages: list[Message], images: Sequence[Frame], max_tokens: int) -> dict:
    out: list[dict] = [{"role": m.role, "content": m.content} for m in messages]
    if images:
        if not out or out[-1]["role"] != "user":
            out.append({"role": "user", "content": ""})
        text = out[-1]["content"]
        parts: list[dict] = [{"type": "image_url", "image_url": {"url": _image_url(f, model)}} for f in images]
        if text:
            parts.append({"type": "text", "text": text})
        out[-1]["content"] = parts
    return {
        "model": model,
        "messages": out,
        "stream": True,
        "max_tokens": max_tokens,
        "temperature": 1 if _requires_unit_temperature(model) else 0.2,
        "stream_options": {"include_usage": True},
    }


def _primary_choice(choices: object) -> dict | None:
    """Only alternative 0 is the requested plan. Old single-choice servers omit index."""
    if choices is None or choices == []:
        return None  # a usage-only event
    if not isinstance(choices, list) or not all(isinstance(c, dict) for c in choices):
        raise ProviderError("invalid choices in completion stream")
    if len(choices) == 1 and "index" not in choices[0]:
        return choices[0]
    by_index: dict[int, dict] = {}
    for choice in choices:
        i = choice.get("index")
        if type(i) is not int or i < 0 or i in by_index:
            raise ProviderError("ambiguous choice index in completion stream")
        by_index[i] = choice
    return by_index.get(0)


class OpenAICompatibleProvider:
    supports_images = True
    supports_audio_in = False
    vendor = "openai-compatible"

    def __init__(
        self,
        model: str,
        api_key: str | None,
        base_url: str,
        vendor: str | None = None,
        think_off: bool = False,
        reasoning_effort: str = "",
    ):
        if vendor:
            self.vendor = vendor
        # Ollama thinking models spend seconds thinking before the first
        # command line; off unless config keeps it on (is_ollama, create).
        self.think_off = think_off
        # Config reasoning_effort, only from create() below: the OpenRouter,
        # DeepSeek and Vercel subclasses build their own and never send it.
        self.reasoning_effort = reasoning_effort.strip()
        self.model = model
        self.name = f"{self.vendor}:{model}"
        self._key = api_key
        self.base_url = base_url
        self.timing = StreamTiming()
        self.coordinate_space = model_space(model)
        self.prompt_cache_key = prompt_cache_key()

    @property
    def billing_on_device(self) -> bool:
        """Only direct local-model routes; a loopback gateway may forward requests."""
        from ..safety.egress import _ollama_cloud

        try:
            parts = urlsplit(self.base_url)
            return (
                self.vendor in {"ollama", "lmstudio"}
                and parts.scheme in {"http", "https"}
                and _is_loopback(parts.hostname)
                and not _ollama_cloud(self.name)
            )
        except ValueError:
            return False

    def set_cache_key(self, seed: str | None) -> None:
        self.prompt_cache_key = prompt_cache_key(seed)

    def headers(self) -> dict[str, str]:
        h = {"content-type": "application/json"}
        if self._key:
            h["authorization"] = f"Bearer {self._key}"
        return h

    def payload(self, messages: list[Message], images: Sequence[Frame], max_tokens: int) -> dict:
        p = build_payload(self.model, messages, images, max_tokens)
        if self.think_off:
            p.update(OLLAMA_THINK_OFF)
        elif self.reasoning_effort:
            p["reasoning_effort"] = self.reasoning_effort
        return p

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        if not self.base_url:
            raise ProviderError(f"no base URL for {self.vendor}")
        self.timing = StreamTiming()
        async for ev in sse_json(
            f"{self.base_url}/chat/completions",
            headers=self.headers(),
            payload=self.payload(messages, images, max_tokens),
            timing=self.timing,
            base_url=self.base_url,
            model_spec=self.name,
        ):
            if "error" in ev:
                err = ev["error"]
                msg = err.get("message", "") if isinstance(err, dict) else str(err)
                raise ProviderError(f"{self.vendor} error: {redact_provider_text(msg)[:200]}")
            if (choice := _primary_choice(ev.get("choices"))) is not None:
                delta = choice.get("delta")
                if delta is not None and not isinstance(delta, dict):
                    raise ProviderError("invalid delta in completion stream")
                text = (delta or {}).get("content")
                if text is not None and not isinstance(text, str):
                    raise ProviderError("invalid text content in completion stream")
                if text:
                    self.timing.mark_token()
                    yield text
                if choice.get("finish_reason") == "length":
                    self.timing.truncated = True
            usage = ev.get("usage")
            if usage:
                self.timing.input_tokens = usage.get("prompt_tokens")
                self.timing.output_tokens = usage.get("completion_tokens")
                details = usage.get("prompt_tokens_details")
                cached = details.get("cached_tokens") if isinstance(details, dict) else None
                if cached is None:
                    cached = usage.get("cache_read_input_tokens")
                if isinstance(cached, int) and not isinstance(cached, bool) and cached >= 0:
                    self.timing.cached_tokens = cached
                created = usage.get("cache_creation_input_tokens")
                if isinstance(created, int) and not isinstance(created, bool) and created >= 0:
                    self.timing.cache_creation_tokens = created
                if (cost := billed_cost(usage.get("cost"))) is not None:
                    self.timing.cost_usd = cost
        self.timing.mark_done()


def is_ollama(vendor: str, base_url: str) -> bool:
    """The `ollama:` spec, or any compatible spec at Ollama's port on this Mac."""
    if vendor == "ollama":
        return True
    try:
        parts = urlsplit(base_url)
        return parts.port == OLLAMA_PORT and _is_loopback(parts.hostname)
    except ValueError:
        return False


def create(model: str, config, vendor: str = "openai-compatible") -> OpenAICompatibleProvider:
    key_vendor = vendor if vendor in config.key_envs else "openai-compatible"
    base_url = config.base_url(vendor)
    think_off = is_ollama(vendor, base_url) and not config.ollama_think(model)
    return OpenAICompatibleProvider(
        model,
        config.api_key(key_vendor),
        base_url,
        vendor=vendor,
        think_off=think_off,
        reasoning_effort=config.reasoning_effort,
    )
