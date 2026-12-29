"""Zero-dependency HTTP BFF gateway, fault-isolated Agent-Native Reference Loop (v0.2.2), allowlisted MSA proxy, and dual-mode workspace for EreOn v1.2."""

from __future__ import annotations

import hmac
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
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .loop import ReferenceLoopOrchestrator
from .registry import ServiceRegistry
from .onboarding import coordinate_room_share, onboard_friend
from .agent_onboarding import get_ecosystem_capabilities, recommend_ecosystem_onboarding
from .steering_compiler import compile_steering_update
from .resilience import BulkheadFullError, CircuitBreakerRegistry, CircuitOpenError, IdempotencyCache
from .task_state import TaskStateStore
from .themes import ThemeRegistry

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY = ROOT / "registry" / "services.example.json"
DEFAULT_WEB_DIR = ROOT / "apps" / "web"

SVC_HEALTH_RE = re.compile(r"^/v1/services/([a-z0-9-]+)/health$")
SVC_ITEM_RE = re.compile(r"^/v1/services/([a-z0-9-]+)$")
PROXY_RE = re.compile(r"^/v1/proxy/([a-z0-9-]+)(/.*)?$")
THEME_ITEM_RE = re.compile(r"^/v1/themes/([a-z0-9-]+)$")
THEME_ASSET_RE = re.compile(r"^/themes/([a-z0-9-]+\.json)$")

STATIC_FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/style.css": "style.css",
    "/app.js": "app.js",
}

FORWARD_REQ_HEADERS = (
    "Content-Type",
    "Accept",
    "X-UFQ-ID",
    "X-UFQ-Session",
    "X-Safedok-Unlock",
    "X-Safedok-TOTP",
    "X-Knokup-Token",
    "X-Wayve-Debug",
    "X-Session-Id",
    "X-Prompt-Cache-Key",
    "anthropic-beta",
    "traceparent",
    "Mcp-Method",
    "Mcp-Name",
)


def build_manifest() -> Dict[str, Any]:
    return {
        "name": "ereon",
        "service_urn": f"urn:x-sysruna:adapter:sysruna/ereon@{__version__}",
        "version": __version__,
        "contracts_version": "0.2.2",
        "mcp_protocol_version": "2026-07-28",
        "status": "public",
        "layer": "control-plane",
        "repository": "https://github.com/Sysruna/ereon",
        "homepage": "https://www.sysruna.com",
        "license": "Apache-2.0",
        "summary": "Fault-isolated Agent-Native Control Plane BFF gateway, v0.2.2 reference loop orchestrator, and dual-mode workspace unifying 25 Sysruna microservices.",
        "interfaces": ["http", "ag-ui-sse"],
        "uxModes": ["minimal-assistant", "classic-messenger", "retro-buddy"],
        "healthPath": "/health",
        "readyPath": "/ready",
        "authModes": ["ufq-id", "bearer", "oauth2.1", "none"],
    }


def _problem(status: int, code: str, title: str, detail: str, instance: str = "", *, retryable: Optional[bool] = None, trace_id: str = "", retry_after_sec: Optional[int] = None) -> Dict[str, Any]:
    body: Dict[str, Any] = {
        "type": f"https://schemas.sysruna.com/errors/{code}",
        "title": title,
        "status": status,
        "detail": detail,
        "retryable": (status in (429, 502, 503, 504)) if retryable is None else bool(retryable),
        "trace_id": trace_id or f"tr_{uuid.uuid4().hex[:16]}",
        "code": code,
    }
    if instance:
        body["instance"] = instance
    if retry_after_sec is not None:
        body["retry_after_sec"] = int(retry_after_sec)
    return body


