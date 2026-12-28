"""Service registry loader and concurrent health prober for EreOn v1.0."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ProbeFn = Callable[[str, float], Dict[str, Any]]

CONSOLE_HREFS: Dict[str, str] = {
    "fromfive": "/fromfive/",
    "rolemd": "/rolemd/",
    "agentapis": "/agentapis/",
    "vroker": "/vroker/",
    "ufq-id": "/ufq-id/",
    "vestmd": "/vestmd/health",
    "syncdok": "https://sync.sysruna.com",
}


def default_health_probe(url: str, timeout: float = 2.5) -> Dict[str, Any]:
    t0 = time.monotonic()
    req = urllib.request.Request(url, headers={"User-Agent": "ereon-gateway/1.0.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ms = round((time.monotonic() - t0) * 1000.0, 1)
            ok = 200 <= int(resp.status) < 300
            return {"reachable": ok, "status": int(resp.status), "latencyMs": ms}
    except urllib.error.HTTPError as exc:
        ms = round((time.monotonic() - t0) * 1000.0, 1)
        return {"reachable": False, "status": int(exc.code), "latencyMs": ms}
    except Exception:
        ms = round((time.monotonic() - t0) * 1000.0, 1)
        return {"reachable": False, "status": 0, "latencyMs": ms}


class ServiceRegistry:
    """Loads EreOn service manifests and probes live runtime endpoints concurrently."""

    def __init__(
        self,
        registry_path: Path,
        *,
        endpoints: Optional[Dict[str, str]] = None,
        health_overrides: Optional[Dict[str, str]] = None,
        probe_fn: Optional[ProbeFn] = None,
        extra_registry_path: Optional[Path] = None,
    ):
        self.registry_path = registry_path
        self.extra_registry_path = extra_registry_path
        self.endpoints = {k: v.rstrip("/") for k, v in (endpoints or {}).items() if v}
        self.health_overrides = dict(health_overrides or {})
        self.probe_fn = probe_fn or default_health_probe
        self._services: List[Dict[str, Any]] = []
        self.reload()

    def reload(self) -> None:
        raw = json.loads(self.registry_path.read_text(encoding="utf-8"))
        self._services = list(raw.get("services") or [])
        if self.extra_registry_path and self.extra_registry_path.is_file():
            extra = json.loads(self.extra_registry_path.read_text(encoding="utf-8"))
            seen = {s.get("name") for s in self._services}
            for svc in (extra.get("services") or []):
                if svc.get("name") not in seen:
                    self._services.append(svc)
                    seen.add(svc.get("name"))

    def health_path_for(self, svc: Dict[str, Any]) -> str:
        name = str(svc.get("name") or "")
        if name in self.health_overrides:
            return self.health_overrides[name]
        if name == "syncdok":
            return "/api/health"
        return str(svc.get("healthPath") or "/health")

    def list_services(self, *, probe: bool = False, timeout: float = 2.0) -> List[Dict[str, Any]]:
        items = [dict(svc) for svc in self._services]
        probe_targets: List[tuple[int, str]] = []

        for idx, item in enumerate(items):
            name = str(item.get("name") or "")
            base_url = self.endpoints.get(name)
            item["configured"] = bool(base_url)
            item["consoleHref"] = CONSOLE_HREFS.get(name, item.get("repository", ""))
            if not base_url:
                item["health"] = {"state": "unconfigured", "reachable": False, "status": None, "latencyMs": None}
            elif probe:
                probe_targets.append((idx, f"{base_url}{self.health_path_for(item)}"))
            else:
                item["health"] = {"state": "configured", "reachable": None, "status": None, "latencyMs": None}

        if probe and probe_targets:
            max_workers = min(16, len(probe_targets))
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = [(idx, pool.submit(self.probe_fn, url, timeout)) for idx, url in probe_targets]
                for idx, fut in futures:
                    res = fut.result()
                    items[idx]["health"] = {
                        "state": "healthy" if res.get("reachable") else "degraded",
                        "reachable": bool(res.get("reachable")),
                        "status": res.get("status"),
                        "latencyMs": res.get("latencyMs"),
                    }
        return items

    def get_service(self, name: str) -> Optional[Dict[str, Any]]:
        for svc in self._services:
            if svc.get("name") == name:
                return dict(svc)
        return None

    def get_endpoint(self, name: str) -> Optional[str]:
        return self.endpoints.get(name)
