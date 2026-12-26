# SPDX-License-Identifier: Apache-2.0
"""File-backed/in-memory task state primitives: plan.json, steering_ledger, 8-state Worker FSM, handoff notes."""
from __future__ import annotations

import datetime
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")

ALLOWED_FSM_TRANSITIONS: Dict[str, tuple[str, ...]] = {
    "QUEUED": ("ONBOARDING", "CANCELLED", "FAILED"),
    "ONBOARDING": ("EXECUTING", "VERIFYING", "WAITING_HITL", "CANCELLED", "FAILED"),
    "EXECUTING": ("PROGRESS_SYNC", "STEERING_MERGE", "WAITING_HITL", "VERIFYING", "HANDOFF", "CANCELLED", "FAILED"),
    "PROGRESS_SYNC": ("EXECUTING", "STEERING_MERGE", "VERIFYING", "CANCELLED", "FAILED"),
    "STEERING_MERGE": ("EXECUTING", "WAITING_HITL", "VERIFYING", "CANCELLED", "FAILED"),
    "WAITING_HITL": ("EXECUTING", "STEERING_MERGE", "CANCELLED", "FAILED"),
    "VERIFYING": ("EXECUTING", "HANDOFF", "COMPLETED", "FAILED", "CANCELLED"),
    "HANDOFF": ("COMPLETED", "FAILED", "CANCELLED"),
    "COMPLETED": (),
    "CANCELLED": (),
    "FAILED": (),
}


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_id(raw: str, fallback: str = "task") -> str:
    clean = re.sub(r"[^a-zA-Z0-9_.-]+", "-", str(raw or "").strip()).strip("-")[:64]
    return clean if clean and _SAFE_ID_RE.match(clean) else fallback


def atomic_write_text(file_path: Path, content: str, mode: int = 0o600) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = file_path.parent / f".{file_path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(file_path))
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


class WorkerFsm:
    def __init__(self, initial: str = "QUEUED") -> None:
        self.state = initial if initial in ALLOWED_FSM_TRANSITIONS else "QUEUED"
        self.history: List[Dict[str, str]] = []

    def can_transition(self, target: str) -> bool:
        return target in ALLOWED_FSM_TRANSITIONS.get(self.state, ())

    def transition(self, target: str, reason: str = "") -> str:
        if target == self.state:
            return self.state
        if not self.can_transition(target):
            raise ValueError(f"Illegal FSM transition: {self.state} -> {target}")
        self.history.append({"from": self.state, "to": target, "ts": _now_iso(), "reason": reason})
        self.state = target
        return self.state


