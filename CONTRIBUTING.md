# Contributing to `EreOn`

Thank you for contributing to `EreOn`.

## Guidelines

1. **Keep EreOn Thin:** domain logic belongs in standalone `Sysruna/*` repositories, not inside EreOn.
2. **English-First Documentation:** write primary docs, schemas, comments, and commit messages in English for ecosystem consistency.
3. **Contract First:** propose cross-service changes under `contracts/` with matching validation updates in `scripts/validate_contracts.py` and `tests/`.
4. **Zero Private Leaks:** never commit tokens, credentials, personal domains, private IPs, or internal identifiers.
5. **Apache-2.0 & DCO:** sign off every commit with `git commit -s` (DCO 1.1).

## Local validation

```bash
python3 scripts/validate_contracts.py
python3 -m unittest discover -s tests -v
```

## Pull request checklist

- [ ] `scripts/validate_contracts.py` passes with zero errors
- [ ] Unit tests pass locally and CI is green
- [ ] Documentation matches `docs/SERVICE_STANDARD.md`
- [ ] No secrets, PII, or internal endpoints added
- [ ] Commit signed off with DCO (`git commit -s`)
