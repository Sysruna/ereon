"""Service registry loader and graceful health prober for EreOn."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ProbeFn = Callable[[str, float], Dict[str, Any]]


def default_health_probe(url: str, timeout: float = 2.0) -> Dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "ereon-gateway/0.2.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ok = 200 <= int(resp.status) < 300
            return {"reachable": ok, "status": int(resp.status)}
    except urllib.error.HTTPError as exc:
        return {"reachable": False, "status": int(exc.code)}
    except Exception:
        return {"reachable": False, "status": 0}


class ServiceRegistry:
    """Loads EreOn service entries and tracks optional live runtime endpoints."""

    def __init__(
        self,
        registry_path: Path,
        *,
        endpoints: Optional[Dict[str, str]] = None,
        probe_fn: Optional[ProbeFn] = None,
    ):
        self.registry_path = registry_path
        self.endpoints = {k: v.rstrip("/") for k, v in (endpoints or {}).items() if v}
        self.probe_fn = probe_fn or default_health_probe
        self._services: List[Dict[str, Any]] = []
        self.reload()

    def reload(self) -> None:
        raw = json.loads(self.registry_path.read_text(encoding="utf-8"))
        self._services = list(raw.get("services") or [])

    def list_services(self, *, probe: bool = False, timeout: float = 1.5) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for svc in self._services:
            item = dict(svc)
            name = str(item.get("name") or "")
            base_url = self.endpoints.get(name)
            item["configured"] = bool(base_url)
            if not base_url:
                item["health"] = {"state": "unconfigured", "reachable": False, "status": None}
            elif probe:
                hpath = str(item.get("healthPath") or "/health")
                res = self.probe_fn(f"{base_url}{hpath}", timeout)
                item["health"] = {
                    "state": "healthy" if res.get("reachable") else "degraded",
                    "reachable": bool(res.get("reachable")),
                    "status": res.get("status"),
                }
            else:
                item["health"] = {"state": "configured", "reachable": None, "status": None}
            out.append(item)
        return out

    def get_service(self, name: str) -> Optional[Dict[str, Any]]:
        for svc in self._services:
            if svc.get("name") == name:
                return dict(svc)
        return None

    def get_endpoint(self, name: str) -> Optional[str]:
        return self.endpoints.get(name)
