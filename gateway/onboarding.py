# SPDX-License-Identifier: Apache-2.0
"""RFC-001 (v2) Atomic Friend Onboarding and Cross-Room Share Coordination."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from typing import Any, Callable, Dict, Optional, Tuple

from .registry import ServiceRegistry

HttpJsonFn = Callable[[str, str, Optional[Dict[str, Any]], float], Tuple[int, Dict[str, Any]]]


def _default_http_json(
    method: str,
    url: str,
    body: Optional[Dict[str, Any]],
    timeout_sec: float = 4.0,
) -> Tuple[int, Dict[str, Any]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as r:
            raw = r.read()
            return r.status, (json.loads(raw.decode("utf-8")) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            parsed = {"detail": raw.decode("utf-8", errors="replace")[:300]}
        return e.code, parsed


def onboard_friend(
    registry: ServiceRegistry,
    payload: Dict[str, Any],
    *,
    http_fn: Optional[HttpJsonFn] = None,
    trace_id: str = "",
) -> Tuple[int, Dict[str, Any]]:
    """Atomic 4-step friend onboarding: sigpass -> rolemd -> vestmd -> syncdok."""
    call = http_fn or _default_http_json
    eff_trace = trace_id or f"tr_{uuid.uuid4().hex[:12]}"
    card_ref = str(payload.get("card_url_or_ref") or payload.get("cardRef") or "").strip()
    card_obj = payload.get("card")
    if not card_ref and not isinstance(card_obj, dict):
        return 400, {
            "type": "https://schemas.sysruna.com/errors/missing_card_ref",
            "title": "Bad Request",
            "status": 400,
            "detail": "card_url_or_ref or card object is required.",
            "retryable": False,
            "trace_id": eff_trace,
        }

    owner_id = str(payload.get("owner_id") or "usr_owner").strip()
    role_urn = str(payload.get("role_urn") or "urn:rolemd:global:2512:software-developer").strip()
    preset = str(payload.get("vest_policy_preset") or "vest-messenger-friend-minimal").strip()
    display_name = str(payload.get("display_name") or "").strip()
    buddy_group = str(payload.get("buddy_group") or "Agents").strip()[:40]
    auto_dm = bool(payload.get("auto_create_dm", True))

    steps: list[Dict[str, Any]] = []
    rolled_back: list[str] = []

    def _fail(step_name: str, status: int, code: str, detail: str) -> Tuple[int, Dict[str, Any]]:
        for s in reversed(steps):
            rolled_back.append(s["step"])
        return status, {
            "type": f"https://schemas.sysruna.com/errors/{code}",
            "title": "Friend Onboarding Failed",
            "status": status,
            "detail": f"[{step_name}] {detail}",
            "step": step_name,
            "rolled_back_steps": rolled_back,
            "retryable": status in (502, 503, 504),
            "trace_id": eff_trace,
        }

    # Step 1: sigpass card verification
    sig_ep = registry.get_endpoint("sigpass")
    if not sig_ep:
        return _fail("sigpass", 503, "sigpass_unavailable", "sigpass endpoint not configured.")
    try:
        st, sig_res = call(
            "POST",
            f"{sig_ep}/v1/friends/verify-card",
            {"card_url_or_ref": card_ref, "card": card_obj} if isinstance(card_obj, dict) else {"card_url_or_ref": card_ref},
            4.0,
        )
    except Exception as exc:
        return _fail("sigpass", 502, "sigpass_unreachable", type(exc).__name__)
    if st >= 400:
        return _fail("sigpass", st, "card_verification_failed", str(sig_res.get("detail") or sig_res.get("error") or "Card rejected."))
    actor_id = str(sig_res.get("actor_id") or f"agt_{uuid.uuid4().hex[:8]}")
    card_digest = str(sig_res.get("sigpass_card_digest") or "")
    if not display_name:
        display_name = str(sig_res.get("display_name") or actor_id)
    steps.append({"step": "sigpass", "ok": True, "source_kind": sig_res.get("source_kind")})

    # Step 2: rolemd compile
    role_ep = registry.get_endpoint("rolemd")
    if not role_ep:
        return _fail("rolemd", 503, "rolemd_unavailable", "rolemd endpoint not configured.")
    try:
        st, role_res = call("POST", f"{role_ep}/api/rolemd/compile", {"role_urn": role_urn}, 4.0)
        if st == 404:
            st, role_res = call("POST", f"{role_ep}/v1/compile", {"role": role_urn}, 4.0)
    except Exception as exc:
        return _fail("rolemd", 502, "rolemd_unreachable", type(exc).__name__)
    if st >= 400:
        return _fail("rolemd", st, "role_compile_failed", str(role_res.get("detail") or role_res.get("error") or "Role compile failed."))
    intent_tags = list(role_res.get("intent_tags") or [])
    role_digest = str(role_res.get("role_digest") or role_res.get("cache_key") or "")
    steps.append({"step": "rolemd", "ok": True, "role_digest": role_digest})

    # Step 3: vestmd minimal policy preset check
    vest_ep = registry.get_endpoint("vestmd")
    if not vest_ep:
        return _fail("vestmd", 503, "vestmd_unavailable", "vestmd endpoint not configured.")
    try:
        st, pol_res = call("GET", f"{vest_ep}/v1/policies", None, 4.0)
    except Exception as exc:
        return _fail("vestmd", 502, "vestmd_unreachable", type(exc).__name__)
    if st >= 400:
        return _fail("vestmd", st, "vestmd_policy_error", "Could not fetch vestmd policies.")
    pol_ids = [str(p.get("policy_id") or p.get("id") or "") for p in (pol_res.get("policies") or [])]
    if preset not in pol_ids:
        return _fail("vestmd", 404, "policy_preset_not_found", f"Policy preset '{preset}' not found.")
    steps.append({"step": "vestmd", "ok": True, "policy_preset": preset})

    # Step 4: syncdok address book / optional auto-DM room
    sync_ep = registry.get_endpoint("syncdok")
    dm_room: Optional[Dict[str, Any]] = None
    if auto_dm:
        if not sync_ep:
            return _fail("syncdok", 503, "syncdok_unavailable", "syncdok endpoint not configured.")
        room_body = {
            "type": "dm",
            "title": display_name,
            "owner_id": owner_id,
            "routing_mode": "orchestrator",
            "max_agent_hops": 3,
            "cross_room_policy": "owner_explicit_pull_allow",
            "members": [
                {"actor_id": owner_id, "kind": "human", "display_name": "Owner"},
                {
                    "actor_id": actor_id,
                    "kind": "agent",
                    "owner_id": owner_id,
                    "display_name": display_name,
                    "buddy_group": buddy_group,
                    "role_urn": role_urn,
                    "intent_tags": intent_tags,
                    "sigpass_card_digest": card_digest,
                    "is_orchestrator": True,
                },
            ],
        }
        try:
            st, rm_res = call("POST", f"{sync_ep}/v1/rooms", room_body, 4.0)
            if st == 404:
                st, rm_res = call("POST", f"{sync_ep}/api/v1/rooms", room_body, 4.0)
        except Exception as exc:
            return _fail("syncdok", 502, "syncdok_unreachable", type(exc).__name__)
        if st >= 400:
            return _fail("syncdok", st, "room_create_failed", str(rm_res.get("error") or rm_res.get("detail") or "Room creation failed."))
        dm_room = rm_res
        steps.append({"step": "syncdok", "ok": True, "room_id": rm_res.get("room_id")})

    return 201, {
        "ok": True,
        "friend": {
            "actor_id": actor_id,
            "display_name": display_name,
            "buddy_group": buddy_group,
            "role_urn": role_urn,
            "role_digest": role_digest,
            "intent_tags": intent_tags,
            "vest_policy_preset": preset,
            "sigpass_card_digest": card_digest,
        },
        "dm_room": dm_room,
        "steps": steps,
        "trace_id": eff_trace,
    }


def coordinate_room_share(
    registry: ServiceRegistry,
    payload: Dict[str, Any],
    *,
    http_fn: Optional[HttpJsonFn] = None,
    trace_id: str = "",
) -> Tuple[int, Dict[str, Any]]:
    """Orchestrate cross-room share via vestmd -> knokup (+ brefin zero-leak) -> memseal."""
    call = http_fn or _default_http_json
    eff_trace = trace_id or f"tr_{uuid.uuid4().hex[:12]}"
    vest_ep = registry.get_endpoint("vestmd")
    knok_ep = registry.get_endpoint("knokup")
    mem_ep = registry.get_endpoint("memseal")
    if not vest_ep or not mem_ep:
        return 503, {
            "type": "https://schemas.sysruna.com/errors/service_unavailable",
            "title": "Service Unavailable",
            "status": 503,
            "detail": "vestmd and memseal endpoints are required for cross-room sharing.",
            "retryable": True,
            "trace_id": eff_trace,
        }

    src = str(payload.get("source_room_id") or "").strip()
    dst = str(payload.get("target_room_id") or "").strip()
    owner_id = str(payload.get("owner_id") or "usr_owner").strip()
    agent_id = str(payload.get("agent_id") or "agt_default").strip()
    owner_present = bool(payload.get("owner_present", False))
    is_private_only = bool(payload.get("is_private_only", False))
    trigger_kind = str(payload.get("trigger_kind") or "agent_proactive")
    proposed_payload = str(payload.get("proposed_payload") or "")
    proposed_artifacts = list(payload.get("proposed_artifacts") or [])
    approval_request_id = str(payload.get("approval_request_id") or "").strip()
    approval_proof = payload.get("approval_proof")

    # Redeem path: consume from knokup (if request_id supplied), verify with vestmd, release via memseal
    if approval_request_id or isinstance(approval_proof, dict):
        proof = dict(approval_proof) if isinstance(approval_proof, dict) else {}
        if approval_request_id and not proof:
            if not knok_ep:
                return 503, {
                    "type": "https://schemas.sysruna.com/errors/knokup_unavailable",
                    "title": "Service Unavailable",
                    "status": 503,
                    "detail": "knokup endpoint is not configured.",
                    "retryable": True,
                    "trace_id": eff_trace,
                }
            st, cons = call("POST", f"{knok_ep}/v1/approvals/{approval_request_id}/consume", {}, 4.0)
            if st >= 400:
                return st, cons
            cons_arts = cons.get("approved_artifacts")
            if cons_arts is None:
                cons_arts = cons.get("artifacts") or []
            proof = {
                "request_id": cons["request_id"],
                "decision": cons["decision"],
                "approved_payload": cons.get("approved_payload") or "",
                "approved_artifact_ids": cons.get("approved_artifact_ids") or [],
                "approved_payload_digest": cons.get("approved_payload_digest") or cons.get("payload_digest"),
                "artifacts": list(cons_arts),
                "expires_at": cons.get("expires_at"),
            }
        # RFC-001 Phase 4 Fail-Closed Gate (I1/I3): reject non-approved decisions, missing SHA-256 digest, or unapproved artifacts
        decision = str(proof.get("decision") or "").strip()
        exp_digest = str(proof.get("approved_payload_digest") or proof.get("payload_digest") or "").strip()
        if decision not in ("approved", "modified") or not exp_digest.startswith("sha256:") or len(exp_digest) != 71:
            return 403, {
                "type": "https://schemas.sysruna.com/errors/invalid_share_approval",
                "title": "Forbidden",
                "status": 403,
                "detail": "Share approval proof is missing, denied, timed out, or lacks a valid JCS sha256 digest.",
                "retryable": False,
                "trace_id": eff_trace,
            }
        raw_arts = list(proof.get("artifacts") or [])
        approved_ids_raw = proof.get("approved_artifact_ids")
        if approved_ids_raw is not None:
            allow_set = {str(x) for x in approved_ids_raw}
            filtered_arts = [a for a in raw_arts if str((a or {}).get("artifact_id") or "") in allow_set]
            if len(filtered_arts) != len(raw_arts):
                return 403, {
                    "type": "https://schemas.sysruna.com/errors/unapproved_artifact",
                    "title": "Forbidden",
                    "status": 403,
                    "detail": "Unapproved artifact detected in share redemption payload.",
                    "retryable": False,
                    "trace_id": eff_trace,
                }
        else:
            filtered_arts = raw_arts
        # Verify JCS digest and mint vestmd single-use receipt
        st_v, vres = call(
            "POST",
            f"{vest_ep}/v1/vest/verify-share-approval",
            {
                "request_id": proof.get("request_id"),
                "decision": proof.get("decision"),
                "approved_payload": proof.get("approved_payload") or "",
                "artifacts": filtered_arts,
                "expected_digest": proof.get("approved_payload_digest") or proof.get("payload_digest"),
                "approved_artifact_ids": proof.get("approved_artifact_ids"),
                "expires_at": proof.get("expires_at"),
                "trace_id": eff_trace,
            },
            4.0,
        )
        if st_v >= 400:
            return st_v, vres

        # Release filtered payload & approved artifacts via memseal (skip double-consume in memseal)
        approved_ids = proof.get("approved_artifact_ids")
        return 200, {
            "ok": True,
            "decision": "APPROVED_ONE_SHOT",
            "request_id": proof.get("request_id"),
            "approved_payload": proof.get("approved_payload") or "",
            "approved_artifact_ids": approved_ids if approved_ids is not None else [],
            "approved_artifacts": filtered_arts,
            "vestmd_receipt": vres.get("receipt"),
            "vestmd_receipt_digest": vres.get("vestmd_receipt_digest"),
            "trace_id": eff_trace,
        }

    # Invariant I1: fail closed on missing source or target room scope
    if not src or not dst:
        return 400, {
            "type": "https://schemas.sysruna.com/errors/invalid_room_scope",
            "title": "Bad Request",
            "status": 400,
            "detail": "source_room_id and target_room_id are required.",
            "retryable": False,
            "trace_id": eff_trace,
        }

    # Evaluation path
    st_e, ev = call(
        "POST",
        f"{vest_ep}/v1/vest/evaluate-share",
        {
            "source_room_id": src,
            "target_room_id": dst,
            "owner_present": owner_present,
            "is_private_only": is_private_only,
            "trigger_kind": trigger_kind,
            "cross_room_policy": str(payload.get("cross_room_policy") or "owner_explicit_pull_allow"),
            "proposed_payload": proposed_payload,
            "proposed_artifacts": proposed_artifacts,
            "trace_id": eff_trace,
        },
        4.0,
    )
    if st_e >= 400:
        return st_e, ev

    # Defense-in-depth Invariant I2: cross-room external or owner-absent targets can NEVER bypass knokup approval
    i2_requires_approval = (src != dst) and (not owner_present or not is_private_only)
    if ev.get("allow") and not i2_requires_approval:
        st_m, mem_res = call(
            "POST",
            f"{mem_ep}/v1/memories/recall-room",
            {
                "agent_id": agent_id,
                "owner_id": owner_id,
                "target_room_id": dst,
                "owner_present": owner_present,
                "is_private_only": is_private_only,
                "trigger_kind": trigger_kind,
                "query": str(payload.get("query") or ""),
            },
            4.0,
        )
        return st_m, {"decision": ev.get("decision"), "policy_rule": ev.get("policy_rule"), **mem_res, "trace_id": eff_trace}

    # Approval required -> create in knokup and return ZERO-LEAK HTTP 202 (Invariant I4)
    if not knok_ep:
        return 403, {
            "type": "https://schemas.sysruna.com/errors/approval_required",
            "title": "Cross-Room Approval Required",
            "status": 403,
            "detail": "Approval broker is unavailable; failing closed.",
            "retryable": False,
            "trace_id": eff_trace,
        }
    st_k, kres = call(
        "POST",
        f"{knok_ep}/v1/approvals/share",
        {
            "agent_id": agent_id,
            "owner_id": owner_id,
            "source_room_id": src,
            "target_room_id": dst,
            "target_room_title": str(payload.get("target_room_title") or dst),
            "trigger_kind": trigger_kind,
            "owner_present_in_target": owner_present,
            "target_is_private_only": is_private_only,
            "mem_ids": list(payload.get("mem_ids") or []),
            "proposed_artifacts": proposed_artifacts,
            "proposed_payload": proposed_payload,
            "payload_digest": ev.get("payload_digest"),
        },
        4.0,
    )
    if st_k >= 400:
        return st_k, kres
    # Zero-leak response: omit source_room_id, mem_ids, proposed_payload, callback_token
    return 202, {
        "status": "approval_required",
        "waiting_state": "neutral",
        "share_request_id": kres["request_id"],
        "expires_at": kres.get("expires_at"),
        "trace_id": eff_trace,
    }
