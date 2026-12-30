# OpenCode development status — `dev`

Date: 2026-12-30. The mandatory baseline remains [FREEFALL-OPENCODE-ROADMAP-AUDITORIA.md](FREEFALL-OPENCODE-ROADMAP-AUDITORIA.md), preserved byte-for-byte from the audit. The historical source baseline is `548a00995765f6f5c8c3d8b6a3b9ddf98026ba88`. This status file is intentionally separate; it is not authority to relax the release gates in the roadmap.

## Implemented changes

| Area | Development status |
|---|---|
| Runtime, parser and diagnostic | Explicit `opencode:<providerID>/<id>` specification; strict loopback origin and separate Basic authentication for an explicitly verified HTTPS metadata origin; V2.7.0 metadata-only discovery; in-memory multimodal `/generate` and `/prompt` + SSE protocol implementation with a mock transport, bounded events and cleanup; schema verification tool. No OpenCode fallback. |
| Consent and privacy (P-01/02/03, B-CFG-04) | Consent keyed to the effective provider/checker after fallback, actual gateway, scope and route; split classification; reject unqualified OpenCode before capture, including MCP/handshake and old clients. No extra cloud auxiliary services by implication. |
| Planner/provider reliability (BRAIN-01–06, PY-1–4) | Stop/deadline, short replay/delta handling, AX context capability, token cost validation, provider accounting, choice isolation, duration and settle/recheck fixes. Existing OpenRouter route remains. |
| Platform (PL-1–7 + BENCH) | Metadata/frame freshness, capture lifecycle, color change detection, expanded task cap, speech marker text, bounded audio backlog/awaitable callbacks, and reject a fast benchmark with wrong/missing tasks. |
| Configuration (B-CFG-01–03) | Correct zero-cost model order, origin-scoped catalog cache and accurate CLI precedence/help. |
| macOS (MAC-B1–4) | Authorize reported destination before capture/state/input; diagnostic-only model selector and persisted identity; explicit unavailable-route behavior; draft/save and disclosure fixes. Tests added; real Mac validation remains necessary. |
| Rust (R-B1–4) | Accurate unknown/split route disclosure, scoped consent, no frame before verified route, session change checks and deferred Wayland capture; common synthetic route fixtures. OpenCode remains blocked for real desktop tasks. |

## Roadmap ticket ledger

| Ticket | Status | What remains |
|---|---|---|
| FF-01 | Implemented, targeted Python regressions | Real cross-platform consent smoke test before release. |
| FF-02 | Implemented in client code + Python gate | Compile and exercise actual macOS/Windows/Linux applications, not just synthetic client fixtures. |
| FF-03 | Implemented, targeted synthetic tests | Real platform end-to-end stop/capture timing. |
| FF-04 | Implemented, fixture and schema checks | Validate metadata against an independently qualified, dedicated live V2.7.0 server. |
| FF-05 | **Not qualified** | Establish verifiable process, plugin/tool permissions, credential and upstream boundaries on each OS; allocation, retention and redaction. Current adapter refuses real planning. |
| FF-06 | Implemented offline fixture | Opt-in real-runtime qualification with only synthetic data, in a dedicated isolated profile; not an actual model evaluation yet. |
| FF-07 | **NO-GO for Drive** | Demonstrate equivalence of system roles/history, output/token budgets, tool prevention, upstream identity, cancellation, stability and coordinate transformation. A successful fixture is not proof. |
| FF-08 | Protocol and SSE engine implemented for mock transport | Connect a qualified real runtime only after FF-05/07, verify bounded shutdown/retry/retention, no replay ambiguity. No production routing or action execution through OpenCode yet. |
| FF-09 | Implemented diagnostics/config/catalog/docs | Confirm real metadata/auth handling with approved dedicated runtime. |
| FF-10 | Implemented Swift changes and tests | Build/test on macOS and prove behavior on a Mac; do not mark GUI qualified just from static checking. |
| FF-11 | Implemented Rust changes and shared fixtures | Actual Windows and Linux desktop testing, packaging and final platform qualification. |
| FF-12 | Targeted offline tests and checks; no paid service | Full platform/CI and real model parity remain pending. |
| FF-13 | Implemented scoped bug fixes and targeted regressions | Continue platform tests and review; no claim all potential future bugs are eliminated. |
| FF-14 | Deferred by the roadmap | Optional Zen/Console, additional OpenCode versions and SDK require separate architecture and consent review. |

