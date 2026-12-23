# SPDX-License-Identifier: Apache-2.0
import json
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from gateway.onboarding import coordinate_room_share, onboard_friend
from gateway.registry import ServiceRegistry
from gateway.server import create_server

ROOT = Path(__file__).resolve().parent.parent


class TestRFC001DualMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = create_server(host="127.0.0.1", port=0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.t = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.t.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def _get(self, path: str):
        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_themes_endpoints_and_static_assets(self):
        st, d = self._get("/v1/themes")
        self.assertEqual(st, 200)
        self.assertEqual(d["count"], 3)
        ids = {t["theme_id"] for t in d["themes"]}
        self.assertEqual(ids, {"minimal-assistant", "classic-messenger", "retro-buddy"})

        st, retro = self._get("/v1/themes/retro-buddy")
        self.assertEqual(st, 200)
        self.assertEqual(retro["layout_preset"], "classic_buddy_popup")

        st, _ = self._get("/themes/minimal-assistant.json")
        self.assertEqual(st, 200)

        st, _ = self._get("/v1/themes/nonexistent")
        self.assertEqual(st, 404)

    def test_atomic_onboarding_and_rollback(self):
        reg = ServiceRegistry(
            ROOT / "registry" / "services.example.json",
            endpoints={
                "sigpass": "http://sig",
                "rolemd": "http://role",
                "vestmd": "http://vest",
                "syncdok": "http://sync",
            },
        )

        def fake_ok(method, url, body, timeout):
            if url.endswith("/v1/friends/verify-card"):
                return 200, {"actor_id": "agt_demo", "display_name": "Demo", "sigpass_card_digest": "sha256:" + "a" * 64}
            if url.endswith("/api/rolemd/compile"):
                return 200, {"role_digest": "sha256:" + "b" * 64, "intent_tags": ["code"]}
            if url.endswith("/v1/policies"):
                return 200, {"policies": [{"policy_id": "vest-messenger-friend-minimal"}]}
            if url.endswith("/v1/rooms"):
                return 201, {"room_id": "rm_dm00001", "type": "dm", "is_private_only": True}
            return 404, {}

        st, res = onboard_friend(reg, {"card_url_or_ref": "urn:x-sysruna:agent:shared/demo@1.0.0"}, http_fn=fake_ok)
        self.assertEqual(st, 201)
        self.assertEqual(len(res["steps"]), 4)
        self.assertEqual(res["dm_room"]["room_id"], "rm_dm00001")

        # Failure at step 3 rolls back prior steps
        def fake_fail_vest(method, url, body, timeout):
            if url.endswith("/v1/policies"):
                return 200, {"policies": []}
            return fake_ok(method, url, body, timeout)

        st, err = onboard_friend(reg, {"card_url_or_ref": "urn:x-sysruna:agent:shared/demo@1.0.0"}, http_fn=fake_fail_vest)
        self.assertEqual(st, 404)
        self.assertEqual(err["rolled_back_steps"], ["rolemd", "sigpass"])

    def test_cross_room_share_zero_leak_and_redeem(self):
        reg = ServiceRegistry(
            ROOT / "registry" / "services.example.json",
            endpoints={"vestmd": "http://vest", "knokup": "http://knok", "memseal": "http://mem"},
        )

        def fake_http(method, url, body, timeout):
            if url.endswith("/v1/vest/evaluate-share"):
                return 200, {"allow": False, "decision": "APPROVAL_REQUIRED", "payload_digest": "sha256:" + "c" * 64}
            if url.endswith("/v1/approvals/share"):
                return 201, {"request_id": "shreq_e2e01", "expires_at": "2026-12-24T01:00:00Z"}
            if url.endswith("/consume"):
                return 200, {
                    "request_id": "shreq_e2e01",
                    "decision": "modified",
                    "approved_payload": "safe text",
                    "approved_artifact_ids": ["art_1"],
                    "approved_payload_digest": "sha256:" + "d" * 64,
                    "artifacts": [{"artifact_id": "art_1", "sha256": "sha256:" + "1" * 64}],
                }
            if url.endswith("/v1/vest/verify-share-approval"):
                return 200, {"verified": True, "receipt": {"receipt_version": "0.2.2"}, "vestmd_receipt_digest": "sha256:" + "e" * 64}
            return 404, {}

        st, d = coordinate_room_share(reg, {
            "source_room_id": "rm_secret_priv",
            "target_room_id": "rm_ext00001",
            "owner_present": False,
            "is_private_only": False,
            "proposed_payload": "SECRET DATA",
        }, http_fn=fake_http)
        self.assertEqual(st, 202)
        self.assertEqual(d["waiting_state"], "neutral")
        self.assertNotIn("rm_secret_priv", json.dumps(d))
        self.assertNotIn("SECRET DATA", json.dumps(d))

        st, d2 = coordinate_room_share(reg, {
            "source_room_id": "rm_secret_priv",
            "target_room_id": "rm_ext00001",
            "approval_request_id": "shreq_e2e01",
        }, http_fn=fake_http)
        self.assertEqual(st, 200)
        self.assertEqual(d2["approved_payload"], "safe text")
        self.assertEqual(d2["vestmd_receipt"]["receipt_version"], "0.2.2")


if __name__ == "__main__":
    unittest.main()
