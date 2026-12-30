"""First-run whole-screen sharing consent for the CLI (`freefall run`).

Before `freefall run` captures or sends any real screenshot to a model, the user sees
plainly that Freefall shares the whole screen (not just one page or window) and
must explicitly confirm to keep going. Acceptance is persisted per provider/model,
effective screen recipients, destination origins, and consent scope in
`<data_dir>/cli-consent.json` so returning users are not nagged on every command
unless the provider, destination server, or scope changes.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .config import DEFAULT_BASE_URLS, Config, ConfigError, _is_loopback, split_spec
from .private_dir import make_private_dir
from .safety.egress import OFFLINE_DECIDERS, SELF_HOSTED, _ollama_cloud, is_local
from .safety.terminal import ask_line

CONSENT_SCOPE = 3
CONSENT_FILE = "cli-consent.json"

PRIVATE_MODE_NOTE = (
    "Single-app Private mode is available in the Freefall app (Settings > Privacy); multi-app tasks need whole screen."
)
KEEP_GOING_PROMPT = "Share whole screen & keep going? [y/N] "

_VENDOR_LABELS: dict[str, str] = {
    "openrouter": "OpenRouter",
    "openai": "OpenAI",
    "openai-responses": "OpenAI",
    "chatgpt": "OpenAI",
    "codex": "OpenAI",
    "anthropic": "Anthropic",
    "gemini": "Google",
    "google": "Google",
    "gemini-computer-use": "Google",
    "deepseek": "DeepSeek",
    "vercel": "Vercel",
    "ollama": "Ollama",
    "lmstudio": "LM Studio",
    "vllm": "vLLM",
    "nemotron": "Nemotron",
    "openai-compatible": "OpenAI-compatible",
}


# These providers route through the canonical vendor's configured base URL.
_ENDPOINT_VENDOR = {
    "openai-decisions": "openai",
    "decisions": "openai",
    "openai-responses": "openai",
    "openai-realtime": "openai",
    "realtime": "openai",
    "claude": "anthropic",
    "google": "gemini",
    "gemini-computer-use": "gemini",
    "gemini-decision": "gemini",
    "gemini-live": "gemini",
    "jev": "typesafe",
}
_DEFAULT_URLS = {
    **DEFAULT_BASE_URLS,
    "liquid": "https://api.liquid.ai/decisions/v1",
    "typesafe": "https://api.typesafe.ai/v1",
    "nemotron": "http://127.0.0.1:8000/v1",
}
_VENDOR_LABELS.update({"opencode": "OpenCode", "typesafe": "TypeSafe", "liquid": "Liquid"})


@dataclass(frozen=True)
class ScreenRoute:
    lane: str
    spec: str
    endpoint: str
    label: str
    local: bool
    offline: bool


def _endpoint(url: str) -> tuple[str, str]:
    """Return an identity and display authority; never store or show personal paths."""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise ConfigError("invalid screen recipient address") from None
    if (
        not host
        or not host.isprintable()
        or parsed.username is not None
        or parsed.password is not None
        or "?" in url
        or "#" in url
        or not url.isprintable()
        or parsed.scheme not in ("http", "https", "ws", "wss")
    ):
        raise ConfigError("screen recipient needs a valid address without credentials, query or fragment")
    authority = f"[{host}]" if ":" in host else host
    if port is not None and port != {"https": 443, "http": 80, "wss": 443, "ws": 80}[parsed.scheme]:
        authority += f":{port}"
    path = parsed.path.rstrip("/")
    fingerprint = "#" + hashlib.sha256(path.encode()).hexdigest() if path else ""
    return f"{parsed.scheme}://{authority}{fingerprint}", authority


def _route(lane: str, spec: str, cfg: Config) -> ScreenRoute:
    kind = "provider" if lane == "planner" else "decider"
    local = is_local(kind, spec, cfg)
    vendor, model = split_spec(spec)
    if vendor == "structured":
        vendor, model = split_spec(model)
    if vendor in ("jev", "typesafe") and model.startswith("openrouter:"):
        vendor, model = "openrouter", model.removeprefix("openrouter:")
    vendor = _ENDPOINT_VENDOR.get(vendor, vendor)
    ident = ""
    label = _VENDOR_LABELS.get(vendor, vendor or "unknown")
    if not spec.isprintable():
        raise ConfigError("invalid screen recipient specification")
    if vendor in _DEFAULT_URLS or vendor == "opencode":
        # No unchecked URL fallback: a rejected address must not be printed.
        try:
            url = cfg.base_url(vendor) or _DEFAULT_URLS.get(vendor, "")
        except ValueError:
            raise ConfigError(f"invalid or unsafe screen recipient address for {vendor}") from None
        if url:
            ident, authority = _endpoint(url)
            if vendor == "opencode":
                label = f"OpenCode at {authority} → upstream"
            elif vendor in SELF_HOSTED and local:
                # Treat loopback spellings as equivalent, not every port/path on the host.
                parts = urlsplit(url)
                ident = _endpoint(
                    parts._replace(netloc=f"localhost:{parts.port}" if parts.port else "localhost").geturl()
                )[0]
            elif vendor in SELF_HOSTED:
                label = f"the {label} server at {authority}"
            elif vendor in _DEFAULT_URLS and ident != _endpoint(_DEFAULT_URLS[vendor])[0]:
                label = f"{label} via gateway at {authority}"
    if _ollama_cloud(spec):
        if vendor == "ollama" and _is_loopback(urlsplit(cfg.base_url("ollama")).hostname):
            label = "Ollama's cloud"
        else:
            label += " → cloud"
    if model:
        label += f" / {model}"
    return ScreenRoute(
        lane, spec, ident, label, local, vendor in OFFLINE_DECIDERS if kind == "decider" else vendor == "fake"
    )


def screen_routes(
    provider_spec: str, cfg: Config, *, decider: str | None = None, pointer: str | None = None
) -> tuple[ScreenRoute, ...]:
    """Snapshot the effective screen-capable lanes, NOT MCP's allowlist or a voice destination."""
    routes = [_route("planner", provider_spec, cfg)]
    decision = cfg.decider if decider is None else decider
    vendor, rest = split_spec(decision)
    if vendor == "split":
        from .decide.split import parse_specs

        for lane, leaf in zip(("done check", "safety check"), parse_specs(rest)):
            routes.append(_route(lane, leaf, cfg))
    elif decision:
        routes.append(_route("safety check", decision, cfg))
    pointer = cfg.pointer if pointer is None else pointer
    if pointer and pointer.strip().lower() not in ("none", "off"):
        from .point import pointer_url

        url = pointer_url(pointer, cfg)
        ident, authority = _endpoint(url)
        routes.append(
            ScreenRoute(
                "pointer", "dexter", ident, f"Dexter at {authority}", _is_loopback(urlsplit(url).hostname), False
            )
        )
    return tuple(routes)