def load_endpoints_from_env() -> Dict[str, str]:
    oss_url = os.environ.get("OSS_RUNTIME_URL", "").strip()
    mapping = {
        "ufq-id": os.environ.get("UFQ_ID_URL", "").strip() or oss_url,
        "safedok": os.environ.get("SAFEDOK_URL", "").strip(),
        "rolemd": os.environ.get("ROLEMD_URL", "").strip() or oss_url,
        "vestmd": os.environ.get("VESTMD_URL", "").strip(),
        "agentapis": os.environ.get("AGENTAPIS_URL", "").strip() or oss_url,
        "syncdok": os.environ.get("SYNCDOK_URL", "").strip(),
        "fromfive": os.environ.get("FROMFIVE_URL", "").strip() or oss_url,
        "leowser": os.environ.get("LEOWSER_URL", "").strip(),
        "vroker": os.environ.get("VROKER_URL", "").strip() or oss_url,
        "wayve": os.environ.get("WAYVE_URL", "").strip(),
        "kaged": os.environ.get("KAGED_URL", "").strip(),
        "knokup": os.environ.get("KNOKUP_URL", "").strip(),
        "relaypad": os.environ.get("RELAYPAD_URL", "").strip(),
        "toolskim": os.environ.get("TOOLSKIM_URL", "").strip(),
        "memseal": os.environ.get("MEMSEAL_URL", "").strip(),
        "sigpass": os.environ.get("SIGPASS_URL", "").strip(),
        "clearsip": os.environ.get("CLEARSIP_URL", "").strip(),
        "brefin": os.environ.get("BREFIN_URL", "").strip(),
        "gorigate": os.environ.get("GORIGATE_URL", "").strip(),
        "cellvane": os.environ.get("CELLVANE_URL", "").strip(),
        "siftdex": os.environ.get("SIFTDEX_URL", "").strip(),
        "spanproof": os.environ.get("SPANPROOF_URL", "").strip(),
        "mimeroom": os.environ.get("MIMEROOM_URL", "").strip(),
        "podtap": os.environ.get("PODTAP_URL", "").strip(),
        "keyhelm": os.environ.get("KEYHELM_URL", "").strip(),
    }
    return {k: v for k, v in mapping.items() if v}


