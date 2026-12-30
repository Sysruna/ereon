# Security Policy — `EreOn`

[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/Sysruna/ereon/badge)](https://securityscorecards.dev/viewer/?uri=github.com/Sysruna/ereon)

## Reporting a vulnerability

Open a **private security advisory** on GitHub (Security → Advisories → Report a vulnerability).
Do not open a public issue or include exploit details in a pull request description.

Include the version or commit SHA, affected contract or deployment profile, reproduction steps,
actual behavior, and expected behavior.

| Stage | Target |
|---|---|
| Acknowledgement | 3 days |
| Triage and severity | 10 days |
| Fix or mitigation in `main` | 30 days (critical), 90 days (others) |
| Coordinated public disclosure | with the reporter, after a fix is available |

## Security guarantees

- **Contract-first isolation**: EreOn defines boundaries and schemas without embedding domain
  secrets, provider credentials, or runtime privileged logic inside the shell.
- **Fail-closed service standard**: plugged-in services default to deny on missing/invalid `UFQ-ID`,
  RBAC, or `VEST.md` policy checks, and default to `redactPreview: true` over MCP.
- **Loopback-by-default composition**: reference Docker Compose examples bind strictly to `127.0.0.1`
  and drop container capabilities where supported.

## In scope

- Schema or standard changes that weaken authentication, RBAC, redaction, or error sanitization.
- Secret, token, PII, or private endpoint leakage in contracts, docs, examples, or scripts.
- Unsafe default bindings or privilege escalation in reference deployment templates.

## Out of scope

- Vulnerabilities inside an individual downstream service (report privately on that service's repository).
- Operator misconfiguration exposing loopback services directly to the public internet without TLS and auth.

## Supported versions

| Version | Supported |
|---|---|
| `main` (`v0.1.x`) | yes |
