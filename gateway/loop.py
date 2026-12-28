"""1st-Gen Agent-Native Control Plane Reference Loop with per-service fault isolation & graceful degradation:
memseal.recall -> toolskim.retrieve -> vestmd AuthZEN (EdDSA DPoP) -> [sigpass.session] -> kaged (+ 100-line slice) -> v0.2.2 receipt -> memseal.remember.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import __version__
from .dpop_ed25519 import EphemeralDpopKey
from .registry import ServiceRegistry
from .resilience import BulkheadFullError, CircuitBreakerRegistry, CircuitOpenError, IdempotencyCache

RECEIPT_REQUIRED_KEYS = (
    "receipt_version",
    "receipt_id",
    "receipt_type",
    "issued_at",
    "actor_urn",
    "outcome",
    "payload_digest",
)
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
URN_RE = re.compile(
    r"^urn:x-sysruna:(contract|schema|policy|tool|receipt|event|role|overlay|api|catalog|task|agent|owner|adapter):"
    r"[a-z0-9][a-z0-9.-]{0,62}/[a-z0-9][a-z0-9._-]{0,63}@(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
)

FALLBACK_SAFE_TOOLS: List[Dict[str, str]] = [
    {
        "urn": "urn:x-sysruna:tool:sysruna/kaged.exec_echo@0.2.2",
        "digest": "sha256:" + hashlib.sha256(b"sysruna/kaged.exec_echo@0.2.2").hexdigest(),
        "name": "kaged.exec_echo",
    }
]


def _local_slice_100(text: str, max_lines: int = 100) -> Tuple[str, int]:
    lines = str(text or "").splitlines()
    window = lines[: max(1, min(max_lines, 100))]
    return "\n".join(window), len(window)


def verify_v022_receipt_shape(rcpt: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Deterministic zero-dependency validator enforcing v0.2.2 receipt.schema.json invariants."""
    issues: List[str] = []
    if not isinstance(rcpt, dict):
        return False, ["receipt is not an object"]
    for req_k in RECEIPT_REQUIRED_KEYS:
        if req_k not in rcpt:
            issues.append(f"missing required field '{req_k}'")
    if rcpt.get("receipt_version") != "0.2.2":
        issues.append(f"invalid receipt_version '{rcpt.get('receipt_version')}'")
    if rcpt.get("receipt_type") not in ("execution", "decision", "settlement", "sync", "revocation"):
        issues.append(f"invalid receipt_type '{rcpt.get('receipt_type')}'")
    if rcpt.get("outcome") not in ("ok", "denied", "failed", "closed", "partial", "unknown"):
        issues.append(f"invalid outcome '{rcpt.get('outcome')}'")
    if not SHA256_RE.match(str(rcpt.get("payload_digest") or "")):
        issues.append("invalid payload_digest")
    if "prev_receipt_digest" in rcpt and not SHA256_RE.match(str(rcpt.get("prev_receipt_digest") or "")):
        issues.append("invalid prev_receipt_digest")
    if not URN_RE.match(str(rcpt.get("actor_urn") or "")):
        issues.append("invalid actor_urn")
    allowed_keys = {
        "receipt_version", "receipt_id", "receipt_type", "issued_at", "actor_urn", "target_urn",
        "policy_urn", "policy_digest", "outcome", "payload_digest", "prev_receipt_digest",
        "trace_id", "span_id", "counters", "signature",
    }
    extra = set(rcpt.keys()) - allowed_keys
    if extra:
        issues.append(f"unexpected additionalProperties: {sorted(extra)}")
    return len(issues) == 0, issues


