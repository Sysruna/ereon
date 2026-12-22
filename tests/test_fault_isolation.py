"""Fault isolation, circuit-breaker, graceful degradation, and idempotency replay tests for EreOn v1.2."""

from __future__ import annotations

import json
import socket
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from gateway.registry import ServiceRegistry
from gateway.resilience import CircuitBreakerRegistry
from gateway.server import create_server

ROOT = Path(__file__).resolve().parent.parent


def _closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _HealthyCoreHandler(BaseHTTPRequestHandler):
    exec_calls = 0

    def log_message(self, format, *args):
        return

    def _reply(self, code: int, obj: dict) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/v1/public-status":
            self._reply(200, {"ok": True, "service": "safedok"})
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or "0")
        body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
        if self.path == "/v1/vest/issue":
            self._reply(200, {"ok": True, "vest_token": "mock.vest.jwt"})
            return
        if self.path == "/access/v1/evaluation":
            self._reply(200, {
                "decision": True,
                "context": {
                    "vest_decision": "ALLOW",
                    "code": "OK",
                    "reason": "OK",
                    "policy_urn": "urn:x-sysruna:policy:vestmd/vest-github-code-pr@0.2.2",
                    "policy_digest": "sha256:" + ("b" * 64),
                    "step_up_required": False,
                    "trace_id": "tr_fi",
                },
            })
            return
        if self.path == "/v1/exec":
            _HealthyCoreHandler.exec_calls += 1
            self._reply(200, {
                "receiptId": f"kgr_fi_{_HealthyCoreHandler.exec_calls}",
                "exitCode": 0,
                "stdout": "isolated-ok\n",
                "stderr": "",
                "durationMs": 2.0,
                "receipt": {
                    "receipt_version": "0.2.2",
                    "receipt_id": f"kgr_fi_{_HealthyCoreHandler.exec_calls}",
                    "receipt_type": "execution",
                    "issued_at": "2026-12-22T02:00:00Z",
                    "actor_urn": body.get("actorUrn"),
                    "target_urn": body.get("targetUrn"),
                    "policy_urn": body.get("policyUrn"),
                    "policy_digest": body.get("policyDigest"),
                    "outcome": "ok",
                    "payload_digest": "sha256:" + ("c" * 64),
                    "prev_receipt_digest": "sha256:" + ("0" * 64),
                    "trace_id": body.get("traceId"),
                    "span_id": body.get("spanId"),
                    "counters": {"exit_code": 0, "duration_ms": 2},
                },
            })
            return
        self.send_response(404)
        self.end_headers()


class EreOnFaultIsolationTest(unittest.TestCase):
    def setUp(self) -> None:
        _HealthyCoreHandler.exec_calls = 0
        self.core = ThreadingHTTPServer(("127.0.0.1", 0), _HealthyCoreHandler)
        core_base = f"http://127.0.0.1:{self.core.server_address[1]}"
        threading.Thread(target=self.core.serve_forever, daemon=True).start()

        dead = f"http://127.0.0.1:{_closed_port()}"
        self.breakers = CircuitBreakerRegistry(
            failure_threshold=3,
            cooldown_sec=30.0,
            timeouts={"toolskim": 0.4, "memseal": 0.4, "sigpass": 0.4, "clearsip": 0.4},
        )
        reg = ServiceRegistry(
            ROOT / "registry" / "services.example.json",
            endpoints={
                "safedok": core_base,
                "vestmd": core_base,
                "kaged": core_base,
                "toolskim": dead,
                "memseal": dead,
                "sigpass": dead,
                "clearsip": dead,
            },
        )
        self.srv = create_server(reg, host="127.0.0.1", port=0, breakers=self.breakers)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self.core.shutdown()
        self.core.server_close()

    def test_graceful_degradation_when_toolskim_memseal_sigpass_down(self) -> None:
        req = urllib.request.Request(
            f"{self.base}/v1/loop/execute",
            data=json.dumps({
                "query": "verify fault isolation",
                "sigpassTargetOrigin": "https://merchant.example",
                "idempotencyKey": "idem-loop-001",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(out["ok"])
        self.assertEqual(out["outcome"], "ok")
        self.assertFalse(out["replayed"])
        self.assertIn("toolskim", out["degradedServices"])
        self.assertIn("memseal", out["degradedServices"])
        self.assertIn("sigpass", out["degradedServices"])
        self.assertEqual(_HealthyCoreHandler.exec_calls, 1)

        # Replay with same idempotencyKey returns cached response without re-running kaged
        with urllib.request.urlopen(req, timeout=10) as resp2:
            out2 = json.loads(resp2.read().decode("utf-8"))
        self.assertTrue(out2["replayed"])
        self.assertEqual(_HealthyCoreHandler.exec_calls, 1)

    def test_circuit_breaker_isolates_clearsip_without_impacting_safedok(self) -> None:
        # 3 consecutive failures trip clearsip breaker -> open
        for _ in range(3):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{self.base}/v1/proxy/clearsip/health", timeout=5)
            self.assertEqual(ctx.exception.code, 502)

        # 4th call short-circuits immediately with 503 circuit_open
        with self.assertRaises(urllib.error.HTTPError) as ctx_open:
            urllib.request.urlopen(f"{self.base}/v1/proxy/clearsip/health", timeout=5)
        self.assertEqual(ctx_open.exception.code, 503)
        prob = json.loads(ctx_open.exception.read().decode("utf-8"))
        self.assertEqual(prob["code"], "circuit_open")
        self.assertTrue(prob["retryable"])

        # Sibling safedok remains 200 OK & breaker closed
        with urllib.request.urlopen(f"{self.base}/v1/proxy/safedok/v1/public-status", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
        with urllib.request.urlopen(f"{self.base}/v1/resilience", timeout=5) as r2:
            snap = json.loads(r2.read().decode("utf-8"))
        self.assertEqual(snap["services"]["clearsip"]["state"], "open")
        self.assertEqual(snap["services"]["safedok"]["state"], "closed")


if __name__ == "__main__":
    unittest.main()
