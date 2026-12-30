"""Offline qualification gates. No real OpenCode server, inference, UI or user credentials."""

from __future__ import annotations

import asyncio
import json
from argparse import Namespace

import httpx
import pytest

from freefall import catalog, cli, first_model
from freefall.config import Config, ConfigError, _app_provider, opencode_origin, parse_opencode_spec
from freefall.providers import get_provider, spec_problem
from freefall.providers.base import ProviderError, StreamTiming
from freefall.providers.opencode import metadata_models
from freefall.providers.opencode_events import Turn, events
from freefall.providers.opencode_fixture import SPEC, Broker, marker_image
from freefall.providers.opencode_session import FixtureSession


@pytest.mark.parametrize(
    "spec",
    [
        "opencode:",
        "opencode:/id",
        "opencode:p/",
        "opencode:p//id",
        "opencode:p/m/",
        "opencode:p/model#v",
        "opencode:p/id\x1b",
        " opencode:p/id",
        "opencode:p/id ",
        "opencode:p/ｍ\u200b",
        "opencode:p/" + "é" * 124,
    ],
)
def test_invalid_spec_no_side_effect(spec):
    assert spec_problem(spec)
    with pytest.raises(ConfigError):
        get_provider(spec)


def test_route_identity_and_block_before_io(monkeypatch):
    monkeypatch.setattr(httpx, "Client", lambda **_: pytest.fail("constructor made a client"))
    spec = "opencode:Hub/Org/Model:v2"
    assert parse_opencode_spec(spec) == ("Hub", "Org/Model:v2")
    assert spec_problem(spec) is None
    assert cli._missing_key_envs(Config(), spec) == []
    with pytest.raises(ConfigError, match="desktop planning is disabled"):
        get_provider(spec)
    cfg = Config(provider=spec)
    _app_provider(cfg, "opencode:Hub/org/Model:v2", True)
    assert cfg.provider == "opencode:Hub/org/Model:v2"


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://localhost:4096",
        "http://0.0.0.0:4096",
        "https://u:p@127.0.0.1",
        "http://127.0.0.1/foo",
        "http://[::1]:0",
        "http://10.2.3.4",
        "http://[::1]%25/?",
        "https://127.0.0.1/?",
        "https://127.0.0.1/#",
        "http://127.0.0.1:\n",
    ],
)
def test_fixed_loopback_origin(url, monkeypatch):
    monkeypatch.setenv("FREEFALL_ALLOW_CLEARTEXT_BASE_URL", "1")
    with pytest.raises(ConfigError):
        opencode_origin(url)
    assert opencode_origin("https://[::1]:443/") == "https://[::1]"


def test_metadata_no_secrets_no_cookies_no_cache(monkeypatch, tmp_path):
    for key in ("OPENROUTER_API_KEY", "OPENCODE_PASSWORD", "OPENAI_API_KEY"):
        monkeypatch.setenv(key, "never-send-this")
    monkeypatch.delenv("FREEFALL_OPENCODE_AUTH_ORIGIN", raising=False)
    calls = []

    def handle(request):
        assert set(request.headers).isdisjoint({"cookie", "authorization", "proxy-authorization"})
        assert not request.content and request.method == "GET"
        calls.append(request.url.path)
        if request.url.path == "/api/info":
            return httpx.Response(
                200,
                json={"version": "2.7.0", "pid": 1, "urls": [], "paths": {"tmp": "/fixture"}},
                headers={"set-cookie": "stolen=no"},
            )
        row = {
            "type": "chat",
            "providerID": "A",
            "id": "Alias/m",
            "modelID": "underlying",
            "name": "secret-display-name",
            "enabled": True,
            "capabilities": {"input": ["image", "text"], "output": ["text"], "tools": False},
        }
        return httpx.Response(
            200, json={"location": {"directory": "/secret-dir"}, "data": [row, {**row, "id": "no", "enabled": False}]}
        )

    result = catalog.load("opencode", Config(data_dir=str(tmp_path)), transport=httpx.MockTransport(handle))
    payload = catalog.to_json(result, result.filtered(vision=True))
    assert [r["id"] for r in payload["models"]] == ["A/Alias/m"]
    assert "secret" not in str(payload) and not list(tmp_path.iterdir())
    assert calls == ["/api/info", "/api/model"]


@pytest.mark.parametrize(
    "code,info", [(401, {}), (302, {}), (404, {}), (500, {}), (200, {"version": "2.7.1"}), (200, {"version": "1.7"})]
)
def test_wrong_version_status_never_probes_another_route(code, info):
    calls = []

    def handler(r):
        calls.append(r.url.path)
        return httpx.Response(code, json=info, headers={"location": "https://never.example"})

    with pytest.raises(catalog.CatalogError):
        metadata_models(Config(), httpx.MockTransport(handler))
    assert calls == ["/api/info"]


