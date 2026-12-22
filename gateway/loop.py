"""1st-Gen Agent-Native Control Plane Reference Loop:
memdok.recall -> toolfuse.retrieve -> vestmd AuthZEN (EdDSA DPoP) -> kaged (+ toolfuse 100-line slice) -> v0.2.2 receipt verification -> memdok.remember.
"""

from __future__ import annotations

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
    def __init__(self, registry: ServiceRegistry, *, upstream_token: Optional[str] = None):
        self.registry = registry
        self.upstream_token = upstream_token
        self.dpop_key = EphemeralDpopKey()

    def _call_json(
        self,
        url: str,
        *,
        method: str = "POST",
        body: Optional[Dict[str, Any]] = None,
        extra_headers: Optional[Dict[str, str]] = None,
        traceparent: str = "",
        trace_id: str = "",
        timeout: float = 10.0,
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
        req = urllib.request.Request(url, data=raw, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return int(resp.status), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            txt = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(txt)
            except Exception:
                parsed = {"detail": txt}
            return int(exc.code), parsed

    def execute(
        self,
        request_body: Dict[str, Any],
        *,
        event_sink: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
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
        target_origin = str(request_body.get("poppyTargetOrigin") or "").strip()

        def _emit(ev_type: str, payload: Dict[str, Any]) -> None:
            if event_sink is not None:
                event_sink(ev_type, {"type": ev_type, "traceId": trace_id, **payload})

        t_start = time.monotonic()
        steps: List[Dict[str, Any]] = []
        _emit("RUN_STARTED", {"query": query, "traceparent": traceparent})

        # Stage 1: memdok.recall (optional clean context)
        memdok_ep = self.registry.get_endpoint("memdok")
        if memdok_ep and bool(request_body.get("recallMemory", True)):
            _emit("STEP_STARTED", {"step": "memdok.recall"})
            t0 = time.monotonic()
            st, m_res = self._call_json(
                f"{memdok_ep}/v1/memories/recall",
                body={"query": query, "topK": 3},
                traceparent=traceparent,
                trace_id=trace_id,
            )
            step1 = {
                "step": "memdok.recall",
                "status": "ok" if st == 200 else "degraded",
                "httpStatus": st,
                "recalledCount": len(m_res.get("memories") or []) if st == 200 else 0,
                "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
            }
            steps.append(step1)
            _emit("STEP_FINISHED", step1)
        else:
            steps.append({"step": "memdok.recall", "status": "skipped", "recalledCount": 0})

        # Stage 2: toolfuse.retrieve (Discovery First & >=80% schema compression)
        toolfuse_ep = self.registry.get_endpoint("toolfuse")
        selected_tool_urn = "urn:x-sysruna:tool:sysruna/kaged.exec_echo@0.2.2"
        selected_tool_digest = "sha256:" + ("0" * 64)
        token_reduction = 0.0
        if toolfuse_ep:
            _emit("STEP_STARTED", {"step": "toolfuse.retrieve"})
            t0 = time.monotonic()
            st, tf_res = self._call_json(
                f"{toolfuse_ep}/v1/tools/retrieve",
                body={"query": query, "topK": 3},
                traceparent=traceparent,
                trace_id=trace_id,
            )
            if st != 200:
                raise RuntimeError(f"toolfuse_failed:{st}")
            tools = tf_res.get("tools") or []
            if tools:
                selected_tool_urn = str(tools[0].get("urn") or selected_tool_urn)
                selected_tool_digest = str(tools[0].get("digest") or selected_tool_digest)
            metrics = tf_res.get("metrics") or {}
            token_reduction = float(metrics.get("tokenReductionRatio") or 0.0)
            step2 = {
                "step": "toolfuse.retrieve",
                "status": "ok",
                "selectedToolUrn": selected_tool_urn,
                "selectedToolDigest": selected_tool_digest,
                "tokenReductionRatio": token_reduction,
                "candidateCount": len(tools),
                "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
            }
            steps.append(step2)
            _emit("STEP_FINISHED", step2)
        else:
            raise LookupError("toolfuse_unconfigured")

        # Stage 3: vestmd OpenID AuthZEN 1.0 evaluation (with real Ed25519 DPoP sender-constrained token)
        vestmd_ep = self.registry.get_endpoint("vestmd")
        if not vestmd_ep:
            raise LookupError("vestmd_unconfigured")
        _emit("STEP_STARTED", {"step": "vestmd.authzen_evaluation"})
        t0 = time.monotonic()
        jkt = self.dpop_key.thumbprint_rfc7638()
        st_iss, iss_res = self._call_json(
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
        st_az, az_res = self._call_json(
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
                st_k, k_res = self._call_json(
                    f"{knokup_ep}/v1/requests",
                    body={"kind": "approval", "prompt": f"Approve step-up for {vest_tool}?", "risk": "high", "ttlSeconds": 180},
                    traceparent=traceparent,
                    trace_id=trace_id,
                )
                if st_k in (200, 201):
                    hitl_ticket = {"requestId": k_res.get("requestId"), "status": k_res.get("status")}
            out_denied = {
                "ok": False,
                "outcome": "awaiting_hitl" if step_up_req else "denied",
                "retryable": False,
                "traceId": trace_id,
                "traceparent": traceparent,
                "steps": steps,
                "hitlTicket": hitl_ticket,
                "totalDurationMs": round((time.monotonic() - t_start) * 1000.0, 2),
            }
            _emit("RUN_FINISHED", out_denied)
            return out_denied

        # Stage 4: Optional poppy-bridge pairwise delegation + kaged isolated execution + toolfuse 100-line slice
        poppy_ep = self.registry.get_endpoint("poppy-bridge")
        poppy_summary = None
        if target_origin and poppy_ep:
            _emit("STEP_STARTED", {"step": "poppy_bridge.session"})
            t0 = time.monotonic()
            st_p, p_res = self._call_json(
                f"{poppy_ep}/v1/poppy/session",
                body={"targetOrigin": target_origin, "scopes": ["tool:invoke"], "traceId": trace_id},
                traceparent=traceparent,
                trace_id=trace_id,
            )
            if st_p == 200:
                poppy_summary = {
                    "pairwiseSub": p_res.get("pairwiseSub"),
                    "resource": p_res.get("resource"),
                    "receiptId": (p_res.get("receipt") or {}).get("receipt_id"),
                }
            step_p = {
                "step": "poppy_bridge.session",
                "status": "ok" if st_p == 200 else "failed",
                "httpStatus": st_p,
                "pairwiseSub": poppy_summary["pairwiseSub"] if poppy_summary else None,
                "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
            }
            steps.append(step_p)
            _emit("STEP_FINISHED", step_p)

        kaged_ep = self.registry.get_endpoint("kaged")
        if not kaged_ep:
            raise LookupError("kaged_unconfigured")
        _emit("STEP_STARTED", {"step": "kaged.exec"})
        t0 = time.monotonic()
        st_ex, ex_res = self._call_json(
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
        st_sl, sl_res = self._call_json(
            f"{toolfuse_ep}/v1/context/slice",
            body={"content": raw_stdout, "maxLines": 100},
            traceparent=traceparent,
            trace_id=trace_id,
        )
        sliced_stdout = sl_res.get("slice", raw_stdout) if st_sl == 200 else raw_stdout
        step4 = {
            "step": "kaged.exec",
            "status": "ok",
            "exitCode": ex_res.get("exitCode"),
            "receiptId": ex_res.get("receiptId"),
            "slicedLines": sl_res.get("returnedLines", len(raw_stdout.splitlines())) if st_sl == 200 else len(raw_stdout.splitlines()),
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

        # Stage 6: memdok.remember (Pre-Memory PII Gate + receipt_id provenance)
        mem_saved = None
        if memdok_ep and bool(request_body.get("rememberOutcome", True)):
            _emit("STEP_STARTED", {"step": "memdok.remember"})
            t0 = time.monotonic()
            note_txt = str(memory_note or f"Completed loop for '{query}' -> tool {selected_tool_urn}")
            st_rem, rem_res = self._call_json(
                f"{memdok_ep}/v1/memories/remember",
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
                "step": "memdok.remember",
                "status": "ok" if st_rem in (200, 201) else "degraded",
                "httpStatus": st_rem,
                "memoryId": mem_saved["memoryId"] if mem_saved else None,
                "piiRedactedCount": (mem_saved["piiGate"] or {}).get("redactedCount", 0) if mem_saved else 0,
                "durationMs": round((time.monotonic() - t0) * 1000.0, 2),
            }
            steps.append(step6)
            _emit("STEP_FINISHED", step6)

        final_result = {
            "ok": True,
            "outcome": "ok",
            "contractsVersion": "0.2.2",
            "traceId": trace_id,
            "spanId": span_id,
            "traceparent": traceparent,
            "selectedTool": {
                "urn": selected_tool_urn,
                "digest": selected_tool_digest,
                "tokenReductionRatio": token_reduction,
            },
            "outputSlice": sliced_stdout,
            "receipt": receipt,
            "poppySession": poppy_summary,
            "memoryRecord": mem_saved,
            "steps": steps,
            "totalDurationMs": round((time.monotonic() - t_start) * 1000.0, 2),
        }
        _emit("RUN_FINISHED", {"outcome": "ok", "receiptId": receipt.get("receipt_id"), "totalDurationMs": final_result["totalDurationMs"]})
        return final_result
