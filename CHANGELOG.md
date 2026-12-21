# Changelog — EreOn

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and [Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-22

### Added
- Zero-dependency thin BFF gateway (`gateway/`) exposing `/health`, `/.well-known/sysruna-service.json`, `/v1/services` (live health probing with graceful degradation), `/v1/events` (SSE heartbeat), and `RFC 9457` errors.
- Dual-mode responsive web shell (`apps/web/`) with Default Mobile Timeline and Expert PC Hub layout switch and strict CSP headers.
- Non-root `Dockerfile` and gateway unit tests (`tests/test_gateway.py`).

## [0.1.0] - 2026-12-21

### Added
- Initial public open-source release under Apache-2.0: Thin MSA orchestrator and dual-mode UI contract pack unifying standalone Sysruna services over HTTP/MCP.
- Community health files (`SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `CODEOWNERS`, `NOTICE`, `llms.txt`).
- GitHub Actions CI and DCO 1.1 check workflow (`.github/workflows/dco.yml`).
