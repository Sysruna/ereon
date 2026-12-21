"""Unit tests for EreOn thin gateway and dual-mode UI static delivery."""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from gateway.registry import ServiceRegistry
from gateway.server import create_server

ROOT = Path(__file__).resolve().parent.parent


class EreOnGatewayTest(unittest.TestCase):
    def setUp(self) -> None:
        def _probe(url: str, timeout: float):
            if "8787" in url:
                return {"reachable": True, "status": 200}
            return {"reachable": False, "status": 0}

        reg = ServiceRegistry(
            ROOT / "registry" / "services.example.json",
            endpoints={
                "safedok": "http://127.0.0.1:8787",
                "leowser": "http://127.0.0.1:18080",
            },
            probe_fn=_probe,
        )
        self.srv = create_server(reg, host="127.0.0.1", port=0)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()

    def _get(self, path: str):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8")

    def test_health_manifest_and_dual_ui(self) -> None:
        st, hdr, body = self._get("/health")
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(body)["ok"])
        self.assertIn("X-Request-Id", hdr)

        st_m, _, mbody = self._get("/.well-known/sysruna-service.json")
        self.assertEqual(st_m, 200)
        self.assertEqual(json.loads(mbody)["name"], "ereon")

        st_h, _, html = self._get("/")
        self.assertEqual(st_h, 200)
        self.assertIn("Default · Mobile", html)
        self.assertIn("Expert · PC Hub", html)

        st_s, _, sse = self._get("/v1/events")
        self.assertEqual(st_s, 200)
        self.assertIn("event: heartbeat", sse)

    def test_registry_probe_and_graceful_degrade(self) -> None:
        st, _, body = self._get("/v1/services?probe=1")
        self.assertEqual(st, 200)
        data = json.loads(body)
        self.assertEqual(data["count"], 13)
        by_name = {s["name"]: s for s in data["services"]}
        self.assertEqual(by_name["safedok"]["health"]["state"], "healthy")
        self.assertEqual(by_name["leowser"]["health"]["state"], "degraded")
        self.assertEqual(by_name["wayve"]["health"]["state"], "unconfigured")

    def test_rfc9457_404_for_unknown_service(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/services/does-not-exist", timeout=5)
        self.assertEqual(ctx.exception.code, 404)
        self.assertIn("application/problem+json", ctx.exception.headers.get("Content-Type", ""))


if __name__ == "__main__":
    unittest.main()