class TaskStateStore:
    """In-memory (plus optional atomic file persistence) plan, steering ledger, FSM, and handoff notes."""

    def __init__(self, persist_dir: Optional[str | Path] = None) -> None:
        self._lock = threading.Lock()
        self._persist_dir = Path(persist_dir) if persist_dir else None
        self._plans: Dict[str, Dict[str, Any]] = {}
        self._steerings: Dict[str, List[Dict[str, Any]]] = {}
        self._fsms: Dict[str, WorkerFsm] = {}
        self._handoffs: Dict[str, str] = {}

    def init_plan(self, task_id: str, goal: str, steps: List[Dict[str, Any]]) -> Dict[str, Any]:
        tid = _safe_id(task_id)
        now = _now_iso()
        plan: Dict[str, Any] = {
            "task_id": tid,
            "goal": str(goal or "")[:500],
            "created_at": now,
            "updated_at": now,
            "steps": [
                {
                    "id": _safe_id(str(s.get("id") or f"s{i+1}"), f"s{i+1}"),
                    "description": str(s.get("description") or "")[:300],
                    "verify_check": str(s.get("verify_check") or "")[:300],
                    "passes": False,
                    "attempts": 0,
                    "max_attempts": max(1, min(10, int(s.get("max_attempts") or 3))),
                }
                for i, s in enumerate(steps)
            ],
        }
        with self._lock:
            self._plans[tid] = plan
            self._fsms.setdefault(tid, WorkerFsm())
            if self._persist_dir:
                import json
                atomic_write_text(self._persist_dir / "tasks" / tid / "plan.json", json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
        return plan

    def verify_plan_step(self, task_id: str, step_id: str, evidence: str, caller: str = "worker") -> Dict[str, Any]:
        """Verifier-only invariant: only caller == 'verifier' with evidence can flip passes=True."""
        if caller != "verifier":
            raise PermissionError("plan.json passes=true requires caller='verifier'")
        ev = str(evidence or "").strip()
        if not ev:
            raise ValueError("Non-empty verification evidence is required")
        tid = _safe_id(task_id)
        with self._lock:
            plan = self._plans.get(tid)
            if not plan:
                raise KeyError(f"Unknown task_id '{tid}'")
            for st in plan["steps"]:
                if st["id"] == step_id:
                    st["passes"] = True
                    st["evidence"] = ev[:500]
                    st["updated_at"] = _now_iso()
                    plan["updated_at"] = st["updated_at"]
                    if self._persist_dir:
                        import json
                        atomic_write_text(self._persist_dir / "tasks" / tid / "plan.json", json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
                    return plan
            raise KeyError(f"Unknown step_id '{step_id}'")

    def append_steering(self, task_id: str, *, mode: str, instruction: str, guardrails: Optional[List[str]] = None, steer_id: Optional[str] = None) -> Dict[str, Any]:
        tid = _safe_id(task_id)
        eff_mode = mode if mode in ("interrupt", "redirect", "constrain", "queue") else "constrain"
        now = _now_iso()
        entry: Dict[str, Any] = {
            "steer_id": _safe_id(steer_id or f"steer-{uuid.uuid4().hex[:8]}"),
            "received_at": now,
            "mode": eff_mode,
            "instruction": str(instruction or "")[:1000],
            "guardrails": [str(g)[:200] for g in (guardrails or [])],
            "status": "pending",
            "updated_at": now,
        }
        with self._lock:
            bucket = self._steerings.setdefault(tid, [])
            bucket.append(entry)
            if self._persist_dir:
                import json
                atomic_write_text(self._persist_dir / "tasks" / tid / "steering_ledger.json", json.dumps(bucket, ensure_ascii=False, indent=2) + "\n")
        return entry

    def resolve_steering(self, task_id: str, steer_id: str, status: str, evidence: str = "") -> Dict[str, Any]:
        if status not in ("completed", "aborted"):
            raise ValueError("status must be 'completed' or 'aborted'")
        tid = _safe_id(task_id)
        with self._lock:
            bucket = self._steerings.get(tid) or []
            for e in bucket:
                if e["steer_id"] == steer_id:
                    e["status"] = status
                    e["completion_evidence"] = str(evidence or "")[:500]
                    e["updated_at"] = _now_iso()
                    if self._persist_dir:
                        import json
                        atomic_write_text(self._persist_dir / "tasks" / tid / "steering_ledger.json", json.dumps(bucket, ensure_ascii=False, indent=2) + "\n")
                    return e
            raise KeyError(f"Unknown steer_id '{steer_id}'")

    def active_steering(self, task_id: str) -> List[Dict[str, Any]]:
        """Anti-resurrection invariant: completed/aborted entries never re-enter active context."""
        tid = _safe_id(task_id)
        with self._lock:
            return [dict(e) for e in self._steerings.get(tid, []) if e["status"] in ("pending", "active")]

    def transition_fsm(self, task_id: str, target_state: str, reason: str = "") -> Dict[str, Any]:
        tid = _safe_id(task_id)
        with self._lock:
            fsm = self._fsms.setdefault(tid, WorkerFsm())
            state = fsm.transition(target_state, reason)
            return {"task_id": tid, "state": state, "history": list(fsm.history)}

    def write_handoff(self, domain: str, *, mode: str = "patch", conclusions: Optional[List[str]] = None, sha: str = "", open_issues: Optional[List[str]] = None, evidence_paths: Optional[List[str]] = None) -> Dict[str, Any]:
        dom = _safe_id(domain, "general")
        lines = [f"# Handoff — {dom}", f"- **updated_at**: {_now_iso()}"]
        if sha:
            lines.append(f"- **sha**: `{sha}`")
        lines += ["", "## Conclusions"]
        lines += [f"- {c}" for c in (conclusions or [])] or ["- (none)"]
        if open_issues:
            lines += ["", "## Open Issues", *[f"- {i}" for i in open_issues]]
        if evidence_paths:
            lines += ["", "## Evidence", *[f"- `{p}`" for p in evidence_paths]]
        block = "\n".join(lines) + "\n"
        with self._lock:
            prev = self._handoffs.get(dom, "")
            content = f"{block}\n---\n## Previous Checkpoint\n\n{prev[-4000:]}\n" if mode == "patch" and prev else block
            self._handoffs[dom] = content
            path_str = f"handoffs/{dom}/notes.md"
            if self._persist_dir:
                atomic_write_text(self._persist_dir / "handoffs" / dom / "notes.md", content)
        return {"domain": dom, "path": path_str, "bytes": len(content.encode("utf-8")), "notes": content}

    def snapshot(self, task_id: str) -> Dict[str, Any]:
        tid = _safe_id(task_id)
        with self._lock:
            fsm = self._fsms.get(tid)
            return {
                "task_id": tid,
                "plan": self._plans.get(tid),
                "active_steering": [dict(e) for e in self._steerings.get(tid, []) if e["status"] in ("pending", "active")],
                "fsm_state": fsm.state if fsm else "QUEUED",
                "fsm_history": list(fsm.history) if fsm else [],
            }
