"""Stateless, zero-DB ecosystem-wide AI agent onboarding & capability recommender.

Derives all service metadata directly from registry/services.example.json (single source of truth).
"""
from __future__ import annotations

import uuid
from typing import Any

ALLOWED_AUTH_MODES = (
    "byok-api",
    "oauth-mcp",
    "dpop",
    "ufq-id",
    "local-cli",
    "webhook",
    "browser-cookie",
    "session-scrape",
    "oauth-proxy",
)
TIER0_BLOCKED = ("browser-cookie", "session-scrape", "oauth-proxy")

TOS_TIERS: dict[str, dict[str, Any]] = {
    "0": {
        "level": 0,
        "status": "blocked",
        "authModes": list(TIER0_BLOCKED),
        "rule": "Consumer OAuth proxying, browser cookie harvesting, and session scraping are strictly prohibited (HTTP 403).",
    },
    "1": {
        "level": 1,
        "status": "safe",
        "authModes": ["oauth-mcp", "dpop", "ufq-id", "byok-api", "webhook"],
        "rule": "Official MCP 2026-07-28, DPoP/AuthZEN 1.0, UFQ-ID, official provider BYOK API key, or outbound HTTPS webhook.",
    },
    "2": {
        "level": 2,
        "status": "local-cli-with-fallback",
        "authModes": ["local-cli"],
        "rule": "Local official CLI invocation on owner machine; must declare a Tier 1 fallbackTransport.",
    },
}

CAPABILITY_MAP: dict[str, list[str]] = {
    "identity": ["ufq-id", "sigpass"],
    "secrets": ["safedok"],
    "policy": ["rolemd", "vestmd"],
    "runtime-security": ["gorigate"],
    "llm-routing": ["wayve"],
    "tool-rag": ["toolskim", "agentapis"],
    "memory": ["memseal"],
    "sandbox-exec": ["kaged"],
    "browser": ["leowser"],
    "voice-sip": ["clearsip"],
    "hitl": ["knokup"],
    "alerts": ["brefin"],
    "docking": ["syncdok"],
    "qa-relay": ["relaypad"],
    "escrow": ["vroker"],
    "rhythm": ["fromfive"],
    "weather-geo": ["cellvane"],
    "crawl-index": ["siftdex"],
    "trace-eval": ["spanproof"],
    "avatar-stage": ["mimeroom"],
    "app-intent": ["podtap"],
    "kvm-console": ["keyhelm"],
}


def _service_summaries(registry: Any) -> list[dict[str, Any]]:
    raw = registry.list_services() if hasattr(registry, "list_services") else list(registry or [])
    out: list[dict[str, Any]] = []
    for svc in raw:
        if not isinstance(svc, dict):
            continue
        out.append(
            {
                "name": svc.get("name"),
                "layer": svc.get("layer"),
                "version": svc.get("version"),
                "mcpEndpoint": svc.get("mcpEndpoint"),
                "mcpTools": list(svc.get("mcpTools") or []),
                "healthPath": svc.get("healthPath") or "/health",
            }
        )
    return out


def get_ecosystem_capabilities(registry: Any, version: str = "1.3.0") -> dict[str, Any]:
    return {
        "service": "ereon",
        "version": version,
        "contracts_version": "0.2.2",
        "wire_version": "0.3.0",
        "protocols": {
            "mcp": "2026-07-28",
            "ag_ui_sse": "1.0",
            "a2a": "1.0.1",
            "authzen": "1.0",
            "poppy": "1.0",
        },
        "tosTiers": TOS_TIERS,
        "supportedCapabilities": sorted(CAPABILITY_MAP.keys()),
        "services": _service_summaries(registry),
    }