## Verify the current diagnostic

```bash
PYTHONPATH=src python -m freefall doctor --opencode-fixture opencode:fixture/demo-vision
```

Expected: `OpenCode 2.7.0 offline contract fixture passed. No inference, capture or desktop control.` This is deterministic and accesses no model or desktop. The metadata-only command `freefall models --provider opencode --vision` is explicit and may contact the operator's loopback server; check the main README for dedicated TLS authentication. A connection to a loopback server does not mean its model inference is on-device. Do not run `freefall run --dry-run` as a privacy diagnostic.

With the authoritative OpenAPI v2.7.0 file checked from the upstream source:

```bash
PYTHONPATH=src python scripts/check_opencode_contract.py /path/to/openapi.json
```

No API keys, model transcripts, real user captures, external inference, publishing to main, or changes to release/signing/workflow files were needed. The branch is development-only and is not a claim of completed production support.

## Verification in the development environment

- Python 3.12.16 with all pinned `pyproject.toml` dependencies, pytest 9.2.0: integrated run on 30 selected modules: **1,161 passed**, 11 blocked creating AF_UNIX sockets (`EPERM`). Expanded run on 40 modules, after the final Python fixes: **1,303 passed**, 11 of those previously blocked cases deselected, and 3 more blocked with the same socket restriction. These are not passing tests and were not disabled in the repository. No other failure type occurred in either integrated run. Suite-wide 17,300 baseline cases were collected, not executed as a whole.
- OpenCode diagnostic through actual Python CLI entrypoint succeeded. The 66 targeted contract tests passed; `scripts/check_opencode_contract.py` verified the exact upstream OpenAPI SHA-256 `49f93571eb6bb5e4974926a0f9b25da4c1150d37c61c6bbd03a820409abcc7b6`, with 11 synthetic HTTP exchanges and 8 SSE events matching the pinned schema.
- Ruff 0.17.6 check and format passed on the integrated code. The bitwise-preserved historical audit is excluded only from formatting/lint of archived illustrative snippets; source lint remains enabled. `make ci-swift-lint` passed. The Swift team's static parser found no syntax errors in 14 modified Swift files, but a Mac compiler and native Swift test runner were unavailable here.
- Source regression tests and fake fixtures never use real screen, microphone or keyboard. Runtime OpenCode, paid providers and customer accounts were not invoked.
- Rust pinned 1.98.1: client-core harness 194 tests (121 unit and 73 integration), protocol 10, Windows crate 169 on Linux, Linux crate 113 on Linux. These include fake/synthetic paths; conditional paths in the harness and non-native Windows execution are not hardware certification. Windows x86_64-pc-windows-msvc `cargo check --locked -p freefall-windows --all-targets` passed. The 11 brain E2E tests were explicitly executed against a Python brain with fake model and desktop backends (rather than relying on their optional skip path); the Rust team's run passed all 11.
- The integrated branch was additionally exercised with the compiled pinned Rust brain E2E binary and the final Python sources (`PYTHONPATH` pointing to integrated `dev`, isolated HOME and fake model/desktop): **11 passed, 0 failed** (52.92 s). This verifies the cross-language path without hardware.

## FF-14 development decision — standalone text only

Keep Go separate from V2 and the planner. Explicit per-call destination, fixed Go Chat Completions endpoint and independent key, or authenticated loopback V2 experimental stateless text generation after model validation. The text command sends only manually supplied input. No Drive qualification. Four mock routing tests and the offline vision fixture passed. Live endpoints, desktop and full CI unverified.

## Visual evaluation on feat/opencode-server-go

