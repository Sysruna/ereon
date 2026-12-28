import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import validate_contracts as vc  # noqa: E402
from gateway.registry import ServiceRegistry  # noqa: E402
from gateway.steering_compiler import compile_steering_update  # noqa: E402


class LabsMsaOverlayTests(unittest.TestCase):
    def test_labs_registry_manifests_valid(self) -> None:
        raw = json.loads((ROOT / "registry" / "services.labs.example.json").read_text(encoding="utf-8"))
        self.assertEqual(len(raw["services"]), 5)
        for svc in raw["services"]:
            self.assertEqual(vc.validate_manifest(svc), [], f"invalid: {svc['name']}")

    def test_overlay_merges_19_plus_5_equals_24(self) -> None:
        base_reg = ServiceRegistry(ROOT / "registry" / "services.example.json")
        self.assertEqual(len(base_reg.list_services()), 19)
        merged = ServiceRegistry(
            ROOT / "registry" / "services.example.json",
            extra_registry_path=ROOT / "registry" / "services.labs.example.json",
        )
        names = [s["name"] for s in merged.list_services()]
        self.assertEqual(len(names), 24)
        for lab in ("geometeo", "crawldex", "evaltrace", "vrmstage", "applot"):
            self.assertIn(lab, names)

    def test_steering_compiler(self) -> None:
        res = compile_steering_update("Please inspect only (read-only) before continuing")
        self.assertEqual(res["action"], "steer")
        self.assertIn("read_only", res["constraints"])
        self.assertIn("no_secret_echo", res["constraints"])
        halted = compile_steering_update("abort immediately")
        self.assertEqual(halted["action"], "halt")


if __name__ == "__main__":
    unittest.main()
