# SPDX-License-Identifier: Apache-2.0
"""Integration tests for EreOn Stage 4a gorigate Fail-Closed Fast-Path guardian."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gateway.loop import ReferenceLoopOrchestrator
from gateway.registry import ServiceRegistry
from gateway.resilience import CircuitBreakerRegistry, DEFAULT_SERVICE_TIMEOUTS


class _StubLoop(ReferenceLoopOrchestrator):
    def __init__(self, registry, breakers, responses):
        super().__init__(registry, breakers=breakers)
        self._responses = responses
        self.called = []

    def _call_service_json(self, service, url, *, method="POST", body=None, headers=None, trace_id="", extra_timeout=0.0, **_kwargs):
        self.called.append((service, url))
        fn = self._responses.get(service)
        if fn is None:
            return 200, {}
        return fn(url, body or {})


def _make_registry(endpoints):
    return ServiceRegistry(ROOT / "registry" / "services.example.json", endpoints=endpoints)


class GorigateGuardianIntegrationTest(unittest.TestCase):
    def test_registry_includes_gorigate_and_timeout(self) -> None:
        reg = _make_registry({"gorigate": "http://127.0.0.1:8800"})
        svc = reg.get_service("gorigate")
        self.assertIsNotNone(svc)
        self.assertEqual(svc["layer"], "governance")
        self.assertEqual(svc["healthPath"], "/health")
        self.assertEqual(svc["mcpEndpoint"], "/mcp")
        self.assertIn("gorigate", DEFAULT_SERVICE_TIMEOUTS)
        self.assertEqual(DEFAULT_SERVICE_TIMEOUTS["gorigate"], 2.0)

    def _base_responses(self, gorigate_fn):
        return {
            "vestmd": lambda u, _b: (
                (200, {"vest_token": "vt_stub_123"}) if "/vest/issue" in u else
                (200, {"verified": True, "ok": True}) if "verify" in u else
                (200, {
                    "decision": True,
                    "context": {
                        "policy_urn": "urn:x-sysruna:policy:vestmd/vest-github-code-pr@0.2.2",
                        "policy_digest": "sha256:" + "a" * 64,
                    },
                })
            ),
            "gorigate": gorigate_fn,
            "kaged": lambda _u, _b: (
                200,
                {
                    "exitCode": 0,
                    "receipt_id": "rcpt_kaged_1",
                    "durationMs": 4,
                    "stdout": "ok\n",
                    "stderr": "",
                    "receipt": {
                        "receipt_id": "rcpt_kaged_1",
                        "receipt_version": "0.2.2",
                        "receipt_type": "execution",
                        "actor_urn": "urn:x-sysruna:agent:sysruna/ereon-loop@1.3.0",
                        "target_urn": "urn:x-sysruna:tool:sysruna/kaged.exec_echo@0.2.2",
                        "policy_urn": "urn:x-sysruna:policy:vestmd/vest-github-code-pr@0.2.2",
                        "policy_digest": "sha256:" + "a" * 64,
                        "outcome": "ok",
                        "trace_id": "tr_ok",
                        "prev_receipt_digest": "sha256:" + "0" * 64,
                        "payload_digest": "sha256:" + "c" * 64,
                                                "issued_at": "2026-12-28T06:00:00Z",
                    },
                },
            ),
        }

    def test_stage4a_allows_when_gorigate_returns_allow(self) -> None:
        reg = _make_registry({
            "vestmd": "http://127.0.0.1:8081",
            "gorigate": "http://127.0.0.1:8800",
            "kaged": "http://127.0.0.1:8792",
        })
        loop = _StubLoop(
            reg,
            CircuitBreakerRegistry(),
            self._base_responses(lambda _u, _b: (
                200,
                {
                    "verdict": "ALLOW",
                    "allow": True,
                    "reason": "fast_path_allow",
                    "chainId": 42,
                    "receipt": {"receipt_id": "rcpt_gg_000001"},
                },
            )),
        )
        out = loop.execute({"prompt": "echo hello", "recallMemory": False, "rememberOutcome": False})
        self.assertIn("gorigate.guardian", [s["step"] for s in out["steps"]])
        names = [s["step"] for s in out["steps"]]
        self.assertIn("gorigate.guardian", names)
        self.assertLess(names.index("gorigate.guardian"), names.index("kaged.exec"))
        called_svcs = [c[0] for c in loop.called]
        self.assertIn("kaged", called_svcs)

    def test_stage4a_fail_closed_blocks_kaged_on_deny_or_error(self) -> None:
        reg = _make_registry({
            "vestmd": "http://127.0.0.1:8081",
            "gorigate": "http://127.0.0.1:8800",
            "kaged": "http://127.0.0.1:8792",
        })
        for case_name, fn in [
            ("deny", lambda _u, _b: (200, {"verdict": "DENY", "allow": False, "reason": "unknown_tool_fail_closed"})),
            ("http_503", lambda _u, _b: (503, {"error": "unavailable"})),
        ]:
            loop = _StubLoop(reg, CircuitBreakerRegistry(), self._base_responses(fn))
            with self.assertRaises(PermissionError, msg=case_name):
                loop.execute({"prompt": "echo hello", "recallMemory": False, "rememberOutcome": False})
            called_svcs = [c[0] for c in loop.called]
            self.assertNotIn("kaged", called_svcs, f"kaged must NOT run on gorigate {case_name}")


if __name__ == "__main__":
    unittest.main()
