# AGENTS.md — Sysruna/ereon

Machine-readable guide for AI coding & orchestration agents working with `Sysruna/ereon` (`v1.3.0`, Apache-2.0).

## Discovery Endpoints (Unauthenticated, Read-Only)
- `GET /.well-known/sysruna-service.json` — Service manifest & contract versions (`0.2.2` base / `0.3.0` wire)
- `GET /llms.txt` — Machine-readable index
- `GET /v1/onboarding/capabilities` — All 29 registered MSA services (31 standalone public modules across the ecosystem), protocols & ToS Tiers `0/1/2`
- `POST /v1/onboarding/recommend` — Capability declaration -> deterministic module recommendation (`403` RFC 9457 for Tier 0)

## Hard Rules
- **Fail-Closed Stage 4a**: Keep `gorigate.guardian` strictly ahead of `kaged.exec` when `GORIGATE_URL` is configured.
- **Single Source of Truth**: Derive service metadata exclusively from `registry/services.example.json`.
- **Immutable Contracts**: Never modify `schemas/contracts/*` or `contracts.lock.json` (`0.2.2`).
- **Git Sign-Off**: All commits require DCO `Signed-off-by:` (`git commit -s`).

## Local Verification
```bash
python3 -m unittest discover -s tests -v
python3 scripts/validate_contracts.py
python3 tools/verify_contracts.py
```
