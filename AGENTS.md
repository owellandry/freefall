# Freefall development instructions

The owner has designated [the OpenCode integration and audit roadmap](docs/FREEFALL-OPENCODE-ROADMAP-AUDITORIA.md) as the mandatory engineering baseline for work on `dev`. Read its master decisions, relevant chapters, and acceptance gates before modifying code. The line references in that document refer to `548a00995765f6f5c8c3d8b6a3b9ddf98026ba88`; locate the corresponding symbols in the current tree rather than applying stale line offsets. Keep the roadmap unchanged as historical evidence and record progress in [the separate dev status ledger](docs/OPENCODE-DEV-STATUS.md).

- Preserve existing OpenRouter behavior and the Freefall action/consent gate. OpenCode is an opt-in, version-qualified backend: no implicit fallback, tool delegation, or assumption of local inference. Do not enable real desktop control until the documented acceptance gates are demonstrated.
- Implement independent fixes with regression tests; do not claim passing tests or platform verification not actually performed. Use synthetic fixtures, no actual user screenshots or provider credentials, and respect CONTRIBUTING.md.
- Keep `main` untouched during this development work. Integrate only reviewed changes into `dev`.
