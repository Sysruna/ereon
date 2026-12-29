import unittest
from pathlib import Path
from gateway.agent_onboarding import get_ecosystem_capabilities, recommend_ecosystem_onboarding
from gateway.registry import ServiceRegistry


class AgentOnboardingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.reg = ServiceRegistry(Path("registry/services.example.json"))

    def test_capabilities_ssot_count(self) -> None:
        caps = get_ecosystem_capabilities(self.reg, "1.3.0")
        self.assertEqual(caps["service"], "ereon")
        self.assertEqual(caps["contracts_version"], "0.2.2")
        self.assertEqual(len(caps["services"]), 25)
        self.assertIn("gorigate", [s["name"] for s in caps["services"]])

    def test_execution_includes_governance_triad(self) -> None:
        st, body = recommend_ecosystem_onboarding(
            {
                "supportsMcp": True,
                "supportsHttpOutbound": True,
                "canRunLocalCli": False,
                "authMode": "oauth-mcp",
                "capabilitiesNeeded": ["sandbox-exec"],
            },
            self.reg,
        )
        self.assertEqual(st, 200)
        names = [m["name"] for m in body["recommendedModules"]]
        for expected in ("kaged", "sigpass", "vestmd", "gorigate"):
            self.assertIn(expected, names)

    def test_tier2_local_cli_requires_fallback(self) -> None:
        st, body = recommend_ecosystem_onboarding(
            {
                "supportsMcp": False,
                "supportsHttpOutbound": True,
                "canRunLocalCli": True,
                "authMode": "local-cli",
            },
            self.reg,
        )
        self.assertEqual(st, 200)
        self.assertEqual(body["tosTier"], 2)
        self.assertEqual(body["fallbackTransport"], "http-bearer-or-mcp")

    def test_tier0_blocked_returns_403_problem(self) -> None:
        for mode in ("browser-cookie", "session-scrape", "oauth-proxy"):
            st, body = recommend_ecosystem_onboarding(
                {
                    "supportsMcp": False,
                    "supportsHttpOutbound": True,
                    "canRunLocalCli": False,
                    "authMode": mode,
                },
                self.reg,
            )
            self.assertEqual(st, 403)
            self.assertEqual(body["type"], "urn:x-sysruna:problem:ereon/tos-blocked-auth-mode")
            self.assertIs(body["retryable"], False)
            self.assertTrue(body["compliantAlternatives"])


if __name__ == "__main__":
    unittest.main()