def recommend_ecosystem_onboarding(
    body: Any,
    registry: Any,
    trace_id: str | None = None,
) -> tuple[int, dict[str, Any]]:
    tid = trace_id or f"req_{uuid.uuid4().hex[:12]}"
    if not isinstance(body, dict):
        return 400, {
            "type": "urn:x-sysruna:problem:ereon/invalid-request",
            "title": "Bad Request",
            "status": 400,
            "detail": "Body must be a JSON object",
            "instance": "/v1/onboarding/recommend",
            "retryable": False,
            "trace_id": tid,
        }

    for field in ("supportsMcp", "supportsHttpOutbound", "canRunLocalCli"):
        if not isinstance(body.get(field), bool):
            return 400, {
                "type": "urn:x-sysruna:problem:ereon/invalid-request",
                "title": "Bad Request",
                "status": 400,
                "detail": f"{field} must be a boolean",
                "instance": "/v1/onboarding/recommend",
                "retryable": False,
                "trace_id": tid,
            }

    auth_mode = body.get("authMode")
    if not isinstance(auth_mode, str) or auth_mode not in ALLOWED_AUTH_MODES:
        return 400, {
            "type": "urn:x-sysruna:problem:ereon/invalid-request",
            "title": "Bad Request",
            "status": 400,
            "detail": f"authMode must be one of: {', '.join(ALLOWED_AUTH_MODES)}",
            "instance": "/v1/onboarding/recommend",
            "retryable": False,
            "trace_id": tid,
        }

    if auth_mode in TIER0_BLOCKED:
        return 403, {
            "type": "urn:x-sysruna:problem:ereon/tos-blocked-auth-mode",
            "title": "ToS-Blocked Authentication Mode",
            "status": 403,
            "detail": f'authMode "{auth_mode}" is Tier 0 (blocked). Use oauth-mcp, dpop, ufq-id, byok-api, or webhook.',
            "instance": "/v1/onboarding/recommend",
            "retryable": False,
            "trace_id": tid,
            "compliantAlternatives": [
                {"authMode": "oauth-mcp", "tosTier": 1, "entry": "/mcp"},
                {"authMode": "dpop", "tosTier": 1, "entry": "/v1/friends/onboard"},
                {"authMode": "ufq-id", "tosTier": 1, "entry": "/.well-known/sysruna-service.json"},
                {"authMode": "byok-api", "tosTier": 1, "entry": "/v1/services"},
            ],
        }

    services = {s["name"]: s for s in _service_summaries(registry) if s.get("name")}
    requested = body.get("capabilitiesNeeded")
    if requested is None:
        requested = ["identity", "policy", "runtime-security"]
    elif not isinstance(requested, list) or not all(isinstance(x, str) for x in requested):
        return 400, {
            "type": "urn:x-sysruna:problem:ereon/invalid-request",
            "title": "Bad Request",
            "status": 400,
            "detail": "capabilitiesNeeded must be an array of strings",
            "instance": "/v1/onboarding/recommend",
            "retryable": False,
            "trace_id": tid,
        }

    selected_names: list[str] = []
    for cap in requested:
        for mod in CAPABILITY_MAP.get(cap, []):
            if mod in services and mod not in selected_names:
                selected_names.append(mod)

    # Always enforce core governance triad when execution/security modules are requested
    if any(m in selected_names for m in ("kaged", "leowser", "clearsip", "gorigate")):
        for core in ("sigpass", "vestmd", "gorigate"):
            if core in services and core not in selected_names:
                selected_names.append(core)

    if not selected_names:
        for core in ("sigpass", "vestmd", "gorigate"):
            if core in services:
                selected_names.append(core)

    is_tier2 = auth_mode == "local-cli" and not body["supportsMcp"]
    tos_tier = 2 if is_tier2 else 1
    fallback_transport = "http-bearer-or-mcp" if is_tier2 else None

    return 200, {
        "tosTier": tos_tier,
        "fallbackTransport": fallback_transport,
        "recommendedModules": [services[n] for n in selected_names if n in services],
        "discoverySteps": [
            {"step": 1, "method": "GET", "path": "/.well-known/sysruna-service.json", "summary": "Read service manifest and contract versions (0.2.2)."},
            {"step": 2, "method": "GET", "path": "/llms.txt", "summary": "Read machine-readable LLM/agent index."},
            {"step": 3, "method": "POST", "path": "/mcp", "summary": "Invoke stateless MCP 2026-07-28 tools/list."},
            {"step": 4, "method": "POST", "path": "/v1/friends/onboard", "summary": "Perform RFC-001 friend/agent onboarding with sigpass + rolemd + vestmd."},
        ],
        "constraints": {
            "failClosedStage4a": "gorigate.guardian runs Fail-Closed before kaged.exec when GORIGATE_URL is configured.",
            "contractsLock": "All shared contracts in schemas/contracts/ are byte-pinned at 0.2.2.",
            "secretsPolicy": "Never store raw secrets outside safedok or burn-on-read handoffs.",
        },
        "reason": (
            'authMode "local-cli" without MCP is classified as Tier 2; declare http-bearer-or-mcp fallbackTransport.'
            if is_tier2
            else "Compliant Tier 1 ecosystem onboarding plan derived from live ereon service registry."
        ),
    }
