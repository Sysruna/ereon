"""Unit tests for EreOn contracts, registry entries, and repository hygiene."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import validate_contracts as vc  # noqa: E402


class EreOnContractsTest(unittest.TestCase):
    def test_validate_script_passes(self) -> None:
        self.assertEqual(vc.main(), 0)

    def test_registry_covers_public_and_staging(self) -> None:
        reg = json.loads((ROOT / "registry" / "services.example.json").read_text(encoding="utf-8"))
        names = {s["name"] for s in reg["services"]}
        expected_public = {
            "ufq-id", "safedok", "rolemd", "vestmd", "agentapis", "syncdok", "fromfive", "leowser", "vroker",
            "wayve", "kaged", "knokup", "relaypad",
        }
        self.assertTrue(expected_public.issubset(names))
        statuses = {s["name"]: s["status"] for s in reg["services"]}
        for nm in expected_public:
            self.assertEqual(statuses[nm], "public")

    def test_manifest_validator_rejects_bad_entry(self) -> None:
        bad = {
            "name": "INVALID_NAME",
            "version": "not-semver",
            "status": "unknown",
            "layer": "nope",
            "repository": "http://insecure.example/repo",
            "license": "Apache-2.0",
            "interfaces": [],
            "healthPath": "health",
            "authModes": ["magic"],
        }
        errs = vc.validate_manifest(bad)
        self.assertGreaterEqual(len(errs), 5)


if __name__ == "__main__":
    unittest.main()