def provider_target(provider_spec: str, cfg: Config | None = None) -> str:
    return _route("planner", provider_spec, cfg or Config()).label


def consent_key(provider_spec: str, cfg: Config, *, routes: tuple[ScreenRoute, ...] | None = None) -> str:
    """Unambiguous versioned consent scope; model/profile IDs are case-sensitive."""
    routes = routes if routes is not None else screen_routes(provider_spec, cfg)
    return json.dumps([[r.lane, r.spec, r.endpoint] for r in routes], separators=(",", ":"))


def _targets(routes: tuple[ScreenRoute, ...]) -> str:
    return "; ".join([routes[0].label, *(f"{r.lane}: {r.label}" for r in routes[1:])])


def whole_screen_disclosure(provider_spec: str, cfg: Config, *, routes: tuple[ScreenRoute, ...] | None = None) -> str:
    routes = routes if routes is not None else screen_routes(provider_spec, cfg)
    recipients = _targets(routes)
    where = (
        f"on this computer only ({recipients})"
        if all(r.local for r in routes)
        else f"and may share screenshots or app text with these recipients ({recipients})"
    )
    return f"Freefall sees your whole screen — not just one page or window — {where} so it can work across apps."


def live_sharing_line(provider_spec: str, cfg: Config, *, routes: tuple[ScreenRoute, ...] | None = None) -> str:
    routes = routes if routes is not None else screen_routes(provider_spec, cfg)
    return f"sharing: whole screen -> {_targets(routes)} (Esc twice or Ctrl+C to stop)"


