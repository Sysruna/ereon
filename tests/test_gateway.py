"""Unit and E2E Reference Loop integration tests for EreOn v1.2 Agent-Native Control Plane."""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from gateway.registry import ServiceRegistry
from gateway.server import create_server

ROOT = Path(__file__).resolve().parent.parent


class _MockDownstreamHandler(BaseHTTPRequestHandler):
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
        if self.path == "/health":
            self._reply(200, {"ok": True})
            return
        if self.path == "/v1/public-status":
            auth = self.headers.get("Authorization", "")
            self._reply(200, {"ok": True, "initialized": True, "secretCount": 2, "sawAuth": auth.startswith("Bearer ")})
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or "0")
        body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
        if self.path == "/v1/chat/completions":
            self._reply(200, {"id": "cmpl-1", "choices": [{"message": {"role": "assistant", "content": "Hello from wayve"}}]})
            return
        if self.path == "/v1/memories/recall":
            self._reply(200, {"query": body.get("query"), "memories": [{"memoryId": "mem_1", "content": "Prior note"}]})
            return
        if self.path == "/v1/tools/retrieve":
            self._reply(200, {
                "tools": [{
                    "urn": "urn:x-sysruna:tool:sysruna/kaged.exec_echo@0.2.2",
                    "digest": "sha256:" + ("a" * 64),
                    "name": "kaged.exec_echo",
                }],
                "metrics": {"tokenReductionRatio": 0.91},
            })
            return
        if self.path == "/v1/vest/issue":
            assert body.get("dpop_jkt"), "DPoP JWK thumbprint required"
            self._reply(200, {"ok": True, "vest_token": "mock.vest.jwt"})
            return
        if self.path == "/access/v1/evaluation":
            assert self.headers.get("Authorization", "").startswith("DPoP ")
            assert self.headers.get("DPoP")
            self._reply(200, {
                "decision": True,
                "context": {
                    "vest_decision": "ALLOW",
                    "code": "OK",
                    "reason": "OK",
                    "policy_urn": "urn:x-sysruna:policy:vestmd/vest-github-code-pr@0.2.2",
                    "policy_digest": "sha256:" + ("b" * 64),
                    "step_up_required": False,
                    "trace_id": "tr_demo",
                },
            })
            return
        if self.path == "/v1/exec":
            self._reply(200, {
                "receiptId": "kgr_mock001",
                "exitCode": 0,
                "stdout": "loop-ok\n",
                "stderr": "",
                "durationMs": 4.2,
                "receipt": {
                    "receipt_version": "0.2.2",
                    "receipt_id": "kgr_mock001",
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
                    "counters": {"exit_code": 0, "duration_ms": 4},
                },
            })
            return
        if self.path == "/v1/context/slice":
            self._reply(200, {"returnedLines": 1, "slice": str(body.get("content") or "").strip()})
            return
        if self.path == "/v1/memories/remember":
            self._reply(201, {
                "memoryId": "mem_saved01",
                "content": body.get("content"),
                "toolReceiptId": body.get("toolReceiptId"),
                "piiGate": {"redactedCount": 0, "categories": []},
            })
            return
        self.send_response(404)
        self.end_headers()


class EreOnGatewayV12Test(unittest.TestCase):
    def setUp(self) -> None:
        self.mock = ThreadingHTTPServer(("127.0.0.1", 0), _MockDownstreamHandler)
        self.mock_port = self.mock.server_address[1]
        threading.Thread(target=self.mock.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{self.mock_port}"

        reg = ServiceRegistry(
            ROOT / "registry" / "services.example.json",
            endpoints={
                "safedok": base,
                "wayve": base,
                "toolskim": base,
                "vestmd": base,
                "kaged": base,
                "memseal": base,
            },
        )
        self.srv = create_server(reg, host="127.0.0.1", port=0, upstream_token="internal-test-token")
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self.mock.shutdown()
        self.mock.server_close()

    def test_concurrent_probe_proxy_ready_and_chat_orchestration(self) -> None:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/ready", timeout=5) as resp:
            rdata = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(rdata["ready"])

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/services?probe=1", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["count"], 17)
            self.assertEqual(data["healthyCount"], 6)
            self.assertTrue(all(s["status"] == "public" for s in data["services"]))

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/proxy/safedok/v1/public-status", timeout=5) as resp:
            pdata = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(pdata["initialized"])
            self.assertTrue(pdata["sawAuth"])

        creq = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/v1/chat",
            data=json.dumps({"model": "auto", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(creq, timeout=5) as resp:
            self.assertEqual(resp.headers.get("X-AI-Generated"), "true")
            self.assertIn("KR-AI-Basic-Act-Art31", resp.headers.get("X-AI-Disclosure-Jurisdiction", ""))
            cdata = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(cdata["choices"][0]["message"]["content"], "Hello from wayve")

    def test_end_to_end_reference_loop_json_and_ag_ui_sse(self) -> None:
        lreq = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/v1/loop/execute",
            data=json.dumps({"query": "isolated sandbox command execution tool"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(lreq, timeout=5) as resp:
            out = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(out["ok"])
            self.assertEqual(out["outcome"], "ok")
            self.assertEqual(out["degradedServices"], [])
            self.assertGreaterEqual(out["selectedTool"]["tokenReductionRatio"], 0.80)
            self.assertEqual(out["receipt"]["receipt_version"], "0.2.2")
            self.assertEqual(out["memoryRecord"]["toolReceiptId"], "kgr_mock001")
            self.assertEqual(
                [s["step"] for s in out["steps"]],
                [
                    "memseal.recall",
                    "toolskim.retrieve",
                    "vestmd.authzen_evaluation",
                    "kaged.exec",
                    "contracts.verify_receipt",
                    "memseal.remember",
                ],
            )

        sreq = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/v1/loop/stream",
            data=json.dumps({"query": "echo check"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(sreq, timeout=5) as resp:
            sse_txt = resp.read().decode("utf-8")
            self.assertIn("event: RUN_STARTED", sse_txt)
            self.assertIn("event: STATE_SNAPSHOT", sse_txt)
            self.assertIn("event: RUN_FINISHED", sse_txt)

    def test_proxy_blocks_unknown_service_and_unconfigured_service(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as ctx404:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/proxy/evil-ssrf/health", timeout=5)
        self.assertEqual(ctx404.exception.code, 404)
        prob = json.loads(ctx404.exception.read().decode("utf-8"))
        self.assertFalse(prob["retryable"])

        with self.assertRaises(urllib.error.HTTPError) as ctx503:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/proxy/clearsip/health", timeout=5)
        self.assertEqual(ctx503.exception.code, 503)


if __name__ == "__main__":
    unittest.main()
