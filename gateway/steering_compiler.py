# SPDX-License-Identifier: Apache-2.0
"""Compile mid-run natural-language directives into structured SteeringUpdate payloads."""
from __future__ import annotations
import re
from typing import Any

_READ_ONLY_RE = re.compile(r"\b(read[- ]only|do not (modify|write|delete)|dry[- ]run|inspect only)\b", re.I)
_STOP_RE = re.compile(r"\b(stop|halt|abort|cancel|pause)\b", re.I)

def compile_steering_update(text: str) -> dict[str, Any]:
    raw = str(text or "").strip()
    if not raw:
        raise ValueError("directive_required")
    constraints = ["no_secret_echo"]
    target_stage = "execute"
    action = "steer"
    if _READ_ONLY_RE.search(raw):
        constraints.append("read_only")
    if _STOP_RE.search(raw):
        action = "halt"
        target_stage = "halted"
    return {
        "action": action,
        "directive": raw[:500],
        "constraints": constraints,
        "targetStage": target_stage,
    }
