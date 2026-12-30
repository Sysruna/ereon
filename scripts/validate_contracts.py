#!/usr/bin/env python3
"""Validate EreOn JSON contracts, example registry entries, and English/public hygiene rules."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent

VALID_LAYERS = {
    "identity",
    "notifications",
    "secrets",
    "governance",
    "authority",
    "discovery",
    "docking",
    "runtime",
    "execution",
    "routing",
    "hitl",
    "collaboration",
    "settlement",
    "memory",
    "voice",
}
VALID_INTERFACES = {"http", "mcp", "cli", "spec", "a2a", "poppy"}
VALID_AUTH = {"ufq-id", "bearer", "totp", "dpop", "oauth2.1", "none"}
NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,48}$")
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+([+-][A-Za-z0-9.-]+)?$")
REPO_RE = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")
LEAK_RE = re.compile(
    r"(ereon\.internal|wgd85|vroker\.vercel\.app|brgr\.app|192\.168\.|gh[pousr]_[A-Za-z0-9]{20,}|vk_live_[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16})",
    re.IGNORECASE,
)


def validate_manifest(entry: Dict[str, Any]) -> List[str]:
    errs: List[str] = []
    required = ("name", "version", "status", "layer", "repository", "license", "interfaces", "healthPath", "authModes")
    for k in required:
        if k not in entry:
            errs.append(f"missing required field '{k}'")
    if errs:
        return errs

    if not NAME_RE.match(str(entry["name"])):
        errs.append(f"invalid name: {entry['name']!r}")
    if not SEMVER_RE.match(str(entry["version"])):
        errs.append(f"invalid version: {entry['version']!r}")
    if entry["status"] not in ("public", "staging"):
        errs.append(f"invalid status: {entry['status']!r}")
    if entry["layer"] not in VALID_LAYERS:
        errs.append(f"invalid layer: {entry['layer']!r}")
    if not REPO_RE.match(str(entry["repository"])):
        errs.append(f"invalid repository URL: {entry['repository']!r}")
    if not str(entry["healthPath"]).startswith("/"):
        errs.append("healthPath must start with '/'")
    if not entry["interfaces"] or not set(entry["interfaces"]).issubset(VALID_INTERFACES):
        errs.append(f"invalid interfaces: {entry['interfaces']!r}")
    if not entry["authModes"] or not set(entry["authModes"]).issubset(VALID_AUTH):
        errs.append(f"invalid authModes: {entry['authModes']!r}")
    return errs


def main() -> int:
    errors: List[str] = []

    # 1. Validate all JSON files under contracts/ and registry/
    json_files = sorted(list((ROOT / "contracts").rglob("*.json")) + list((ROOT / "registry").rglob("*.json")))
    if not json_files:
        errors.append("No JSON files found under contracts/ or registry/")
    for jf in json_files:
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid JSON in {jf.relative_to(ROOT)}: {exc}")
            continue
        if jf.parent.name == "contracts":
            sid = data.get("$id", "")
            if not sid.startswith("https://schemas.sysruna.com/ereon/"):
                errors.append(f"{jf.relative_to(ROOT)}: $id must use https://schemas.sysruna.com/ereon/ (got {sid!r})")

    # 2. Validate registry/services.example.json entries
    reg_path = ROOT / "registry" / "services.example.json"
    if reg_path.exists():
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        seen_names = set()
        for svc in reg.get("services") or []:
            nm = svc.get("name", "<unknown>")
            if nm in seen_names:
                errors.append(f"Duplicate service name in registry: {nm}")
            seen_names.add(nm)
            for e in validate_manifest(svc):
                errors.append(f"registry[{nm}]: {e}")

    # 3. Hygiene scan: zero Hangul in public English docs, zero internal/stale leaks
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file() or ".git" in p.parts or "__pycache__" in p.parts:
            continue
        if p.name in ("LICENSE", "validate_contracts.py", "test_contracts.py"):
            continue
        if p.suffix.lower() not in (".md", ".txt", ".json", ".yml", ".yaml", ".example", ".py"):
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        rel = p.relative_to(ROOT)
        if not p.name.endswith(".ko.md") and HANGUL_RE.search(txt):
            errors.append(f"{rel}: contains Hangul characters (primary docs must stay English)")
        m = LEAK_RE.search(txt)
        if m:
            errors.append(f"{rel}: contains disallowed identifier/token pattern {m.group(0)!r}")

    if errors:
        for e in errors:
            print("ERROR:", e, file=sys.stderr)
        return 1

    print(f"OK: validated {len(json_files)} JSON files and repository hygiene.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