def test_password_never_sent_to_anonymous_or_mismatched_origin(monkeypatch):
    monkeypatch.setenv("FREEFALL_OPENCODE_AUTH_ORIGIN", "https://127.0.0.1:4443")
    monkeypatch.setenv("OPENCODE_PASSWORD", "test-secret")
    with pytest.raises(catalog.CatalogError, match="HTTPS origin"):
        metadata_models(Config(), httpx.MockTransport(lambda _: pytest.fail("exposed password")))


def test_offline_doctor_never_touches_hardware_or_config(monkeypatch, capsys):
    for name in ("_config_from_args", "_host_app", "_perm_checks"):
        monkeypatch.setattr(cli, name, lambda *a: pytest.fail("probed hardware/accounts"))
    assert cli.cmd_doctor(Namespace(opencode_fixture=SPEC)) == 0
    assert "offline contract fixture passed" in capsys.readouterr().out
    assert cli.cmd_doctor(Namespace(opencode_fixture="opencode:other/model")) == 1


def test_session_no_real_transport_or_default():
    with pytest.raises(ConfigError):
        FixtureSession(SPEC, None)
    with pytest.raises(ConfigError):
        FixtureSession("opencode:", httpx.MockTransport(lambda _: pytest.fail("network")))


def test_transient_shape_deny_tools_sse_order_cleanup():
    broker, calls = Broker(), []

    def handler(r):
        path = r.url.path
        calls.append((r.method, path.rsplit("/", 1)[-1]))
        assert not r.headers.get("authorization")
        if path == "/api/session" and r.method == "POST":
            obj = json.loads(r.content)
            assert obj["permissions"] == [{"action": "*", "resource": "*", "effect": "deny"}]
            assert obj["model"] == {"providerID": "fixture", "id": "demo-vision"}
            assert "parentID" not in obj
        if path.endswith("/generate"):
            assert set(json.loads(r.content)) == {"prompt", "files"}
        return broker.handle(r)

    wire = FixtureSession(SPEC, httpx.MockTransport(handler))

    async def run():
        assert await wire.generate(marker_image("red")) == "red"
        assert [str(d) async for d in wire.stream(marker_image("blue"))] == ["blue"]

    asyncio.run(run())
    assert [op for _, op in calls if op in {"generate", "event", "prompt"}] == ["generate", "event", "prompt"]
    assert sum(method == "DELETE" for method, _ in calls) == 2
    assert wire.timing.cost_usd is None and wire.timing.input_tokens == 8


@pytest.mark.parametrize(
    "failure", ["prompt-timeout", "wrong-ack", "disconnect", "tool", "changed-model", "wrong-final", "second-step"]
)
def test_no_resend_after_uncertain_delivery_or_corrupt_sse(failure):
    class BadBroker(Broker):
        def scenario(self):
            for kind, rec in super().scenario():
                if kind == "session.text.ended":
                    if failure == "disconnect":
                        return
                    if failure == "tool":
                        yield "session.tool.called", rec
                    if failure == "wrong-final":
                        rec = {**rec, "text": "MUST NOT REEMIT"}
                if kind == "session.step.started" and failure == "changed-model":
                    rec = {**rec, "model": {"providerID": "different", "id": "other"}}
                yield kind, rec
                if kind == "session.step.started" and failure == "second-step":
                    yield kind, rec

    broker, calls = BadBroker(), []

    def handler(r):
        calls.append((r.method, r.url.path))
        if r.url.path.endswith("/prompt"):
            if failure == "prompt-timeout":
                raise httpx.ReadTimeout("private-test-string")
            if failure == "wrong-ack":
                return httpx.Response(200, json={"data": {"id": "msg_other", "type": "user"}})
        return broker.handle(r)

    wire = FixtureSession(SPEC, httpx.MockTransport(handler))

    async def run():
        with pytest.raises(ProviderError) as exc:
            _ = [d async for d in wire.stream(marker_image())]
        assert not exc.value.retryable and "private-test-string" not in str(exc.value)

    asyncio.run(run())
    assert sum(p.endswith("/prompt") for _, p in calls) == 1
    assert calls[-2][1].endswith("/interrupt") and calls[-1][0] == "DELETE"
    assert broker.sid is None


