# EreOn Architecture

## Design Philosophy

EreOn is intentionally **thin**. It does not absorb execution loops, secret storage, browser automation, or policy evaluation into a single codebase. Instead, it separates concerns into three distinct planes:

1. **Experimental R&D Testbeds (Private / Fast Iteration)**
   - Rapidly test UX patterns, agent behaviors, routing heuristics, and workflows without freezing schemas prematurely.
2. **Standalone Microservices (`Sysruna/*` Public OSS)**
   - Once a capability proves valuable and forms a clean boundary, extract it into a standalone Apache-2.0 repository with its own tests, CI, Docker image, HTTP API, and MCP interface.
3. **EreOn Composition Shell (`Sysruna/ereon`)**
   - Unifies those standalone services behind a single discovery/gateway contract and a dual-mode web UI.

## Dual-Mode User Experience

| Mode | Target Device | Primary Workflow | Composed Services |
| :--- | :--- | :--- | :--- |
| **Default Mode (Mobile WebApp)** | Phone / Narrow Viewport | Single-timeline chat, active task progress, personal Markdown docs, one-tap approval/OTP cards | `ufq-id`, `safedok`, `freerouter`, `askgate`, `fromfive`, `leowser` |
| **Expert Mode (PC Workspace)** | Desktop / Wide Viewport | Multi-panel operations hub: team feed/inbox, handoffs, QA/analysis boards, vault admin, role/policy editors, schedules, document trees | All core services + `rolemd`, `vestmd`, `syncdok`, `agentapis`, `workdok`, `runbox`, `vroker` |

Both modes consume the same gateway API and SSE event stream; switching modes changes layout density and panel visibility rather than duplicating backend logic.

## Core Principles

- **Vendor-neutral**: Avoid coupling contracts to a single LLM vendor, cloud provider, or hosting platform.
- **Fail-closed & least privilege**: Default deny across authentication (`ufq-id`), secret access (`safedok`), and runtime tool execution (`vestmd`).
- **Contract-first**: Cross-service integration begins with Draft 2020-12 JSON Schemas under `contracts/`.
- **Graceful degradation**: If an optional service (for example, `leowser`) is offline or omitted from a deployment profile, the shell disables only that feature and keeps operating.
- **Zero-disk / zero-echo secrets**: Shared secrets never enter browser local storage, `.env` dumps, chat transcripts, or gateway logs.
- **Observable**: Every service exposes `/health`, structured request IDs, and explicit error payloads (`RFC 9457`).

## Deployment Profiles

- **`core` profile**: `ufq-id` + `safedok` + `syncdok` (minimal secure multi-agent docking & vault baseline).
- **`full` profile**: adds `rolemd`, `vestmd`, `agentapis`, `fromfive`, `leowser`, plus upcoming staging services (`freerouter`, `askgate`, `runbox`, `workdok`) as they graduate to public releases.

## Graduation Criteria (Staging → `Sysruna/*` Public)

Before any staging module graduates into `Sysruna` and joins EreOn's default `core`/`full` profiles:

1. Standalone execution with zero required EreOn runtime dependency.
2. Valid `/.well-known/sysruna-service.json` manifest matching [`contracts/service-manifest.schema.json`](../contracts/service-manifest.schema.json).
3. Canonical full `Apache-2.0` `LICENSE`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `.github/CODEOWNERS`, `llms.txt`, and green CI.
4. Automated secret, PII, and internal-identifier leak scan passing with zero hits.
5. Clear non-overlap boundary documented relative to all existing `Sysruna/*` repositories.