class _EreOnServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        addr: Tuple[str, int],
        handler_cls,
        registry: ServiceRegistry,
        web_dir: Path,
        *,
        api_token: Optional[str] = None,
        upstream_token: Optional[str] = None,
        breakers: Optional[CircuitBreakerRegistry] = None,
        idempotency: Optional[IdempotencyCache] = None,
    ):
        self.registry = registry
        self.web_dir = web_dir
        self.themes = ThemeRegistry(web_dir / "themes")
        self.api_token = api_token
        self.upstream_token = upstream_token
        self.breakers = breakers or CircuitBreakerRegistry()
        self.task_state = TaskStateStore(persist_dir=os.environ.get('EREON_STATE_DIR') or None)
        self.idempotency = idempotency or IdempotencyCache()
        self.loop = ReferenceLoopOrchestrator(
            registry,
            upstream_token=upstream_token,
            breakers=self.breakers,
            idempotency=self.idempotency,
        )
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
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
        )

    def _send_bytes(self, status: int, data: bytes, content_type: str, req_id: str, extra_headers: Optional[Dict[str, str]] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._common_headers(req_id)
        for hk, hv in (extra_headers or {}).items():
            self.send_header(hk, hv)
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status: int, obj: Dict[str, Any], req_id: str, *, problem: bool = False, extra_headers: Optional[Dict[str, str]] = None) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        ctype = "application/problem+json; charset=utf-8" if problem else "application/json; charset=utf-8"
        self._send_bytes(status, raw, ctype, req_id, extra_headers=extra_headers)

    def _read_body(self, max_bytes: int = 1_048_576) -> bytes:
        n = int(self.headers.get("Content-Length") or "0")
        if n <= 0:
            return b""
        if n > max_bytes:
            raise ValueError("payload_too_large")
        return self.rfile.read(n)

    def _check_auth(self, req_id: str) -> bool:
        if not self.server.api_token:
            return True
        auth = (self.headers.get("Authorization") or "").strip()
        tok = auth[7:].strip() if auth.lower().startswith("bearer ") else (self.headers.get("X-Portal-Token") or "").strip()
        if not tok or not hmac.compare_digest(tok, self.server.api_token):
            self._send_json(
                401,
                _problem(401, "unauthorized", "Unauthorized", "Authentication required", self.path, retryable=False, trace_id=req_id),
                req_id,
                problem=True,
                extra_headers={"WWW-Authenticate": 'Bearer realm="ereon"'},
            )
            return False
        return True

    def _send_static(self, rel_name: str, req_id: str) -> None:
        fpath = (self.server.web_dir / rel_name).resolve()
        if not str(fpath).startswith(str(self.server.web_dir.resolve())) or not fpath.is_file():
            self._send_json(404, _problem(404, "not_found", "Not Found", "Asset not found", self.path, retryable=False, trace_id=req_id), req_id, problem=True)
            return
        ctype, _ = mimetypes.guess_type(str(fpath))
        self._send_bytes(200, fpath.read_bytes(), f"{ctype or 'application/octet-stream'}; charset=utf-8", req_id)

    def _send_sse_snapshot(self, req_id: str) -> None:
        svcs = self.server.registry.list_services(probe=False)
        payload = json.dumps(
            {
                "event": "gateway.heartbeat",
                "version": __version__,
                "contractsVersion": "0.2.2",
                "serviceCount": len(svcs),
                "configuredCount": sum(1 for s in svcs if s.get("configured")),
                "uptimeSeconds": round(time.time() - self.server.started_at, 1),
            },
            ensure_ascii=False,
        )
        body = f"event: heartbeat\ndata: {payload}\n\n".encode("utf-8")
        self._send_bytes(200, body, "text/event-stream; charset=utf-8", req_id)

    def _handle_reference_loop(self, req_id: str, *, stream_sse: bool = False) -> None:
        try:
            raw = self._read_body()
            body = json.loads(raw.decode("utf-8") if raw else "{}")
            if not isinstance(body, dict):
                raise ValueError("not_object")
        except Exception:
            self._send_json(400, _problem(400, "invalid_json", "Bad Request", "Invalid JSON payload", self.path, retryable=False, trace_id=req_id), req_id, problem=True)
            return

        idem_key = (self.headers.get("X-Idempotency-Key") or "").strip() or None
        events: List[Tuple[str, Dict[str, Any]]] = []
        try:
            result = self.server.loop.execute(
                body,
                idempotency_key=idem_key,
                event_sink=(lambda ev, data: events.append((ev, data))) if stream_sse else None,
            )
        except LookupError as exc:
            self._send_json(503, _problem(503, str(exc), "Service Unconfigured", f"Required loop service missing: {exc}", self.path, retryable=True, trace_id=req_id), req_id, problem=True)
            return
        except (CircuitOpenError, BulkheadFullError) as exc:
            ra = exc.retry_after_sec if isinstance(exc, CircuitOpenError) else 5
            self._send_json(503, _problem(503, "circuit_open", "Service Temporarily Isolated", str(exc), self.path, retryable=True, trace_id=req_id, retry_after_sec=ra), req_id, problem=True)
            return
        except PermissionError as exc:
            self._send_json(403, _problem(403, "loop_action_denied", "Action Denied", str(exc), self.path, retryable=False, trace_id=req_id), req_id, problem=True)
            return
        except Exception as exc:
            self._send_json(502, _problem(502, "loop_execution_failed", "Loop Execution Failed", str(exc), self.path, retryable=True, trace_id=req_id), req_id, problem=True)
            return

        if stream_sse:
            chunks = [f"event: {ev}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n" for ev, data in events]
            chunks.append(f"event: RESULT\ndata: {json.dumps(result, ensure_ascii=False)}\n\n")
            self._send_bytes(200, "".join(chunks).encode("utf-8"), "text/event-stream; charset=utf-8", req_id)
            return

        self._send_json(200, result, req_id)

    def _handle_proxy(self, method: str, svc_name: str, subpath: str, query: str, req_id: str) -> None:
        svc = self.server.registry.get_service(svc_name)
        if not svc:
            self._send_json(404, _problem(404, "service_not_found", "Not Found", f"Unknown service '{svc_name}'", self.path, retryable=False, trace_id=req_id), req_id, problem=True)
            return
        clean_sub = subpath or "/"
        if ".." in clean_sub.split("/"):
            self._send_json(400, _problem(400, "invalid_path", "Bad Request", "Path traversal blocked", self.path, retryable=False, trace_id=req_id), req_id, problem=True)
            return
        base_url = self.server.registry.get_endpoint(svc_name)
        if not base_url:
            self._send_json(
                503,
                _problem(503, "service_unconfigured", "Service Unconfigured", f"Service '{svc_name}' is not bound in this profile.", self.path, retryable=True, trace_id=req_id),
                req_id,
                problem=True,
            )
            return

        try:
            raw_body = self._read_body() if method in ("POST", "PUT", "DELETE", "PATCH") else None
        except ValueError:
            self._send_json(413, _problem(413, "payload_too_large", "Payload Too Large", "Request body exceeds 1 MiB", self.path, retryable=False, trace_id=req_id), req_id, problem=True)
            return

        target_url = f"{base_url}{clean_sub}" + (f"?{query}" if query else "")
        hdrs: Dict[str, str] = {"X-Request-Id": req_id, "User-Agent": f"ereon-gateway/{__version__}"}
        for hk in FORWARD_REQ_HEADERS:
            hv = self.headers.get(hk)
            if hv:
                hdrs[hk] = hv
        if self.headers.get("Authorization"):
            hdrs["Authorization"] = self.headers["Authorization"]
        elif self.server.upstream_token:
            hdrs["Authorization"] = f"Bearer {self.server.upstream_token}"
            hdrs["X-Portal-Token"] = self.server.upstream_token

        try:
            self.server.breakers.acquire(svc_name)
        except CircuitOpenError as exc:
            self._send_json(
                503,
                _problem(503, "circuit_open", "Service Temporarily Isolated", str(exc), self.path, retryable=True, trace_id=req_id, retry_after_sec=exc.retry_after_sec),
                req_id,
                problem=True,
            )
            return
        except BulkheadFullError as exc:
            self._send_json(
                503,
                _problem(503, "bulkhead_saturated", "Service Busy", str(exc), self.path, retryable=True, trace_id=req_id, retry_after_sec=2),
                req_id,
                problem=True,
            )
            return

        up_req = urllib.request.Request(target_url, data=raw_body if raw_body else None, headers=hdrs, method=method)
        try:
            timeout = self.server.breakers.timeout_for(svc_name)
            with urllib.request.urlopen(up_req, timeout=timeout) as resp:
                ctype = resp.headers.get("Content-Type") or "application/json; charset=utf-8"
                body_bytes = resp.read()
                self.server.breakers.release_success(svc_name)
                self._send_bytes(int(resp.status), body_bytes, ctype, req_id)
        except urllib.error.HTTPError as exc:
            code = int(exc.code)
            ctype = exc.headers.get("Content-Type") or "application/problem+json; charset=utf-8"
            err_bytes = exc.read()
            if code >= 500:
                self.server.breakers.release_failure(svc_name, f"http_{code}")
            else:
                self.server.breakers.release_neutral(svc_name)
            self._send_bytes(code, err_bytes, ctype, req_id)
        except Exception as exc:
            self.server.breakers.release_failure(svc_name, type(exc).__name__)
            self._send_json(
                502,
                _problem(502, "upstream_unreachable", "Bad Gateway", f"Downstream service '{svc_name}' unreachable", self.path, retryable=True, trace_id=req_id),
                req_id,
                problem=True,
            )

    def _handle_chat(self, req_id: str) -> None:
        wayve_url = self.server.registry.get_endpoint("wayve")
        if not wayve_url:
            self._send_json(
                503,
                _problem(503, "router_unconfigured", "Router Unconfigured", "Bind WAYVE_URL to enable live routed chat.", "/v1/chat", retryable=True, trace_id=req_id),
                req_id,
                problem=True,
            )
            return
        try:
            raw = self._read_body()
            body = json.loads(raw.decode("utf-8") if raw else "{}")
        except Exception:
            self._send_json(400, _problem(400, "invalid_json", "Bad Request", "Invalid JSON payload", "/v1/chat", retryable=False, trace_id=req_id), req_id, problem=True)
            return

        payload: Dict[str, Any] = {
            "model": str(body.get("model") or "auto"),
            "messages": list(body.get("messages") or []),
        }
        if body.get("max_tokens"):
            payload["max_tokens"] = int(body["max_tokens"])
        if body.get("session_id"):
            payload["session_id"] = str(body["session_id"])

        hdrs = {
            "Content-Type": "application/json",
            "X-Request-Id": req_id,
            "User-Agent": f"ereon-gateway/{__version__}",
        }
        sess_hdr = (self.headers.get("X-Session-Id") or str(body.get("session_id") or "")).strip()
        if sess_hdr:
            hdrs["X-Session-Id"] = sess_hdr
        if self.server.upstream_token:
            hdrs["Authorization"] = f"Bearer {self.server.upstream_token}"

        try:
            self.server.breakers.acquire("wayve")
        except (CircuitOpenError, BulkheadFullError) as exc:
            self._send_json(503, _problem(503, "circuit_open", "Router Temporarily Isolated", str(exc), "/v1/chat", retryable=True, trace_id=req_id), req_id, problem=True)
            return

        up_req = urllib.request.Request(
            f"{wayve_url}/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=hdrs,
            method="POST",
        )
        try:
            with urllib.request.urlopen(up_req, timeout=self.server.breakers.timeout_for("wayve")) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                self.server.breakers.release_success("wayve")
                self._send_json(
                    200,
                    data,
                    req_id,
                    extra_headers={
                        "X-AI-Generated": "true",
                        "X-AI-Disclosure-Version": "1",
                        "X-AI-Disclosure-Jurisdiction": "KR-AI-Basic-Act-Art31,EU-AI-Act-Art50",
                    },
                )
        except urllib.error.HTTPError as exc:
            code = int(exc.code)
            ctype = exc.headers.get("Content-Type") or "application/problem+json; charset=utf-8"
            err_bytes = exc.read()
            if code >= 500:
                self.server.breakers.release_failure("wayve", f"http_{code}")
            else:
                self.server.breakers.release_neutral("wayve")
            self._send_bytes(code, err_bytes, ctype, req_id)
        except Exception as exc:
            self.server.breakers.release_failure("wayve", type(exc).__name__)
            self._send_json(502, _problem(502, "router_unreachable", "Bad Gateway", "wayve router unreachable", "/v1/chat", retryable=True, trace_id=req_id), req_id, problem=True)

    def _dispatch(self, method: str) -> None:
        req_id = self._request_id()
        raw_path = self.path.split("?", 1)[0]
        query = self.path.split("?", 1)[1] if "?" in self.path else ""
        path = raw_path if raw_path == "/" else raw_path.rstrip("/")

        if method == "GET" and path in ("/health", "/healthz"):
            self._send_json(200, {"ok": True, "service": "ereon", "version": __version__, "contractsVersion": "0.2.2"}, req_id)
            return
        if method == "GET" and path in ("/ready", "/readyz"):
            self._send_json(200, {"ok": True, "ready": True, "service": "ereon", "version": __version__}, req_id)
            return
        if method == "GET" and path == "/.well-known/sysruna-service.json":
            self._send_json(200, build_manifest(), req_id)
            return
        if method == "GET" and path == "/llms.txt":
            llms_path = Path(__file__).resolve().parent.parent / "llms.txt"
            data = llms_path.read_bytes() if llms_path.is_file() else b"# ereon\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=300")
            self.end_headers()
            self.wfile.write(data)
            return
        if method == "GET" and path == "/v1/onboarding/capabilities":
            self._send_json(200, get_ecosystem_capabilities(self.server.registry, __version__), req_id)
            return
        if method == "POST" and path == "/v1/steering/compile":
            try:
                raw_b = self._read_body()
                body = json.loads(raw_b.decode("utf-8")) if raw_b else {}
                compiled = compile_steering_update(str(body.get("text") or body.get("directive") or ""))
            except ValueError as exc:
                self._send_json(400, _problem(400, "invalid_steering", "Bad Request", str(exc), path, req_id), req_id, problem=True)
                return
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(400, _problem(400, "invalid_json", "Bad Request", "Invalid JSON body", path, req_id), req_id, problem=True)
                return
            self._send_json(200, compiled, req_id)
            return
        if method == "POST" and path == "/v1/onboarding/recommend":
            try:
                raw_b = self._read_body()
                body = json.loads(raw_b.decode("utf-8")) if raw_b else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(400, _problem(400, "invalid_json", "Bad Request", "Invalid JSON body", path, retryable=False, trace_id=req_id), req_id, problem=True)
                return
            status, payload = recommend_ecosystem_onboarding(body, self.server.registry, req_id)
            self._send_json(status, payload, req_id, problem=(status >= 400))
            return
        if method == "GET" and path == "/.well-known/oauth-protected-resource":
            proto = (self.headers.get("X-Forwarded-Proto") or "http").split(",", 1)[0].strip()
            host = (self.headers.get("Host") or "localhost").strip()
            self._send_json(
                200,
                {
                    "resource": f"{proto}://{host}",
                    "bearer_methods_supported": ["header"],
                    "mcp_protocol_version": "2026-07-28",
                    "resource_documentation": "https://github.com/Sysruna/ereon",
                },
                req_id,
            )
            return

        if not self._check_auth(req_id):
            return

        if method == "GET" and path in STATIC_FILES:
            self._send_static(STATIC_FILES[path], req_id)
            return
        m_ta = THEME_ASSET_RE.match(path)
        if method == "GET" and m_ta:
            self._send_static(f"themes/{m_ta.group(1)}", req_id)
            return
        if method == "GET" and path == "/v1/themes":
            items = self.server.themes.list_themes()
            self._send_json(200, {"manifestVersion": "0.3.0", "count": len(items), "themes": items}, req_id)
            return
        m_th = THEME_ITEM_RE.match(path)
        if method == "GET" and m_th:
            t = self.server.themes.get_theme(m_th.group(1))
            if not t:
                self._send_json(404, _problem(404, "theme_not_found", "Not Found", f"Unknown theme {m_th.group(1)!r}", path, retryable=False, trace_id=req_id), req_id, problem=True)
                return
            self._send_json(200, t, req_id)
            return
        if method == "POST" and path == "/v1/friends/onboard":
            try:
                raw = self._read_body()
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                self._send_json(400, _problem(400, "invalid_json", "Bad Request", "Malformed JSON body", path, retryable=False, trace_id=req_id), req_id, problem=True)
                return
            st, out = onboard_friend(self.server.registry, body, trace_id=req_id)
            self._send_json(st, out, req_id, problem=(st >= 400))
            return
        if method == "POST" and path == "/v1/tasks/state":
            try:
                raw = self._read_body()
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                self._send_json(400, _problem(400, "invalid_json", "Bad Request", "Malformed JSON body", path, retryable=False, trace_id=req_id), req_id, problem=True)
                return
            op = str(body.get("op") or "").strip().lower()
            tid = str(body.get("task_id") or "")
            try:
                if op == "init_plan":
                    out = self.server.task_state.init_plan(tid, str(body.get("goal") or ""), list(body.get("steps") or []))
                elif op == "verify_step":
                    out = self.server.task_state.verify_plan_step(tid, str(body.get("step_id") or ""), str(body.get("evidence") or ""), caller=str(body.get("caller") or "worker"))
                elif op == "append_steering":
                    out = self.server.task_state.append_steering(tid, mode=str(body.get("mode") or "constrain"), instruction=str(body.get("instruction") or ""), guardrails=body.get("guardrails"), steer_id=body.get("steer_id"))
                elif op == "resolve_steering":
                    out = self.server.task_state.resolve_steering(tid, str(body.get("steer_id") or ""), str(body.get("status") or ""), str(body.get("evidence") or ""))
                elif op == "transition_fsm":
                    out = self.server.task_state.transition_fsm(tid, str(body.get("state") or ""), str(body.get("reason") or ""))
                elif op == "write_handoff":
                    out = self.server.task_state.write_handoff(str(body.get("domain") or "general"), mode=str(body.get("mode") or "patch"), conclusions=body.get("conclusions"), sha=str(body.get("sha") or ""), open_issues=body.get("open_issues"), evidence_paths=body.get("evidence_paths"))
                elif op == "snapshot":
                    out = self.server.task_state.snapshot(tid)
                else:
                    self._send_json(400, _problem(400, "invalid_op", "Bad Request", f"Unsupported op '{op}'", path, retryable=False, trace_id=req_id), req_id, problem=True)
                    return
                self._send_json(200, {"ok": True, **out}, req_id)
            except PermissionError as exc:
                self._send_json(403, _problem(403, "verifier_only", "Forbidden", str(exc), path, retryable=False, trace_id=req_id), req_id, problem=True)
            except (ValueError, KeyError) as exc:
                self._send_json(400, _problem(400, "invalid_task_state", "Bad Request", str(exc), path, retryable=False, trace_id=req_id), req_id, problem=True)
            return
        if method == "POST" and path == "/v1/rooms/share":
            try:
                raw = self._read_body()
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                self._send_json(400, _problem(400, "invalid_json", "Bad Request", "Malformed JSON body", path, retryable=False, trace_id=req_id), req_id, problem=True)
                return
            st, out = coordinate_room_share(self.server.registry, body, trace_id=req_id)
            self._send_json(st, out, req_id, problem=(st >= 400))
            return
        if method == "GET" and path == "/v1/resilience":
            self._send_json(200, self.server.breakers.snapshot(), req_id)
            return
        if method == "GET" and path == "/v1/services":
            probe = "probe=1" in query or "probe=true" in query
            svcs = self.server.registry.list_services(probe=probe)
            bsnap = self.server.breakers.snapshot()["services"]
            for s in svcs:
                nm = str(s.get("name") or "")
                s["breaker"] = bsnap.get(nm, {"state": "closed"})
            healthy_cnt = sum(1 for s in svcs if (s.get("health") or {}).get("state") == "healthy")
            self._send_json(
                200,
                {
                    "schemaVersion": "0.2.2",
                    "version": __version__,
                    "contractsVersion": "0.2.2",
                    "count": len(svcs),
                    "configuredCount": sum(1 for s in svcs if s.get("configured")),
                    "healthyCount": healthy_cnt if probe else None,
                    "services": svcs,
                    "modes": {"default": "mobile-timeline", "expert": "pc-workspace"},
                },
                req_id,
            )
            return
        if method == "GET" and path == "/v1/events":
            self._send_sse_snapshot(req_id)
            return
        if method == "POST" and path == "/v1/chat":
            self._handle_chat(req_id)
            return
        if method == "POST" and path == "/v1/loop/execute":
            self._handle_reference_loop(req_id, stream_sse=False)
            return
        if method == "POST" and path == "/v1/loop/stream":
            self._handle_reference_loop(req_id, stream_sse=True)
            return

        m_p = PROXY_RE.match(raw_path)
        if m_p:
            self._handle_proxy(method, m_p.group(1), m_p.group(2) or "/", query, req_id)
            return

        m_h = SVC_HEALTH_RE.match(path)
        if method == "GET" and m_h:
            name = m_h.group(1)
            svc = self.server.registry.get_service(name)
            if not svc:
                self._send_json(404, _problem(404, "service_not_found", "Not Found", f"Unknown service '{name}'", path, retryable=False, trace_id=req_id), req_id, problem=True)
                return
            ep = self.server.registry.get_endpoint(name)
            if not ep:
                self._send_json(200, {"name": name, "state": "unconfigured", "reachable": False, "gracefulDegrade": True}, req_id)
                return
            res = self.server.registry.probe_fn(f"{ep}{self.server.registry.health_path_for(svc)}", 2.5)
            self._send_json(200, {"name": name, "state": "healthy" if res.get("reachable") else "degraded", **res}, req_id)
            return

        m_s = SVC_ITEM_RE.match(path)
        if method == "GET" and m_s:
            name = m_s.group(1)
            svc = self.server.registry.get_service(name)
            if not svc:
                self._send_json(404, _problem(404, "service_not_found", "Not Found", f"Unknown service '{name}'", path, retryable=False, trace_id=req_id), req_id, problem=True)
                return
            ep = self.server.registry.get_endpoint(name)
            self._send_json(200, {**svc, "configured": bool(ep)}, req_id)
            return

        self._send_json(404, _problem(404, "not_found", "Not Found", "Endpoint not found", path, retryable=False, trace_id=req_id), req_id, problem=True)

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")


def create_server(
    registry: Optional[ServiceRegistry] = None,
    *,
    host: str = "127.0.0.1",
    port: int = 8080,
    web_dir: Optional[Path] = None,
    api_token: Optional[str] = None,
    upstream_token: Optional[str] = None,
    breakers: Optional[CircuitBreakerRegistry] = None,
    idempotency: Optional[IdempotencyCache] = None,
) -> _EreOnServer:
    reg = registry or ServiceRegistry(DEFAULT_REGISTRY, endpoints=load_endpoints_from_env())
    return _EreOnServer(
        (host, port),
        EreOnHandler,
        reg,
        web_dir or DEFAULT_WEB_DIR,
        api_token=api_token if api_token is not None else (os.environ.get("EREON_API_TOKEN") or None),
        upstream_token=upstream_token if upstream_token is not None else (os.environ.get("EREON_UPSTREAM_TOKEN") or None),
        breakers=breakers,
        idempotency=idempotency,
    )