def is_yes_answer(answer: str) -> bool:
    """True only for an explicit confirmation to keep going."""
    return answer.strip().lower() in {"y", "yes", "keep going"}


def consent_path(cfg: Config) -> Path:
    return Path(cfg.data_dir).expanduser() / CONSENT_FILE


def load_consent(path: Path) -> tuple[set[str] | None, int]:
    """Return `(accepted_keys, scope)`, or `(None, 0)` when missing or unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, 0
    if not isinstance(data, dict):
        return None, 0
    raw_accepted = data.get("accepted")
    raw_scope = data.get("scope", 1)
    if not isinstance(raw_accepted, list) or not all(isinstance(x, str) for x in raw_accepted):
        return None, 0
    if isinstance(raw_scope, bool) or not isinstance(raw_scope, int):
        return None, 0
    return set(raw_accepted), raw_scope


def save_consent(path: Path, accepted: set[str], scope: int = CONSENT_SCOPE) -> None:
    make_private_dir(path.parent)
    payload = json.dumps({"scope": scope, "accepted": sorted(accepted)}, indent=2) + "\n"
    path.write_text(payload, encoding="utf-8")
    if sys.platform != "win32":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def is_accepted(path: Path, key: str) -> bool:
    accepted, scope = load_consent(path)
    return accepted is not None and scope >= CONSENT_SCOPE and key in accepted


def ensure_whole_screen_consent(
    provider_spec: str,
    cfg: Config,
    *,
    routes: tuple[ScreenRoute, ...] | None = None,
    accept: bool = False,
    ask: Callable[[str], str] | None = None,
    emit: Callable[[str], None] = print,
) -> tuple[bool, str]:
    """Ensure the user explicitly confirmed whole-screen sharing before capture starts.

    Returns `(allowed, source)` where `source` explains how the decision was made.
    Scripted `fake` providers send no screenshots and skip the prompt.
    """
    routes = routes if routes is not None else screen_routes(provider_spec, cfg)
    if all(r.offline for r in routes):
        return True, "scripted"

    path = consent_path(cfg)
    key = consent_key(provider_spec, cfg, routes=routes)
    accepted, scope = load_consent(path)
    if accepted is not None and scope >= CONSENT_SCOPE and key in accepted:
        return True, "already-accepted"

    prior = accepted if (accepted is not None and scope >= CONSENT_SCOPE) else set()

    if accept:
        updated = prior | {key}
        save_consent(path, updated, CONSENT_SCOPE)
        return True, "flag"

    emit(whole_screen_disclosure(provider_spec, cfg, routes=routes))
    emit(PRIVATE_MODE_NOTE)
    if accepted is not None:
        if scope < CONSENT_SCOPE:
            emit("Screen-sharing disclosure scope changed since you last agreed.")
        else:
            emit(f"Provider changed or another sharing destination is new: {_targets(routes)}.")

    prompt_fn = ask or ask_line
    try:
        answer = prompt_fn(KEEP_GOING_PROMPT)
    except EOFError:
        emit(
            "aborted: whole-screen sharing needs confirmation in a terminal "
            "(or pass --accept-whole-screen); no screenshots were captured or sent."
        )
        return False, "no-terminal"
    except Exception as exc:
        emit(f"aborted: could not read confirmation ({exc}); no screenshots were captured or sent.")
        return False, "error"

    if not is_yes_answer(answer):
        emit("aborted: whole-screen sharing not confirmed; no screenshots were captured or sent.")
        return False, "declined"

    updated = prior | {key}
    save_consent(path, updated, CONSENT_SCOPE)
    return True, "prompt"
