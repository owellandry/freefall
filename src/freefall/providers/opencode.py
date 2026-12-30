"""OpenCode 2.7.0 V2. Metadata is not an attestation of a safe desktop planner.

The released API description is packages/protocol/openapi.json at v2.7.0,
SHA-256 49f93571eb6bb5e4974926a0f9b25da4c1150d37c61c6bbd03a820409abcc7b6.
No fallback to V1, /v1/chat/completions, a different model or an interactive session.
"""

from __future__ import annotations

import json
import os
import ssl
import time
from typing import Any

import httpx

from ..catalog import CatalogError, Model
from ..config import Config, ConfigError, opencode_origin, parse_opencode_spec

VERSION = "2.7.0"
MAX_METADATA = 4 * 1024 * 1024
BLOCKED = (
    "OpenCode: desktop planning is disabled until process isolation, upstream destination, "
    "prompt roles, image coordinates and token limits have been verified. "
    "Use 'freefall doctor --opencode-fixture opencode:fixture/demo-vision' for an offline check."
)


def create(model: str, config: Config):
    # get_provider is called before consent: not even a health check here.
    parse_opencode_spec(f"opencode:{model}")
    raise ConfigError(BLOCKED)


def _models(data: Any) -> list[Model]:
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("location"), dict)
        or not isinstance(data["location"].get("directory"), str)
        or not isinstance(data.get("data"), list)
    ):
        raise CatalogError("OpenCode: malformed V2 model catalog")
    models: dict[str, Model] = {}
    for row in data["data"]:
        if not isinstance(row, dict) or row.get("enabled") is not True or row.get("type") != "chat":
            continue
        p, m = row.get("providerID"), row.get("id")
        if not isinstance(p, str) or not isinstance(m, str) or "/" in p:
            continue
        try:
            parse_opencode_spec("opencode:" + p + "/" + m)
        except ConfigError:
            continue
        caps = row.get("capabilities")
        if not isinstance(caps, dict):
            continue
        inputs, outputs = caps.get("input"), caps.get("output")
        if (
            not isinstance(inputs, list)
            or not isinstance(outputs, list)
            or "text" not in inputs
            or "text" not in outputs
        ):
            continue
        ident = p + "/" + m
        if ident in models:
            raise CatalogError("OpenCode: ambiguous enabled model ids")
        # Never expose account headers, provider keys, directory names or custom model labels.
        models[ident] = Model(id=ident, name=ident, vision="image" in inputs, tools=caps.get("tools") is True)
    return sorted(models.values(), key=lambda r: r.id)


def validate_info(data: Any) -> None:
    # Unlike the list endpoints, /api/info is an unwrapped ServerInfo.
    if (
        not isinstance(data, dict)
        or data.get("version") != VERSION
        or type(data.get("pid")) is not int
        or data["pid"] < 0
        or not isinstance(data.get("urls"), list)
        or not isinstance(data.get("paths"), dict)
        or not isinstance(data["paths"].get("tmp"), str)
    ):
        raise CatalogError("OpenCode: expected server version 2.7.0; no request was sent to a model")


def _connection(cfg: Config) -> tuple[str, httpx.BasicAuth | None, bool | ssl.SSLContext]:
    origin = opencode_origin(cfg.base_url("opencode"))
    # Do not send a reusable secret to whatever happens to own a loopback port.
    # The operator must bind it to this origin AND authenticate that peer with a
    # dedicated CA/certificate. The default anonymous probe never sends a password.
    binding = os.environ.get("FREEFALL_OPENCODE_AUTH_ORIGIN")
    if not binding:
        return origin, None, True
    ca = os.environ.get("FREEFALL_OPENCODE_CA_FILE")
    if opencode_origin(binding) != origin or not origin.startswith("https://") or not ca:
        raise CatalogError("OpenCode: authenticated metadata requires the configured HTTPS origin and its dedicated CA")
    password = os.environ.get("OPENCODE_PASSWORD")
    if not password:
        raise CatalogError("OpenCode: authenticated metadata requires OPENCODE_PASSWORD, not an inference API key")
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cafile=ca)
    except (ValueError, OSError):
        raise CatalogError("OpenCode: cannot load the dedicated TLS trust anchor") from None
    return origin, httpx.BasicAuth("opencode", password), context


def metadata_models(cfg: Config, transport: httpx.BaseTransport | None = None) -> list[Model]:
    """GET only; fresh clients share neither cookies nor credentials with any other service."""
    origin, auth, verify = _connection(cfg)
    try:
        with httpx.Client(
            base_url=origin,
            timeout=5,
            trust_env=False,
            follow_redirects=False,
            auth=auth,
            verify=verify,
            transport=transport,
            headers={"accept": "application/json", "accept-encoding": "identity"},
        ) as client:
            deadline = time.monotonic() + 10

            def get(path: str) -> Any:
                client.cookies.clear()
                with client.stream("GET", path) as response:
                    if response.status_code != 200:
                        msg = " (server authentication, not an upstream API key)" if response.status_code == 401 else ""
                        raise CatalogError(f"OpenCode metadata: HTTP {response.status_code}{msg}")
                    if response.headers.get("content-encoding", "identity") != "identity":
                        raise CatalogError("OpenCode: unexpected compressed metadata")
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        if time.monotonic() > deadline:
                            raise CatalogError("OpenCode metadata exceeded the time limit")
                        if len(body) + len(chunk) > MAX_METADATA:
                            raise CatalogError("OpenCode metadata exceeds the size limit")
                        body.extend(chunk)
                    return json.loads(body)

            validate_info(get("/api/info"))
            return _models(get("/api/model"))
    except (httpx.HTTPError, ValueError, RecursionError):
        raise CatalogError("OpenCode: could not read V2 metadata from the configured server") from None
