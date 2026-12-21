"""Unit and integration tests for EreOn v1.0 gateway, allowlisted BFF proxy, and dual-mode UI."""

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

    def do_GET(self):
        if self.path == "/health":
            raw = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if self.path == "/v1/public-status":
            auth = self.headers.get("Authorization", "")
            raw = json.dumps({"ok": True, "initialized": True, "secretCount": 2, "sawAuth": auth.startswith("Bearer ")}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        if self.path == "/v1/chat/completions":
            raw = json.dumps({"id": "cmpl-1", "choices": [{"message": {"role": "assistant", "content": "Hello from wayve"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self.send_response(404)
        self.end_headers()


class EreOnGatewayV1Test(unittest.TestCase):
    def setUp(self) -> None:
        self.mock = ThreadingHTTPServer(("127.0.0.1", 0), _MockDownstreamHandler)
        self.mock_port = self.mock.server_address[1]
        threading.Thread(target=self.mock.serve_forever, daemon=True).start()

        reg = ServiceRegistry(
            ROOT / "registry" / "services.example.json",
            endpoints={
                "safedok": f"http://127.0.0.1:{self.mock_port}",
                "wayve": f"http://127.0.0.1:{self.mock_port}",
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

    def test_concurrent_probe_proxy_and_chat_orchestration(self) -> None:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/services?probe=1", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["count"], 13)
            self.assertEqual(data["healthyCount"], 2)

        # Allowlisted proxy forwards request and injects upstream token
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/proxy/safedok/v1/public-status", timeout=5) as resp:
            pdata = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(pdata["initialized"])
            self.assertTrue(pdata["sawAuth"])

        # Routed chat via wayve emits X-AI-Generated: true
        creq = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/v1/chat",
            data=json.dumps({"model": "auto", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(creq, timeout=5) as resp:
            self.assertEqual(resp.headers.get("X-AI-Generated"), "true")
            cdata = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(cdata["choices"][0]["message"]["content"], "Hello from wayve")

    def test_proxy_blocks_unknown_service_and_unconfigured_service(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as ctx404:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/proxy/evil-ssrf/health", timeout=5)
        self.assertEqual(ctx404.exception.code, 404)
        self.assertIn("application/problem+json", ctx404.exception.headers.get("Content-Type", ""))

        with self.assertRaises(urllib.error.HTTPError) as ctx503:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/proxy/kaged/health", timeout=5)
        self.assertEqual(ctx503.exception.code, 503)


if __name__ == "__main__":
    unittest.main()
