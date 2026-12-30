<p align="center">
  <img src="./assets/banner.svg" alt="ereon — Thin Fault-Isolated MSA Orchestrator" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/Sysruna/ereon/actions/workflows/ci.yml"><img src="https://github.com/Sysruna/ereon/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://github.com/Sysruna/ereon/releases/tag/v1.3.0"><img src="https://img.shields.io/badge/Release-v1.3.0-6366f1?style=flat-square" alt="Release v1.3.0" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-3b82f6?style=flat-square" alt="Apache-2.0" /></a>
  <a href="./llms.txt"><img src="https://img.shields.io/badge/AI%20Index-llms.txt-22d3ee?style=flat-square" alt="llms.txt" /></a>
  <a href="https://www.sysruna.com/oss/ereon"><img src="https://img.shields.io/badge/Portal-sysruna.com%2Foss%2Fereon-0ea5e9?style=flat-square" alt="Portal" /></a>
</p>

# EreOn

[Korean (`README.ko.md`)](./README.ko.md) · [Agent Spec (`llms.txt`)](./llms.txt) · [Full Context (`llms-full.txt`)](./llms-full.txt) · [Showcase](https://www.sysruna.com/oss/ereon)

> **Thin, open-source MSA orchestrator and dual-mode UI for AI agent teams** — composing standalone [`Sysruna`](https://github.com/Sysruna) microservices over unified HTTP REST and MCP contracts.

[![CI](https://github.com/Sysruna/ereon/actions/workflows/ci.yml/badge.svg)](https://github.com/Sysruna/ereon/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

## Why EreOn?

AI agent platforms tend to collapse into brittle monoliths that bundle authentication, secret storage, browser control, model routing, and team workflows inside a single codebase. **EreOn** takes the opposite approach:

- **Razor-thin shell**: EreOn owns only the service registry, API/BFF gateway contract, event fan-out, and dual-mode UI. It never re-implements domain logic that belongs in a standalone service.
- **Dual-mode UX**:
  - **Default Mode (Mobile WebApp)** — single-timeline chat, live task status, personal `.md` notes, and one-tap approval/OTP cards.
  - **Expert Mode (PC Workspace)** — multi-panel hub with feed/inbox, agent handoffs, QA/analysis boards, vault admin, roles/policies, schedules, and document trees.
- **Standalone-first services**: Every building block runs independently without EreOn and exposes a standardized HTTP + MCP contract (`/.well-known/sysruna-service.json`).
- **Contract-first & vendor-neutral**: Draft 2020-12 JSON Schemas, `RFC 9457` Problem Details, `UFQ-ID` headers, and zero-echo redaction by default.

## Architecture Overview

```mermaid
flowchart TB
  subgraph UI["EreOn Dual-Mode UI (Thin Shell)"]
    MOB["Default Mode\nMobile Timeline · 1-Tap HITL · Docs"]
    PC["Expert Mode\nFeed · Handoff · QA Boards · Vault Admin"]
  end

  GW["EreOn Gateway / BFF\nService Registry · UFQ-ID · SSE · RFC 9457"]

  subgraph PUB["Sysruna Public Microservices (Apache-2.0)"]
    UFQ["ufq-id\nIdentity Ratchet"]
    SAFE["safedok\nShared Encrypted Vault"]
    ROLE["rolemd\nROLE.md Compiler"]
    VEST["vestmd\nJIT Policy Guard"]
    SYNC["syncdok\nDocking & Ephemeral Drop"]
    FIVE["fromfive\n5m Zero-Token Staff"]
    LEO["leowser\nBrowser Agent + Tor"]
    APIS["agentapis\nAPI / MCP / x402 Catalog"]
    VRK["vroker\nNon-Custodial Escrow Spec"]

    WAY["wayve\nToS-Safe Router Adapter"]
    KAG["kaged\nIsolated Exec Runner"]
    KNK["knokup\nHITL / OTP Broker"]
    RLP["relaypad\nRelay QA & Work Board"]
  end

  MOB --> GW
  PC --> GW
  GW --> PUB
```

## Service Ecosystem

### Published Open-Source Services (`Sysruna/*`)

| Service | Layer | Responsibility | Contract Status |
| :--- | :--- | :--- | :--- |
| [`ufq-id`](https://github.com/Sysruna/ufq-id) | Identity & Transport | Post-quantum `ML-KEM-768` TOFU, `BLAKE3` one-time identifiers (`ufq1_...`), and replay-safe CAS verification | Public (`Apache-2.0`) |
| [`safedok`](https://github.com/Sysruna/safedok) | Secrets | Zero-disk, RBAC-gated shared encrypted vault (`AES-256-GCM`), TOTP 2FA unlock, D-7/D-1 expiry webhooks, MCP/HTTP | Public (`Apache-2.0`) |
| [`rolemd`](https://github.com/Sysruna/rolemd) | Governance | Canonical `ROLE.md` job profiles (`ISCO-08` / `ISIC Rev. 5`), statutory overlays, and `SKILL.md` / `AGENTS.md` compiler | Public (`Apache-2.0`) |
| [`vestmd`](https://github.com/Sysruna/vestmd) | Runtime Authority | Session-scoped `VEST.md` policy engine, OpenID AuthZEN 1.0, DPoP binding, AST/SSRF guards, O(1) revocation | Public (`Apache-2.0`) |
| [`agentapis`](https://github.com/Sysruna/agentapis) | Tool Discovery | Curated registry of agent-friendly APIs, MCP servers, and x402 endpoints with CI health checks | Public (`Apache-2.0`) |
| [`syncdok`](https://github.com/Sysruna/syncdok) | Docking | ToS-safe multi-agent room docking heterogeneous CLIs/APIs to one owner plus burn-on-read secret handoff | Public (`Apache-2.0`) |
| [`fromfive`](https://github.com/Sysruna/fromfive) | Personal Runtime | 0-token 5-minute watch daemon (`GET /v2/pulse`), hard cost circuit breakers, and EU AI Act Art. 50 notices | Public (`Apache-2.0`) |
| [`leowser`](https://github.com/Sysruna/leowser) | Browser Execution | Self-hosted Playwright browser agent with optional Tor routing, zero-token playbooks, PII redaction, safe A2UI | Public (`Apache-2.0`) |
| [`vroker`](https://github.com/Sysruna/vroker) | Settlement Protocol | Non-custodial `VROKER.md` protocol for paid, volunteer, and credit tasks with deterministic verification release | Public (`Apache-2.0`) |

| [`wayve`](https://github.com/Sysruna/wayve) | Routing | ToS-safe, zero-secret LLM router adapter with `safedok` late binding, failure-hiding UX, and pluggable upstreams | Public (`Apache-2.0`) |
| [`kaged`](https://github.com/Sysruna/kaged) | Execution | Fail-closed isolated command/code runner with `argv` guards, resource/fork limits, and redacted receipts | Public (`Apache-2.0`) |
| [`knokup`](https://github.com/Sysruna/knokup) | HITL | Multi-channel 1-Tap approval and AES-256-GCM zero-trace one-shot 2FA/OTP/CAPTCHA broker | Public (`Apache-2.0`) |
| [`relaypad`](https://github.com/Sysruna/relaypad) | Collaboration | Multi-agent relay QA board with cross-family team rotations, 10m timeout handoffs, milestones, and docs tree | Public (`Apache-2.0`) |
| [`toolskim`](https://github.com/Sysruna/toolskim) | Tool Discovery | Hybrid BM25 + multilingual vector + RRF (`k=60`) Tool RAG (`>=80%` schema compression) | Public (`Apache-2.0`) |
| [`memseal`](https://github.com/Sysruna/memseal) | Memory | Scoped long-term memory store with JCS-bound share approvals and TTL governance | Public (`Apache-2.0`) |
| [`sigpass`](https://github.com/Sysruna/sigpass) | Identity | Poppy `1.0` pairwise unlinkable session (`pp_*`), A2A `v1.0.1` JWS identities | Public (`Apache-2.0`) |
| [`clearsip`](https://github.com/Sysruna/clearsip) | Voice Execution | Self-hosted voice & SIP control bridge with anti-spoofing guards | Public (`Apache-2.0`) |
| [`brefin`](https://github.com/Sysruna/brefin) | Alerts | Unified one-way notification & alert deduplication hub (SMTP/Telegram/Web Push/Webhook) | Public (`Apache-2.0`) |
| [`gorigate`](https://github.com/Sysruna/gorigate) | Runtime Security | Dual-plane provenance-grounded runtime security & forensic hold sidecar (`195MB` budget, Fast-Path `<=2ms`) | Public (`Apache-2.0`) |
| [`cellvane`](https://github.com/Sysruna/cellvane) | Execution | Grid-level spatiotemporal weather and telemetry indexing engine | Public (`Apache-2.0`) |
| [`siftdex`](https://github.com/Sysruna/siftdex) | Discovery | Structured web crawl extraction and clean markdown indexing service | Public (`Apache-2.0`) |
| [`spanproof`](https://github.com/Sysruna/spanproof) | Governance | Agent trace evaluation, citation proof, and regression grading engine | Public (`Apache-2.0`) |
| [`mimeroom`](https://github.com/Sysruna/mimeroom) | Execution | Lightweight avatar stage, viseme timeline, and session cue coordinator | Public (`Apache-2.0`) |
| [`podtap`](https://github.com/Sysruna/podtap) | Execution | App runtime intent gateway and stateless commerce action scaffold | Public (`Apache-2.0`) |
| [`keyhelm`](https://github.com/Sysruna/keyhelm) | Execution | Zero-dependency KVM/VNC session broker with fenced leases, human takeover, and MCP routing | Public (`Apache-2.0`) |

All 29 registered downstream standalone `Sysruna` microservices (26 total including `ereon`) are published publicly under `Apache-2.0` and wired into [`registry/services.example.json`](registry/services.example.json).

## Standardized Service Contract

Every service plugged into EreOn conforms to [`docs/SERVICE_STANDARD.md`](docs/SERVICE_STANDARD.md):

1. **Manifest discovery**: `GET /health` and `GET /.well-known/sysruna-service.json` validated by [`contracts/service-manifest.schema.json`](contracts/service-manifest.schema.json).
2. **Standard headers**: `X-UFQ-ID`, `X-UFQ-Session`, `X-Request-Id`, and `X-AI-Generated`.
3. **Unified errors**: `RFC 9457` Problem Details JSON (`type`, `title`, `status`, `detail`, `code`).
4. **Dual interface**: HTTP REST (`/v1/...`) for UI/BFF plus MCP (`tools/list`, `tools/call`) with `redactPreview: true` by default.
5. **Graceful degradation**: Services are optional and decoupled; disabling one service only disables its corresponding capability.

## Repository Structure

```text
ereon/
├─ README.md                              # Overview and ecosystem map
├─ docs/
│  ├─ ARCHITECTURE.md                     # Thin shell, dual-mode UX, and MSA boundaries
│  └─ SERVICE_STANDARD.md                 # Mandatory HTTP/MCP contract for plugged-in services
├─ contracts/
│  ├─ service-manifest.schema.json        # Draft 2020-12 schema for service manifests
│  └─ ufq-id-webhook.schema.json          # Draft 2020-12 schema for mention webhook triggers
├─ registry/
│  └─ services.example.json               # Example registry mapping published & staging modules
├─ deploy/
│  └─ docker-compose.example.yml          # Reference deployment topology (core & full profiles)
├─ scripts/
│  └─ validate_contracts.py               # Contract, hygiene, and leak validation CLI
└─ tests/
   └─ test_contracts.py                   # Automated validation tests
```

## Quickstart & Validation

```bash
python3 scripts/validate_contracts.py
python3 -m unittest discover -s tests -v

# Start the runnable thin gateway & dual-mode UI MVP (http://127.0.0.1:8080)
python3 -m gateway.cli serve --host 127.0.0.1 --port 8080
```

See [`deploy/docker-compose.example.yml`](deploy/docker-compose.example.yml) for composing services locally with Docker Compose profiles.

## Governance & Security

- **License**: [Apache License 2.0](LICENSE)
- **Security disclosures**: See [SECURITY.md](SECURITY.md)
- **Contributing**: DCO 1.1 sign-off required (`git commit -s`) — see [CONTRIBUTING.md](CONTRIBUTING.md)
- **Code of Conduct**: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- **AI Index**: [`llms.txt`](llms.txt)

## Agent-Native Control Plane Reference Loop (`v0.2.2`)

`POST /v1/loop/execute` (and AG-UI 1.0 SSE `POST /v1/loop/stream`) executes the deterministic 6-stage control-plane loop:
1. `memseal.recall` — clean bi-temporal context recall
2. `toolskim.retrieve` — hybrid BM25 + multilingual vector + RRF (`k=60`) tool discovery (`>=80%` schema compression)
3. `vestmd` `/access/v1/evaluation` — OpenID AuthZEN 1.0 evaluation with sender-constrained RFC 9449 Ed25519 `DPoP`
4a. `gorigate` `/v1/guardian/evaluate` — Fail-Closed Fast-Path (`<= 2ms`) OWASP ACS / MCP `2026-07-28` header gate
4b. `kaged` `/v1/exec` + `toolskim` 100-line context slice
5. `v0.2.2` `receipt.schema.json` RFC 8785 JCS verification
6. `memseal.remember` — Pre-Memory PII Gate + `tool_receipt_id` provenance writeback

<!-- sysruna-ecosystem-v022 -->
## Sysruna Agent-Native Control Plane (31 Modular Repositories)

Every module in the **[Sysruna](https://github.com/Sysruna)** ecosystem is **100% standalone**, vendor-neutral, licensed under **Apache-2.0**, and shares **byte-pinned `v0.2.2` Draft 2020-12 JSON Schema contracts**, **RFC 9457 Problem Details**, and **stateless MCP `2026-07-28`**. Compose any subset independently or orchestrate **29 registered downstream services** behind [`Sysruna/ereon`](https://github.com/Sysruna/ereon) (`factscan` incubates Stage-1 inside `siftdex`).

- **Identity & Secrets**: [`ufq-id`](https://github.com/Sysruna/ufq-id) · [`safedok`](https://github.com/Sysruna/safedok) · [`sigpass`](https://github.com/Sysruna/sigpass)
- **Governance, Evaluation, Grants & Discovery**: [`rolemd`](https://github.com/Sysruna/rolemd) · [`vestmd`](https://github.com/Sysruna/vestmd) · [`agentapis`](https://github.com/Sysruna/agentapis) · [`toolskim`](https://github.com/Sysruna/toolskim) · [`gorigate`](https://github.com/Sysruna/gorigate) · [`spanproof`](https://github.com/Sysruna/spanproof) · [`seednow`](https://github.com/Sysruna/seednow) · [`factscan`](https://github.com/Sysruna/factscan)
- **Memory, Kinship & Routing**: [`memseal`](https://github.com/Sysruna/memseal) · [`wayve`](https://github.com/Sysruna/wayve) · [`fromfive`](https://github.com/Sysruna/fromfive) · [`folkdex`](https://github.com/Sysruna/folkdex)
- **Execution, Browser, Voice, KVM, Spatial & Alerts**: [`kaged`](https://github.com/Sysruna/kaged) · [`leowser`](https://github.com/Sysruna/leowser) · [`clearsip`](https://github.com/Sysruna/clearsip) · [`knokup`](https://github.com/Sysruna/knokup) · [`brefin`](https://github.com/Sysruna/brefin) · [`cellvane`](https://github.com/Sysruna/cellvane) · [`siftdex`](https://github.com/Sysruna/siftdex) · [`keyhelm`](https://github.com/Sysruna/keyhelm) · [`tiltmo`](https://github.com/Sysruna/tiltmo)
- **Orchestration, Stage, Intents, Intake & Settlement**: [`ereon`](https://github.com/Sysruna/ereon) · [`syncdok`](https://github.com/Sysruna/syncdok) · [`relaypad`](https://github.com/Sysruna/relaypad) · [`vroker`](https://github.com/Sysruna/vroker) · [`mimeroom`](https://github.com/Sysruna/mimeroom) · [`podtap`](https://github.com/Sysruna/podtap) · [`askbay`](https://github.com/Sysruna/askbay)

Indexes: [Portal (`www.sysruna.com/oss`)](https://www.sysruna.com/oss) · [Org Profile](https://github.com/Sysruna) · [OSS Benchmarks](https://github.com/Sysruna/.github/blob/main/docs/OSS_BENCHMARKS.md) · [`llms.txt`](https://www.sysruna.com/llms.txt) · [`llms-full.txt`](https://www.sysruna.com/llms-full.txt)
<!-- /sysruna-ecosystem-v022 -->

## RFC-001 (v2) Dual-Mode UX & 4-Stage Themes (`v1.3.0`)

- `GET /v1/themes` & `GET /v1/themes/{theme_id}`: serves `minimal-assistant`, `classic-messenger`, and `retro-buddy` theme manifests.
- `POST /v1/friends/onboard`: atomic 4-step onboarding (`sigpass` -> `rolemd` -> `vestmd` -> `syncdok`) with rollback metadata.
- `POST /v1/rooms/share`: coordinates `vestmd` policy evaluation, zero-leak `knokup` + `brefin` approval (`HTTP 202`), and JCS-bound `memseal` release.

---

Homepage: https://www.sysruna.com
