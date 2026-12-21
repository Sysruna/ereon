# EreOn Service Standard (v0.1.0)

Every standalone microservice composed by EreOn implements these six baseline rules so the gateway and dual-mode UI can discover, authenticate, monitor, and invoke services uniformly.

## 1. Health & Service Manifest Discovery

- `GET /health` → HTTP `200` with `{ "ok": true, "service": "<name>" }`.
- `GET /.well-known/sysruna-service.json` → JSON object validated against [`contracts/service-manifest.schema.json`](../contracts/service-manifest.schema.json).

Required manifest fields:
- `name`: lowercase service slug matching the repository name (e.g. `safedok`, `leowser`).
- `version`: SemVer string (e.g. `0.1.0`).
- `status`: `"public"` or `"staging"`.
- `layer`: `"identity" | "secrets" | "governance" | "authority" | "discovery" | "docking" | "runtime" | "execution" | "routing" | "hitl" | "collaboration" | "settlement"`.
- `repository`: canonical HTTPS GitHub URL.
- `license`: SPDX identifier (`"Apache-2.0"` preferred).
- `interfaces`: array containing `"http"` and/or `"mcp"`.
- `healthPath`: defaults to `"/health"`.
- `authModes`: supported auth mechanisms (`"ufq-id"`, `"bearer"`, `"totp"`, `"none"`).

## 2. Standard HTTP Headers

| Header | Purpose |
| :--- | :--- |
| `X-UFQ-ID` | Rotating one-time or scoped agent identity (`Sysruna/ufq-id`) |
| `X-UFQ-Session` | Session binding header verified via `ufq-id` |
| `X-Request-Id` | Correlation ID propagated across gateway and downstream logs |
| `X-AI-Generated` | Machine-readable AI output disclosure (`Sysruna/fromfive` / EU AI Act Art. 50) |

## 3. Unified Error Format (`RFC 9457`)

Return `application/problem+json` (or JSON containing the same fields) on errors:

```json
{
  "type": "https://schemas.sysruna.com/errors/forbidden",
  "title": "Forbidden",
  "status": 403,
  "detail": "Access denied by RBAC policy",
  "code": "forbidden"
}
```

Never leak stack traces, secret values, bearer tokens, or internal filesystem paths in error bodies.

## 4. Dual Interface (HTTP + MCP)

- **HTTP REST (`/v1/...`)**: for BFF gateways, automation scripts, and UI panels. Set `Cache-Control: no-store` on sensitive responses.
- **MCP (`tools/list`, `tools/call`)**: for autonomous agents. Default to `redactPreview: true` whenever a tool touches credentials, tokens, or PII so plaintext never enters LLM transcripts.

## 5. Contract Pinning

Cross-service payloads are defined in Draft 2020-12 JSON Schema files under `contracts/` and validated in CI before merge.

## 6. Standalone-First Packaging

Each service ships with:
- Zero hard dependency on EreOn running.
- Full canonical `Apache-2.0` `LICENSE`, `README.md`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `.github/CODEOWNERS`, `llms.txt`.
- Non-root container guidance (`Dockerfile` / `docker-compose.example.yml`) and `.env.example` with placeholders only.