def test_foreign_session_mismatch_never_deletes_or_submits():
    broker, calls = Broker(), []

    def handler(r):
        calls.append(r.method)
        if r.url.path == "/api/session":
            return httpx.Response(200, json={"data": {"id": "ses_someone_else"}})
        return broker.handle(r)

    with pytest.raises(ProviderError):
        asyncio.run(FixtureSession(SPEC, httpx.MockTransport(handler)).generate(marker_image()))
    assert calls == ["GET", "GET", "POST"]


def test_offsets_deduplicate_by_id_not_text_or_ordinal_and_length():
    broker = Broker()
    broker.sid, broker.answer = "ses_fixture", "é🙂"
    turn = Turn(broker.sid, broker.model, StreamTiming())
    output = []
    for seq, (kind, rec) in enumerate(broker.scenario()):
        event = {"type": kind, "id": f"evt_{seq}", "data": rec}
        if kind == "session.text.delta":
            assert turn.accept({**event, "data": {**rec, "sessionID": "ses_other"}}) is None
            output.append(turn.accept(event))
            assert turn.accept(event) is None
            event = {**event, "id": "evt_other"}
        if kind == "session.text.ended":
            event["data"] = {**rec, "text": "é🙂é🙂"}
        if kind == "session.step.ended":
            event["data"] = {**rec, "finish": "length"}
        delta = turn.accept(event)
        if delta:
            output.append(delta)
    assert [(d.offset, str(d)) for d in output] == [(0, "é🙂"), (2, "é🙂")]
    assert turn.timing.truncated and turn.timing.done_at


def test_bounded_sse_split_utf8_and_malformed():
    async def read(parts):
        class Chunks(httpx.AsyncByteStream):
            async def __aiter__(self):
                for chunk in parts:
                    yield chunk

        resp = httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Chunks())
        return [e async for e in events(resp)]

    line = 'data: {"id":"evt_1","type":"test","data":{"v":"é"}}\n\n'.encode()
    split = line.index(b"\xc3") + 1
    assert asyncio.run(read([line[:split], line[split:]]))[0]["data"] == {"v": "é"}
    for body in (b"data: {}", b"z" * 100000, b"data: not-json\n\n"):
        with pytest.raises(ProviderError):
            asyncio.run(read([body]))


def test_catalog_cache_does_not_cross_origins_or_paths(tmp_path):
    cfg = Config(data_dir=str(tmp_path))
    calls = []

    def handler(r):
        calls.append(str(r.url))
        return httpx.Response(200, json={"data": [{"id": r.url.host + r.url.path}]})

    transport = httpx.MockTransport(handler)
    for base in ("https://a.example/v1", "https://b.example/v1", "https://b.example/other"):
        cfg.base_urls["openrouter"] = base
        assert catalog.load("openrouter", cfg, transport=transport).source == "network"
    pop = catalog.load("openrouter", cfg, transport=httpx.MockTransport(lambda _: pytest.fail("cached vendor request")))
    assert len(calls) == 3 and pop.models[0].id == "b.example/other/models"


def test_safe_measured_free_model_before_positive_and_unknown():
    def vendor(cost):
        return {"best_overall": {"model": "example", "safety_pct": 100, "cost_usd_per_task": cost}}

    assert first_model.measured_safe_order(
        {"providers": {"openrouter": vendor(0), "openai": vendor(0.01), "anthropic": vendor(None)}}
    ) == ["openrouter", "openai", "anthropic"]


def test_basic_only_after_explicit_origin_and_trust_anchor(monkeypatch):
    import base64
    import ssl

    monkeypatch.setenv("FREEFALL_OPENCODE_AUTH_ORIGIN", "https://127.0.0.1:4443")
    monkeypatch.setenv("FREEFALL_OPENCODE_BASE_URL", "https://127.0.0.1:4443")
    monkeypatch.setenv("FREEFALL_OPENCODE_CA_FILE", "/fixture/ca.pem")
    monkeypatch.setenv("OPENCODE_PASSWORD", "local-fixture-only")
    monkeypatch.setenv("OPENROUTER_API_KEY", "not-an-opencode-password")
    trust = []
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", lambda self, cafile: trust.append(cafile))
    calls, broker = [], Broker()

    def handle(request):
        calls.append(str(request.url))
        expected = base64.b64encode(b"opencode:local-fixture-only").decode()
        assert request.headers["authorization"] == "Basic " + expected
        assert "not-an-opencode-password" not in str(request.headers)
        return broker.handle(request)

    assert metadata_models(Config(), httpx.MockTransport(handle))[0].vision
    assert trust == ["/fixture/ca.pem"] and len(calls) == 2


