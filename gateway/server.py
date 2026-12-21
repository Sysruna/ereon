"""Zero-dependency HTTP gateway/BFF and static dual-mode UI server for EreOn."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from . import __version__
from .registry import ServiceRegistry

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY = ROOT / "registry" / "services.example.json"
DEFAULT_WEB_DIR = ROOT / "apps" / "web"
SVC_HEALTH_RE = re.compile(r"^/v1/services/([a-z0-9-]+)/health$")
SVC_ITEM_RE = re.compile(r"^/v1/services/([a-z0-9-]+)$")

STATIC_FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/style.css": "style.css",
    "/app.js": "app.js",
}


def build_manifest() -> Dict[str, Any]:
    return {
        "name": "ereon",
        "version": __version__,
        "status": "public",
        "layer": "collaboration",
        "repository": "https://github.com/Sysruna/ereon",
        "license": "Apache-2.0",
        "summary": "Thin open-source MSA orchestrator gateway and dual-mode UI composing standalone Sysruna services.",
        "interfaces": ["http"],
        "healthPath": "/health",
        "authModes": ["ufq-id", "bearer", "none"],
    }


def _problem(status: int, code: str, title: str, detail: str, instance: str = "") -> Dict[str, Any]:
    body: Dict[str, Any] = {
        "type": f"https://schemas.sysruna.com/errors/{code}",
        "title": title,
        "status": status,
        "detail": detail,
        "code": code,
    }
    if instance:
        body["instance"] = instance
    return body


def load_endpoints_from_env() -> Dict[str, str]:
    mapping = {
        "ufq-id": "UFQ_ID_URL",
        "safedok": "SAFEDOK_URL",
        "vestmd": "VESTMD_URL",
        "syncdok": "SYNCDOK_URL",
        "fromfive": "FROMFIVE_URL",
        "leowser": "LEOWSER_URL",
        "wayve": "WAYVE_URL",
        "kaged": "KAGED_URL",
        "knokup": "KNOKUP_URL",
        "relaypad": "RELAYPAD_URL",
        "agentapis": "AGENTAPIS_URL",
    }
    out: Dict[str, str] = {}
    for name, env_key in mapping.items():
        val = os.environ.get(env_key, "").strip()
        if val:
            out[name] = val
    return out


class _EreOnServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr: Tuple[str, int], handler_cls, registry: ServiceRegistry, web_dir: Path):
        self.registry = registry
        self.web_dir = web_dir
        self.started_at = time.time()
        super().__init__(addr, handler_cls)


class EreOnHandler(BaseHTTPRequestHandler):
    server: _EreOnServer

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _request_id(self) -> str:
        incoming = (self.headers.get("X-Request-Id") or "").strip()
        return incoming[:64] if incoming else f"req_{uuid.uuid4().hex[:12]}"

    def _common_headers(self, req_id: str) -> None:
        self.send_header("X-Request-Id", req_id)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
        )

    def _send_json(self, status: int, obj: Dict[str, Any], req_id: str, *, problem: bool = False) -> None:
        raw = json.dumps(obj, ensure_ascii=True).encode("utf-8")
        self.send_response(status)
        self.send_header(
            "Content-Type",
            "application/problem+json; charset=utf-8" if problem else "application/json; charset=utf-8",
        )
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self._common_headers(req_id)
        self.end_headers()
        self.wfile.write(raw)

    def _send_static(self, rel_name: str, req_id: str) -> None:
        fpath = (self.server.web_dir / rel_name).resolve()
        if not str(fpath).startswith(str(self.server.web_dir.resolve())) or not fpath.is_file():
            self._send_json(404, _problem(404, "not_found", "Not Found", "Asset not found", self.path), req_id, problem=True)
            return
        data = fpath.read_bytes()
        ctype, _ = mimetypes.guess_type(str(fpath))
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._common_headers(req_id)
        self.end_headers()
        self.wfile.write(data)

    def _send_sse_snapshot(self, req_id: str) -> None:
        svcs = self.server.registry.list_services(probe=False)
        payload = json.dumps(
            {
                "event": "gateway.heartbeat",
                "version": __version__,
                "serviceCount": len(svcs),
                "configuredCount": sum(1 for s in svcs if s.get("configured")),
                "uptimeSeconds": round(time.time() - self.server.started_at, 1),
            },
            ensure_ascii=True,
        )
        body = f"event: heartbeat\ndata: {payload}\n\n".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self._common_headers(req_id)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        req_id = self._request_id()
        raw_path = self.path.split("?", 1)[0]
        query = self.path.split("?", 1)[1] if "?" in self.path else ""
        path = raw_path.rstrip("/") or "/"

        if path in STATIC_FILES:
            self._send_static(STATIC_FILES[path], req_id)
            return
        if path == "/health":
            self._send_json(200, {"ok": True, "service": "ereon", "version": __version__}, req_id)
            return
        if path == "/.well-known/sysruna-service.json":
            self._send_json(200, build_manifest(), req_id)
            return
        if path == "/v1/services":
            probe = "probe=1" in query or "probe=true" in query
            svcs = self.server.registry.list_services(probe=probe)
            self._send_json(
                200,
                {
                    "schemaVersion": "0.1.0",
                    "count": len(svcs),
                    "services": svcs,
                    "modes": {
                        "default": "mobile-timeline",
                        "expert": "pc-workspace",
                    },
                },
                req_id,
            )
            return
        if path == "/v1/events":
            self._send_sse_snapshot(req_id)
            return
        m_h = SVC_HEALTH_RE.match(path)
        if m_h:
            name = m_h.group(1)
            svc = self.server.registry.get_service(name)
            if not svc:
                self._send_json(404, _problem(404, "service_not_found", "Not Found", f"Unknown service '{name}'", path), req_id, problem=True)
                return
            ep = self.server.registry.get_endpoint(name)
            if not ep:
                self._send_json(200, {"name": name, "state": "unconfigured", "reachable": False, "gracefulDegrade": True}, req_id)
                return
            res = self.server.registry.probe_fn(f"{ep}{svc.get('healthPath', '/health')}", 2.0)
            self._send_json(200, {"name": name, "state": "healthy" if res.get("reachable") else "degraded", **res}, req_id)
            return
        m_s = SVC_ITEM_RE.match(path)
        if m_s:
            name = m_s.group(1)
            svc = self.server.registry.get_service(name)
            if not svc:
                self._send_json(404, _problem(404, "service_not_found", "Not Found", f"Unknown service '{name}'", path), req_id, problem=True)
                return
            ep = self.server.registry.get_endpoint(name)
            self._send_json(200, {**svc, "configured": bool(ep)}, req_id)
            return

        self._send_json(404, _problem(404, "not_found", "Not Found", "Endpoint not found", path), req_id, problem=True)


def create_server(
    registry: Optional[ServiceRegistry] = None,
    *,
    host: str = "127.0.0.1",
    port: int = 8080,
    web_dir: Optional[Path] = None,
) -> _EreOnServer:
    reg = registry or ServiceRegistry(DEFAULT_REGISTRY, endpoints=load_endpoints_from_env())
    return _EreOnServer((host, port), EreOnHandler, reg, web_dir or DEFAULT_WEB_DIR)
