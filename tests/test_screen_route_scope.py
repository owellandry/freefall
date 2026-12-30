"""No network/capture. Consent is for the effective recipient, not a vendor label."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from freefall import cli, consent
from freefall.config import Config
from freefall.safety import egress
from freefall.server.session import Session


def test_local_planner_remote_check_and_pointer(tmp_path):
    cfg = Config(
        provider="ollama:fixture",
        decider="split:fake|structured:openrouter:A/B",
        pointer="dexter:wss://pointer.invalid/ws",
        data_dir=str(tmp_path),
    )
    text = consent.whole_screen_disclosure(cfg.provider, cfg)
    assert "on this computer only" not in text
    for label in ("Ollama / fixture", "safety check: OpenRouter / A/B", "pointer: Dexter at pointer.invalid"):
        assert label in text
        assert label in consent.live_sharing_line(cfg.provider, cfg)
    assert all("stt" not in entry for entry in json.loads(consent.consent_key(cfg.provider, cfg)))
    assert consent.ensure_whole_screen_consent("fake:demo", cfg, ask=lambda _: "n") == (False, "declined")
    cfg.pointer = ""
    cfg.decider = "split:local|fake"
    assert consent.ensure_whole_screen_consent("fake:demo", cfg) == (True, "scripted")


@pytest.mark.parametrize("invalid", ["split:local|", "split:|fake", "split:local|fake|local", "split:split:local|fake"])
def test_split_must_be_exact_bounded_pair(invalid):
    cfg = Config(provider="fake")
    cfg.decider = "split:local|fake"
    assert egress.screen_stays_local(cfg)
    cfg.decider = invalid
    assert not egress.screen_stays_local(cfg)
    cfg.decider = "split:fake|structured:opencode:fixture/a"
    assert not egress.screen_stays_local(cfg)


def test_gateway_change_reprompts_with_authority_not_private_path(tmp_path):
    cfg = Config(provider="openrouter:team/Model", decider="local", data_dir=str(tmp_path))
    assert consent.ensure_whole_screen_consent(cfg.provider, cfg, accept=True) == (True, "flag")
    cfg.base_urls["openrouter"] = "https://gateway.invalid:1443/PrivateTenant"
    log = []
    assert consent.ensure_whole_screen_consent(cfg.provider, cfg, ask=lambda _: "y", emit=log.append) == (
        True,
        "prompt",
    )
    assert "gateway.invalid:1443" in " ".join(log)
    assert "PrivateTenant" not in " ".join(log) + (tmp_path / consent.CONSENT_FILE).read_text()
    old = consent.consent_key(cfg.provider, cfg)
    cfg.base_urls["openrouter"] = "https://GATEWAY.invalid:1443/PrivateTenant/"
    assert old == consent.consent_key(cfg.provider, cfg)
    cfg.base_urls["openrouter"] = "https://gateway.invalid:1443/privatetenant"
    assert old != consent.consent_key(cfg.provider, cfg)
    assert old != consent.consent_key(cfg.provider.lower(), cfg)


@pytest.mark.parametrize(
    "url",
    ["https://x.invalid/v1?SENSITIVE", "https://x.invalid/v1#SENSITIVE", "https://someone:SENSITIVE@x.invalid/v1"],
)
def test_gateway_credentials_never_disclosed_and_never_accepted(tmp_path, url):
    cfg = Config(provider="openrouter:fixture", decider="local", data_dir=str(tmp_path), base_urls={"openrouter": url})
    with pytest.raises(ValueError) as exc:
        consent.ensure_whole_screen_consent(cfg.provider, cfg, ask=lambda _: pytest.fail("no prompt"))
    assert "SENSITIVE" not in str(exc.value)
    assert not (tmp_path / consent.CONSENT_FILE).exists()


@pytest.mark.parametrize("qualified", [True, False])
def test_cli_fallback_not_nominal_decider_scopes_and_inactive_pointer(tmp_path, monkeypatch, qualified):
    cfg = Config(
        provider="ollama:Fixture",
        decider="openai:gpt-6-luna",
        data_dir=str(tmp_path),
        runs_dir=str(tmp_path / "runs"),
        pointer="dexter:wss://inactive.invalid/ws",
    )
    monkeypatch.setattr(cli, "_vendor_has_key", lambda *_: qualified)
    monkeypatch.setattr("freefall.providers.get_provider", lambda *_: SimpleNamespace(name=cfg.provider))
    monkeypatch.setattr("freefall.decide.get_decider", lambda spec, cfg: SimpleNamespace(name=spec))
    monkeypatch.setattr("freefall.capture.backends.make_backend", lambda *_: pytest.fail("capture before consent"))
    prompts = []

    def reject(spec, cfg, *, routes, **kwargs):
        prompts.append(
            (consent.consent_key(spec, cfg, routes=routes), consent.whole_screen_disclosure(spec, cfg, routes=routes))
        )
        return False, "declined"

    monkeypatch.setattr(consent, "ensure_whole_screen_consent", reject)
    assert asyncio.run(cli._run_async(cli.build_parser().parse_args(["run", "--text", "fixture"]), cfg)) == 2
    key, disclosure = prompts[0]
    assert ("openai:gpt-6-luna" in key) == qualified
    assert ("on this computer only" in disclosure) != qualified
    assert "inactive.invalid" not in key + disclosure


@pytest.mark.parametrize(
    "route", ["opencode:Test/Model", "structured:opencode:Test/Model", "split:local|structured:opencode:A/B"]
)
def test_unqualified_opencode_fails_before_app_handshake_or_mcp_capture(route):
    cfg = Config(
        provider=route if route.startswith("opencode:") else "fake",
        decider="local" if route.startswith("opencode:") else route,
    )
    session = SimpleNamespace(cfg=cfg, emit=AsyncMock())
    with pytest.raises(egress.OpenCodeNotQualified):
        asyncio.run(Session.create(session, {}))
    session.emit.assert_not_called()
    session.local = True
    with pytest.raises(egress.OpenCodeNotQualified):
        asyncio.run(Session.call(session, "observe"))
    cfg.provider = "fake"
    cfg.decider = "local"
    cfg.allowed_deciders = ["*"]
    with pytest.raises(egress.OpenCodeNotQualified):
        asyncio.run(Session.call(session, "run_task", text="fixture", decider=route))


def test_opencode_is_a_relay_and_no_unnamed_auxiliary_services():
    cfg = Config(provider="opencode:up/Model", decider="openai:fixture", stt="openai:fixture")
    assert not egress.is_local("provider", cfg.provider, cfg)
    assert egress.keep_local(cfg)
    assert (cfg.decider, cfg.stt) == ("local", "off")
    cfg.decider = "openai:other"
    cfg.named = frozenset({"decider"})
    egress.keep_local(cfg)
    assert cfg.decider == "openai:other"


def test_opencode_password_redaction(monkeypatch):
    from freefall.redact import redact

    fixture = "synthetic-basic-fixture"
    monkeypatch.setenv("OPENCODE_PASSWORD", fixture)
    assert fixture not in redact("test: " + fixture)


def test_opencode_allowlist_is_the_exact_upstream_not_the_relay():
    cfg = Config(provider="fake", decider="local", allowed_providers=["opencode"])
    with pytest.raises(ValueError, match="not allowed"):
        egress.check("provider", "opencode:Team/Model", cfg)
    cfg.allowed_providers = ["opencode:Team/Model"]
    assert egress.check("provider", "opencode:Team/Model", cfg) == "opencode:Team/Model"
    with pytest.raises(ValueError, match="not allowed"):
        egress.check("provider", "opencode:team/Model", cfg)
    cfg.allowed_deciders = ["structured"]
    with pytest.raises(ValueError, match="not allowed"):
        egress.check("decider", "structured:opencode:Team/Model", cfg)
    cfg.allowed_providers = ["*"]
    with pytest.raises(ValueError):
        egress.check("provider", "opencode", cfg)
    assert egress.check("provider", "opencode:other/Model", cfg)  # global opt-out is explicit


def test_opencode_live_refuses_without_trying_fallback():
    fake = SimpleNamespace(cfg=Config(live_provider="opencode:Team/Model"), emit=AsyncMock())
    from freefall.server.session import LiveStartError

    with pytest.raises(LiveStartError, match="diagnostic-only"):
        asyncio.run(Session._live_connect(fake, None, False))
    assert fake.emit.await_args.kwargs["on"] is False