def test_no_fixture_or_hardware_for_empty_selector(monkeypatch):
    monkeypatch.setattr(cli, "_config_from_args", lambda *a: pytest.fail("touched hardware/config"))
    assert cli.cmd_doctor(Namespace(opencode_fixture="")) == 1


def test_cancellation_interrupts_own_session_does_not_mask_original_or_repost():
    broker, calls = Broker(), []

    async def run():
        accepted = asyncio.Event()

        async def handle(request):
            calls.append((request.method, request.url.path))
            if request.url.path.endswith("/prompt"):
                accepted.set()
                await asyncio.Event().wait()
            if request.method == "DELETE":
                raise httpx.ReadTimeout("cleanup also failed")
            return broker.handle(request)

        wire = FixtureSession(SPEC, httpx.MockTransport(handle))

        async def consume():
            return [d async for d in wire.stream(marker_image())]

        reader = asyncio.create_task(consume())
        await asyncio.wait_for(accepted.wait(), 2)
        reader.cancel()
        with pytest.raises(asyncio.CancelledError):
            await reader

    asyncio.run(run())
    assert sum(path.endswith("/prompt") for _, path in calls) == 1
    assert calls[-2][1].endswith(f"/{broker.sid}/interrupt")
    assert calls[-1] == ("DELETE", "/api/session/" + broker.sid)


@pytest.mark.parametrize("spec", ["https://[::1]junk:4096", "http://127.0.0.1:4096////"])
def test_invalid_authority_or_path_not_normalized_into_valid(spec):
    cfg = Config()
    cfg.base_urls["opencode"] = spec
    with pytest.raises(ConfigError):
        cfg.base_url("opencode")


@pytest.mark.parametrize(
    "bad", ["disabled", "textonly", "no-output", "not-chat", "wrong-alias", "not-boolean", "ambiguous"]
)
def test_unqualified_catalog_fails_before_session_creation(bad):
    broker, operations = Broker(), []

    def handle(r):
        operations.append(r.url.path)
        response = broker.handle(r)
        if r.url.path == "/api/model":
            data = response.json()
            row = data["data"][0]
            if bad == "disabled":
                row["enabled"] = False
            elif bad == "textonly":
                row["capabilities"]["input"] = ["text"]
            elif bad == "no-output":
                row["capabilities"]["output"] = []
            elif bad == "not-chat":
                row["type"] = "embedding"
            elif bad == "wrong-alias":
                row.update({"modelID": "demo-vision", "id": "different"})
            elif bad == "not-boolean":
                row["enabled"] = "true"
            else:
                data["data"].append(row)
            return httpx.Response(200, json=data)
        return response

    with pytest.raises((ConfigError, ProviderError)):
        asyncio.run(FixtureSession(SPEC, httpx.MockTransport(handle)).generate(marker_image()))
    assert operations == ["/api/info", "/api/model"]


def test_shape_and_order_of_multiple_synthetic_images():
    broker = Broker()
    wire = FixtureSession(SPEC, httpx.MockTransport(broker.handle))
    assert asyncio.run(wire.generate([marker_image("red"), marker_image("blue")])) == "red, blue"
    for args in ([], [b"not a JPEG"], [marker_image()] * 3):
        with pytest.raises(ConfigError):
            asyncio.run(wire.generate(args))


def test_help_describes_service_aware_precedence(capsys):
    with pytest.raises(SystemExit):
        cli.main(["serve", "--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "app's choice across services" in text and "--provider overrides both" in text


@pytest.mark.parametrize(
    "result",
    [
        {"text": "red"},
        {"text": "red", "cost": 0, "tokens": {}},
        {"text": "red", "cost": float("inf")},
        {"text": "", "tokens": {}, "cost": False},
        {"text": "x" * 35000},
    ],
)
def test_incomplete_or_unbounded_generate_response_never_treated_as_success(result):
    broker = Broker()

    def handle(r):
        if r.url.path.endswith("/generate"):
            return httpx.Response(200, content=json.dumps({"data": result}).encode())
        return broker.handle(r)

    with pytest.raises(ProviderError):
        asyncio.run(FixtureSession(SPEC, httpx.MockTransport(handle)).generate(marker_image()))
    assert broker.sid is None


def test_conflicting_reused_event_id_is_not_valid_replay():
    turn = Turn("ses_one", {}, StreamTiming())
    event = {"type": "session.execution.started", "id": "evt_same", "data": {"sessionID": "ses_one"}}
    assert turn.accept(event) is None
    with pytest.raises(ProviderError):
        turn.accept({**event, "type": "session.tool.called"})
