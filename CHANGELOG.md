# Changelog — EreOn


## [Unreleased]

- RFC-001 Phase 4 security hardening (`gateway/onboarding.py`): reject non-approved decisions or invalid `sha256:` digests (`403 invalid_share_approval`), filter/block unapproved extra artifacts on redeem (`403 unapproved_artifact`), enforce `I1` missing-room fail-closed (`400`) and defense-in-depth `I2` approval requirement even if upstream returns `allow: true`.
- Added Phase 4 red-team test suite (`tests/test_rfc001_redteam.py`, 6 adversarial scenarios; `unittest` 20/20 OK).
- Added agent-readable `DESIGN.md` companion to `contracts/theme-manifest.schema.json`.

## [1.3.0] - 2026-12-24

- Implemented RFC-001 (v2) Dual-Mode UX and 4-stage modular theme engine (`gateway/themes.py`, `GET /v1/themes`, `GET /v1/themes/{id}`).
- Added 3 built-in declarative theme packs: `minimal-assistant`, `classic-messenger`, and `retro-buddy` under `apps/web/themes/`.
- Added atomic 4-step friend onboarding (`POST /v1/friends/onboard`: `sigpass` -> `rolemd` -> `vestmd` -> `syncdok`) and cross-room share coordinator (`POST /v1/rooms/share`).
- Added headless store + instant theme switcher in `apps/web/{index.html,style.css,app.js}` with zero reload.
- Synced all 5 RFC-001 (v2) `v0.3.0` wire schemas into `schemas/contracts/contracts.lock.json` (base `0.2.2` locked intact).

## [1.2.0] - 2026-12-22
- Added per-service fault isolation (`gateway/resilience.py`): 3-state circuit breakers, concurrency bulkheads, bounded timeouts/retries, and `IdempotencyCache`.
- Added graceful degradation for `toolskim` (fallback safe tool list + local 100-line slice), `memseal` (stateless mode), and `sigpass` (feature disable).
- Updated all 17 service bindings to graduated public `Sysruna` repos (`toolskim`, `memseal`, `sigpass`, `clearsip`). Added `GET /ready` and `GET /v1/resilience`.


All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-22

### Added
- Production BFF proxy (`/v1/proxy/<service>/*`) with strict service allowlist, path-traversal guard, `X-Request-Id` propagation, and upstream token injection.
- Live `POST /v1/chat` routed through `Sysruna/wayve` (`X-AI-Generated: true`).
- Concurrent `ThreadPoolExecutor` 13-service health telemetry with per-service latency.
- Full interactive Dual-Mode Workspace (`apps/web/`): Mobile Timeline (`wayve` chat + `knokup` 1-Tap/zero-trace OTP + `relaypad` optimistic-locked `.md` editor) and Expert PC Hub (`relaypad` cross-family QA board, `kaged` isolated runner, `safedok`/`wayve` ToS inspector, `rolemd`/`agentapis`/`ufq-id` explorer).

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