The standalone visual test adds two experimental Provider implementations connected to Brain, SafetyGate and an in-memory Executor. It supersedes the metadata-only description above for this explicit generated task. Live desktop routes remain closed. Go evaluation targets kimi-k3 only. Server uses /generate, never /prompt on a real connection. The combined V2 prompt cannot preserve system role isolation and post-generation token checks cannot cap upstream billing.

Linux Python 3.12: 165 passed across test_opencode_contract, test_opencode_text, test_opencode_vision, test_commands and test_brain (6 subtests, one dependency warning). 100 additional randomized HTTP mock runs passed, 50 per route. Offline CLI fixture and Ruff checks passed. No real credentials, authenticated server, native desktop, live model, full CI or OS isolation certification. This is not release qualification.

## Go model selection and live inference

The standalone command now defaults to opencode-go:deepseek-v4.1-flash (DeepSeek V4.1 Flash 1214). Both modes accept an explicit Go chat ID. The visual route checks the response model against the selected ID. No change to the normal Freefall planner default or Drive qualification.

Live Go through an explicit environment HTTPS test transport: three randomized virtual targets hit with DeepSeek and one with Kimi K3. The Go text adapter also answered a synthetic coding question. No real desktop data. Xorg could not start because AF_UNIX sockets were unavailable. Server inference and native input remain unverified. Five Python test modules passed (167 tests, six subtests, one dependency warning). Ruff passed on changed Python files.

## Dedicated X11 live input check

Install python-xlib and use an empty isolated 24-bit Xorg display with XTEST and no personal applications. With DISPLAY and XAUTHORITY set, run `freefall opencode --send-to go --x11-test`. This sends one test window JPEG and the planner context to Go and injects one left click on the disposable display. It moves the pointer. Do not use a shared display. For offline regression use `FREEFALL_TEST_X11=1 pytest tests/test_opencode_x11.py` separately from other live tests.

DeepSeek V4.1 Flash 1214 via Go, explicit environment HTTPS transport, Xorg dummy driver with authenticated TCP in an isolated environment: three randomized targets hit, paired XTEST events and green pixel verified. The dedicated X11 regression passed separately, as did the other 167 tests. No general Drive qualification, user desktop, native Windows/macOS or OpenCode Server live operation.

## Windows keyboard and window focus qualification

On an isolated interactive Windows desktop with Python 3.12, Tk and Freefall installed, set OPENCODE_GO_API_KEY privately and run `freefall opencode --send-to go --windows-test`. This uses seven billed requests by default with DeepSeek V4.1 Flash. Keep the desktop clear, do not use the mouse or keyboard during the run, and use Esc in the test windows to stop. The test constructs the two forms locally and sends synthetic renderings based on verified widget state. Never sends a desktop screenshot.

The Windows backend injects clicks, Unicode text and Tab. Before each operation the harness checks the expected command and local gate. It verifies field values and keyboard focus after each step. The final focus must be back in the first window. The normal desktop, other applications and MCP remain unqualified. This does not change the default planner for unrelated tasks.

Live Go on Linux completed seven actions with synthetic images and an in-memory executor. The replay test uses the resulting commands. Run `FREEFALL_WINDOWS_INPUT_TEST=1` in the environment of a dedicated Windows runner with `python -m pytest tests/test_opencode_windows.py` to verify SendInput offline. Do not run alongside other live input tests. The six targeted Linux modules reported 173 passed, one platform skip and one warning.

## CLI environment loading

The CLI loads API keys and FREEFALL_ settings before argument parsing and redaction setup. Existing environment entries win. Targeted Python checks: 86 passed, native Windows test skipped. No credentials or network inference used.

## Interactive launcher

Run `freefall app` from the editable install with Tk enabled. Go defaults to independent text questions. Desktop preview and control delegate to the normal run CLI with an explicitly entered qualified visual provider and local decider. Keep PowerShell open for consent and results. OpenCode desktop restrictions still apply. Linux Tk 8.6 smoke test with simulated reply passed. Native Windows UI unverified.