class ReferenceLoopOrchestrator:
    def __init__(
        self,
        registry: ServiceRegistry,
        *,
        upstream_token: Optional[str] = None,
        breakers: Optional[CircuitBreakerRegistry] = None,
        idempotency: Optional[IdempotencyCache] = None,
    ):
        self.registry = registry
        self.upstream_token = upstream_token
        self.breakers = breakers or CircuitBreakerRegistry()
        self.idempotency = idempotency or IdempotencyCache()
        self.dpop_key = EphemeralDpopKey()

    def _call_service_json(
        self,
        service: str,
        url: str,
        *,
        method: str = "POST",
        body: Optional[Dict[str, Any]] = None,
        extra_headers: Optional[Dict[str, str]] = None,
        traceparent: str = "",
        trace_id: str = "",
        idempotent: bool = False,
    ) -> Tuple[int, Dict[str, Any]]:
        hdrs: Dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": f"ereon-loop/{__version__}",
        }
        if traceparent:
            hdrs["traceparent"] = traceparent
        if trace_id:
            hdrs["X-Trace-Id"] = trace_id
        if self.upstream_token:
            hdrs["Authorization"] = f"Bearer {self.upstream_token}"
        if extra_headers:
            hdrs.update(extra_headers)
        raw = None
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs["Content-Type"] = "application/json"

        timeout = self.breakers.timeout_for(service)
        max_retries = self.breakers.max_retries_for(method, idempotent=idempotent)
        last_exc: Optional[Exception] = None

        for attempt in range(max_retries + 1):
            self.breakers.acquire(service)
            req = urllib.request.Request(url, data=raw, headers=hdrs, method=method)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    status = int(resp.status)
                    data = json.loads(resp.read().decode("utf-8"))
                    self.breakers.release_success(service)
                    return status, data
            except urllib.error.HTTPError as exc:
                status = int(exc.code)
                txt = exc.read().decode("utf-8", errors="replace")
                try:
                    parsed = json.loads(txt)
                except Exception:
                    parsed = {"detail": txt}
                if status >= 500:
                    self.breakers.release_failure(service, f"http_{status}")
                    last_exc = RuntimeError(f"{service}_http_{status}")
                    if attempt < max_retries:
                        continue
                else:
                    self.breakers.release_neutral(service)
                return status, parsed
            except Exception as exc:
                self.breakers.release_failure(service, type(exc).__name__)
                last_exc = exc
                if attempt < max_retries:
                    continue
        raise RuntimeError(f"{service}_unreachable:{last_exc}")

    def execute(
        self,
        request_body: Dict[str, Any],
        *,
        idempotency_key: Optional[str] = None,
        event_sink: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        eff_idem = (idempotency_key or str(request_body.get("idempotencyKey") or "")).strip() or None
        cached = self.idempotency.get(eff_idem)
        if cached is not None:
            if event_sink is not None:
                event_sink("STATE_SNAPSHOT", {"type": "STATE_SNAPSHOT", "replayed": True, "traceId": cached.get("traceId")})
                event_sink("RUN_FINISHED", {"type": "RUN_FINISHED", "replayed": True, "outcome": cached.get("outcome")})
            return cached

        trace_hex = uuid.uuid4().hex
        span_hex = uuid.uuid4().hex[:16]
        trace_id = str(request_body.get("traceId") or f"tr_{trace_hex[:16]}")
        span_id = f"sp_{span_hex[:12]}"
        traceparent = f"00-{trace_hex}-{span_hex}-01"

        query = str(request_body.get("query") or "Execute isolated echo verification in sandbox").strip()
        argv = request_body.get("argv")
        if not isinstance(argv, list) or not argv:
            argv = ["echo", f"agent-native-loop-ok:{trace_id}"]
        argv_str = [str(x) for x in argv]

        policy_id = str(request_body.get("policyId") or "vest-github-code-pr")
        role_id = str(request_body.get("roleId") or "urn:rolemd:global:2512:software-developer")
        vest_tool = str(request_body.get("vestTool") or "github.get_file_contents")
        vest_params = dict(request_body.get("vestParams") or {})
        memory_note = request_body.get("memoryNote")
        target_origin = str(request_body.get("sigpassTargetOrigin") or request_body.get("poppyTargetOrigin") or "").strip()
        require_ext = bool(request_body.get("requireExternalDelegation", False))

        def _emit(ev_type: str, payload: Dict[str, Any]) -> None:
            if event_sink is not None:
                event_sink(ev_type, {"type": ev_type, "traceId": trace_id, **payload})

        t_start = time.monotonic()
        steps: List[Dict[str, Any]] = []
        degraded_services: List[str] = []
        _emit("RUN_STARTED", {"query": query, "traceparent": traceparent})

        # Stage 1: memseal.recall (graceful stateless degradation on failure/breaker-open)
        memseal_ep = self.registry.get_endpoint("memseal")
        if memseal_ep and bool(request_body.get("recallMemory", True)):
            _emit("STEP_STARTED", {"step": "memseal.recall"})
            t0 = time.monotonic()
            try:
                st, m_res = self._call_service_json(
                    "memseal",
                    f"{memseal_ep}/v1/memories/recall",
                    body={"query": query, "topK": 3},
                    traceparent=traceparent,
                    trace_id=trace_id,
                    idempotent=True,
                )
                if st == 200:
                    step1 = {
                        "step": "memseal.recall",
                        "status": "ok",
                        "httpStatus": st,
                        "recalledCount": len(m_res.get("memories") or []),
                        "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
                    }
                else:
                    degraded_services.append("memseal")
                    step1 = {"step": "memseal.recall", "status": "degraded_stateless", "httpStatus": st, "recalledCount": 0}
            except (CircuitOpenError, BulkheadFullError, RuntimeError) as exc:
                degraded_services.append("memseal")
                step1 = {"step": "memseal.recall", "status": "degraded_stateless", "reason": str(exc), "recalledCount": 0}
            steps.append(step1)
            _emit("STEP_FINISHED", step1)
        else:
            steps.append({"step": "memseal.recall", "status": "skipped", "recalledCount": 0})

        # Stage 2: toolskim.retrieve (graceful fallback to FALLBACK_SAFE_TOOLS on failure/breaker-open)
        toolskim_ep = self.registry.get_endpoint("toolskim")
        selected_tool_urn = FALLBACK_SAFE_TOOLS[0]["urn"]
        selected_tool_digest = FALLBACK_SAFE_TOOLS[0]["digest"]
        token_reduction = 0.0
        toolskim_available = False
        if toolskim_ep:
            _emit("STEP_STARTED", {"step": "toolskim.retrieve"})
            t0 = time.monotonic()
            try:
                st, ts_res = self._call_service_json(
                    "toolskim",
                    f"{toolskim_ep}/v1/tools/retrieve",
                    body={
                        "query": query,
                        "topK": 3,
                        "allowedNamespaces": request_body.get("allowedNamespaces"),
                        "denyTools": request_body.get("denyTools"),
                    },
                    traceparent=traceparent,
                    trace_id=trace_id,
                    idempotent=True,
                )
                if st == 200:
                    toolskim_available = True
                    tools = ts_res.get("tools") or []
                    if tools:
                        selected_tool_urn = str(tools[0].get("urn") or selected_tool_urn)
                        selected_tool_digest = str(tools[0].get("digest") or selected_tool_digest)
                    metrics = ts_res.get("metrics") or {}
                    token_reduction = float(metrics.get("tokenReductionRatio") or 0.0)
                    step2 = {
                        "step": "toolskim.retrieve",
                        "status": "ok",
                        "selectedToolUrn": selected_tool_urn,
                        "selectedToolDigest": selected_tool_digest,
                        "tokenReductionRatio": token_reduction,
                        "candidateCount": len(tools),
                        "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
                    }
                else:
                    degraded_services.append("toolskim")
                    step2 = {
                        "step": "toolskim.retrieve",
                        "status": "degraded_fallback",
                        "httpStatus": st,
                        "selectedToolUrn": selected_tool_urn,
                        "fallbackUsed": True,
                    }
            except (CircuitOpenError, BulkheadFullError, RuntimeError) as exc:
                degraded_services.append("toolskim")
                step2 = {
                    "step": "toolskim.retrieve",
                    "status": "degraded_fallback",
                    "reason": str(exc),
                    "selectedToolUrn": selected_tool_urn,
                    "fallbackUsed": True,
                }
            steps.append(step2)
            _emit("STEP_FINISHED", step2)
        else:
            degraded_services.append("toolskim")
            step2 = {
                "step": "toolskim.retrieve",
                "status": "degraded_fallback",
                "reason": "unconfigured",
                "selectedToolUrn": selected_tool_urn,
                "fallbackUsed": True,
            }
            steps.append(step2)
            _emit("STEP_FINISHED", step2)

        # Stage 3: vestmd OpenID AuthZEN 1.0 evaluation (FAIL-CLOSED security boundary!)
        vestmd_ep = self.registry.get_endpoint("vestmd")
        if not vestmd_ep:
            raise LookupError("vestmd_unconfigured")
        _emit("STEP_STARTED", {"step": "vestmd.authzen_evaluation"})
        t0 = time.monotonic()
        jkt = self.dpop_key.thumbprint_rfc7638()
        st_iss, iss_res = self._call_service_json(
            "vestmd",
            f"{vestmd_ep}/v1/vest/issue",
            body={
                "policy_id": policy_id,
                "role_id": role_id,
                "agent_id": "ereon-loop-agent",
                "delegated_user_id": "owner@sysruna.local",
                "dpop_jkt": jkt,
                "correlation_id": trace_id,
            },
            traceparent=traceparent,
            trace_id=trace_id,
        )
        if st_iss != 200 or not iss_res.get("vest_token"):
            raise PermissionError(f"vestmd_issue_rejected:{st_iss}:{iss_res.get('detail') or iss_res}")

        vest_token = str(iss_res["vest_token"])
        az_url = f"{vestmd_ep}/access/v1/evaluation"
        dpop_proof = self.dpop_key.create_proof("POST", az_url, vest_token)
        st_az, az_res = self._call_service_json(
            "vestmd",
            az_url,
            body={
                "subject": {"type": "agent", "id": "ereon-loop-agent"},
                "resource": {"type": selected_tool_urn, "id": vest_tool},
                "action": {"name": "invoke"},
                "context": {"params": vest_params, "htu": az_url, "htm": "POST"},
            },
            extra_headers={
                "Authorization": f"DPoP {vest_token}",
                "DPoP": dpop_proof,
                "Mcp-Method": "tools/call",
                "Mcp-Name": vest_tool,
            },
            traceparent=traceparent,
            trace_id=trace_id,
            idempotent=True,
        )
        az_ctx = az_res.get("context") or {}
        decision = bool(az_res.get("decision")) if st_az == 200 else False
        step_up_req = bool(az_ctx.get("step_up_required"))
        step3 = {
            "step": "vestmd.authzen_evaluation",
            "status": "ok" if decision else ("step_up_required" if step_up_req else "denied"),
            "httpStatus": st_az,
            "decision": decision,
            "vestCode": az_ctx.get("code"),
            "policyUrn": az_ctx.get("policy_urn"),
            "policyDigest": az_ctx.get("policy_digest"),
            "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
        }
        steps.append(step3)
        _emit("STEP_FINISHED", step3)

        if not decision:
            hitl_ticket = None
            knokup_ep = self.registry.get_endpoint("knokup")
            if step_up_req and knokup_ep:
                try:
                    st_k, k_res = self._call_service_json(
                        "knokup",
                        f"{knokup_ep}/v1/requests",
                        body={"kind": "approval", "prompt": f"Approve step-up for {vest_tool}?", "risk": "high", "ttlSeconds": 180},
                        traceparent=traceparent,
                        trace_id=trace_id,
                    )
                    if st_k in (200, 201):
                        hitl_ticket = {"requestId": k_res.get("requestId"), "status": k_res.get("status")}
                except (CircuitOpenError, BulkheadFullError, RuntimeError):
                    degraded_services.append("knokup")
            out_denied = {
                "ok": False,
                "outcome": "awaiting_hitl" if step_up_req else "denied",
                "retryable": False,
                "traceId": trace_id,
                "traceparent": traceparent,
                "degradedServices": sorted(set(degraded_services)),
                "steps": steps,
                "hitlTicket": hitl_ticket,
                "totalDurationMs": round((time.monotonic() - t_start) * 1000.0, 2),
            }
            _emit("RUN_FINISHED", out_denied)
            return out_denied

        # Stage 4a: Optional sigpass pairwise delegation (feature-disables cleanly when down unless required)
        sigpass_ep = self.registry.get_endpoint("sigpass")
        sigpass_summary = None
        if target_origin:
            _emit("STEP_STARTED", {"step": "sigpass.session"})
            t0 = time.monotonic()
            if not sigpass_ep:
                if require_ext:
                    raise LookupError("sigpass_unconfigured")
                degraded_services.append("sigpass")
                step_p = {"step": "sigpass.session", "status": "feature_disabled", "featureDisabled": "external_delegation"}
            else:
                try:
                    st_p, p_res = self._call_service_json(
                        "sigpass",
                        f"{sigpass_ep}/v1/poppy/session",
                        body={"targetOrigin": target_origin, "scopes": ["tool:invoke"], "traceId": trace_id},
                        traceparent=traceparent,
                        trace_id=trace_id,
                    )
                    if st_p == 200:
                        sigpass_summary = {
                            "pairwiseSub": p_res.get("pairwiseSub"),
                            "resource": p_res.get("resource"),
                            "receiptId": (p_res.get("receipt") or {}).get("receipt_id"),
                        }
                        step_p = {
                            "step": "sigpass.session",
                            "status": "ok",
                            "httpStatus": st_p,
                            "pairwiseSub": sigpass_summary["pairwiseSub"],
                            "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
                        }
                    else:
                        if require_ext:
                            raise RuntimeError(f"sigpass_failed:{st_p}")
                        degraded_services.append("sigpass")
                        step_p = {"step": "sigpass.session", "status": "feature_disabled", "featureDisabled": "external_delegation", "httpStatus": st_p}
                except (CircuitOpenError, BulkheadFullError, RuntimeError) as exc:
                    if require_ext:
                        raise
                    degraded_services.append("sigpass")
                    step_p = {"step": "sigpass.session", "status": "feature_disabled", "featureDisabled": "external_delegation", "reason": str(exc)}
            steps.append(step_p)
            _emit("STEP_FINISHED", step_p)

        # Stage 4a: gorigate Fast-Path Fail-Closed ACS guardian (optional unless configured or required)
        gorigate_ep = self.registry.get_endpoint("gorigate")
        if gorigate_ep:
            _emit("STEP_STARTED", {"step": "gorigate.guardian"})
            t0 = time.monotonic()
            tool_name = str(selected_tool_urn.split("/")[-1].split("@")[0] if "/" in selected_tool_urn else "kaged.exec_echo")
            try:
                st_gg, gg_res = self._call_service_json(
                    "gorigate",
                    f"{gorigate_ep}/v1/guardian/evaluate",
                    body={
                        "toolName": tool_name,
                        "method": "tools/call",
                        "impact": str(request_body.get("toolImpact") or "consequential"),
                        "actorUrn": f"urn:x-sysruna:agent:sysruna/ereon-loop@{__version__}",
                        "targetUrn": selected_tool_urn,
                        "traceId": trace_id,
                    },
                    headers={"Mcp-Method": "tools/call", "Mcp-Name": tool_name},
                    trace_id=trace_id,
                )
            except (CircuitOpenError, BulkheadFullError, Exception) as exc:
                raise PermissionError(f"gorigate_unavailable_fail_closed:{exc}") from exc
            if st_gg != 200 or not bool((gg_res or {}).get("allow")):
                raise PermissionError(f"gorigate_denied:{st_gg}:{(gg_res or {}).get('reason') or gg_res}")
            step_gg = {
                "step": "gorigate.guardian",
                "status": "ok",
                "httpStatus": st_gg,
                "verdict": gg_res.get("verdict"),
                "chainId": gg_res.get("chainId"),
                "receiptId": (gg_res.get("receipt") or {}).get("receipt_id"),
                "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
            }
            steps.append(step_gg)
            _emit("STEP_FINISHED", step_gg)
        elif bool(request_body.get("requireGorigate")):
            raise PermissionError("gorigate_required_but_unconfigured")
        else:
            steps.append({"step": "gorigate.guardian", "status": "skipped"})

        # Stage 4b: kaged isolated execution (FAIL-CLOSED execution boundary!)
        kaged_ep = self.registry.get_endpoint("kaged")
        if not kaged_ep:
            raise LookupError("kaged_unconfigured")
        _emit("STEP_STARTED", {"step": "kaged.exec"})
        t0 = time.monotonic()
        st_ex, ex_res = self._call_service_json(
            "kaged",
            f"{kaged_ep}/v1/exec",
            body={
                "argv": argv_str,
                "actorUrn": f"urn:x-sysruna:agent:sysruna/ereon-loop@{__version__}",
                "targetUrn": selected_tool_urn,
                "policyUrn": az_ctx.get("policy_urn"),
                "policyDigest": az_ctx.get("policy_digest"),
                "traceId": trace_id,
                "spanId": span_id,
            },
            traceparent=traceparent,
            trace_id=trace_id,
        )
        if st_ex != 200:
            raise PermissionError(f"kaged_rejected:{st_ex}:{ex_res.get('detail') or ex_res}")

        raw_stdout = str(ex_res.get("stdout") or "")
        sliced_stdout, sliced_lines = _local_slice_100(raw_stdout, 100)
        if toolskim_ep and toolskim_available:
            try:
                st_sl, sl_res = self._call_service_json(
                    "toolskim",
                    f"{toolskim_ep}/v1/context/slice",
                    body={"content": raw_stdout, "maxLines": 100},
                    traceparent=traceparent,
                    trace_id=trace_id,
                    idempotent=True,
                )
                if st_sl == 200:
                    sliced_stdout = str(sl_res.get("slice", sliced_stdout))
                    sliced_lines = int(sl_res.get("returnedLines", sliced_lines))
            except (CircuitOpenError, BulkheadFullError, RuntimeError):
                degraded_services.append("toolskim")

        step4 = {
            "step": "kaged.exec",
            "status": "ok",
            "exitCode": ex_res.get("exitCode"),
            "receiptId": ex_res.get("receiptId"),
            "slicedLines": sliced_lines,
            "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
        }
        steps.append(step4)
        _emit("STEP_FINISHED", step4)

        # Stage 5: Verify v0.2.2 receipt.schema.json contract invariants
        _emit("STEP_STARTED", {"step": "contracts.verify_receipt"})
        receipt = ex_res.get("receipt") or {}
        rcpt_ok, rcpt_issues = verify_v022_receipt_shape(receipt)
        step5 = {
            "step": "contracts.verify_receipt",
            "status": "ok" if rcpt_ok else "failed",
            "contractsVersion": "0.2.2",
            "receiptValid": rcpt_ok,
            "issues": rcpt_issues,
            "payloadDigest": receipt.get("payload_digest"),
        }
        steps.append(step5)
        _emit("STEP_FINISHED", step5)
        if not rcpt_ok:
            raise RuntimeError(f"invalid_v022_receipt:{rcpt_issues}")

        # Stage 6: memseal.remember (graceful stateless degradation on failure/breaker-open)
        mem_saved = None
        if memseal_ep and bool(request_body.get("rememberOutcome", True)):
            _emit("STEP_STARTED", {"step": "memseal.remember"})
            t0 = time.monotonic()
            note_txt = str(memory_note or f"Completed loop for '{query}' -> tool {selected_tool_urn}")
            if "memseal" in degraded_services:
                step6 = {"step": "memseal.remember", "status": "degraded_stateless", "reason": "skipped_after_recall_degradation"}
            else:
                try:
                    st_rem, rem_res = self._call_service_json(
                        "memseal",
                        f"{memseal_ep}/v1/memories/remember",
                        body={
                            "content": note_txt,
                            "memoryType": "episodic",
                            "entities": list(request_body.get("entities") or []),
                            "toolReceiptId": str(receipt["receipt_id"]),
                            "sourceType": "tool_receipt",
                        },
                        traceparent=traceparent,
                        trace_id=trace_id,
                    )
                    if st_rem in (200, 201):
                        mem_saved = {
                            "memoryId": rem_res.get("memoryId"),
                            "content": rem_res.get("content"),
                            "toolReceiptId": rem_res.get("toolReceiptId"),
                            "piiGate": rem_res.get("piiGate"),
                        }
                        step6 = {
                            "step": "memseal.remember",
                            "status": "ok",
                            "httpStatus": st_rem,
                            "memoryId": mem_saved["memoryId"],
                            "piiRedactedCount": (mem_saved["piiGate"] or {}).get("redactedCount", 0),
                            "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
                        }
                    else:
                        degraded_services.append("memseal")
                        step6 = {"step": "memseal.remember", "status": "degraded_stateless", "httpStatus": st_rem}
                except (CircuitOpenError, BulkheadFullError, RuntimeError) as exc:
                    degraded_services.append("memseal")
                    step6 = {"step": "memseal.remember", "status": "degraded_stateless", "reason": str(exc)}
            steps.append(step6)
            _emit("STEP_FINISHED", step6)

        final_result = {
            "ok": True,
            "outcome": "ok",
            "replayed": False,
            "contractsVersion": "0.2.2",
            "traceId": trace_id,
            "spanId": span_id,
            "traceparent": traceparent,
            "degradedServices": sorted(set(degraded_services)),
            "selectedTool": {
                "urn": selected_tool_urn,
                "digest": selected_tool_digest,
                "tokenReductionRatio": token_reduction,
            },
            "outputSlice": sliced_stdout,
            "receipt": receipt,
            "sigpassSession": sigpass_summary,
            "memoryRecord": mem_saved,
            "steps": steps,
            "totalDurationMs": round((time.monotonic() - t_start) * 1000.0, 2),
        }
        self.idempotency.put(eff_idem, final_result)
        _emit("STATE_SNAPSHOT", {"degradedServices": final_result["degradedServices"], "receiptId": receipt.get("receipt_id")})
        _emit("RUN_FINISHED", {"outcome": "ok", "receiptId": receipt.get("receipt_id"), "totalDurationMs": final_result["totalDurationMs"]})
        return final_result
