# SPDX-License-Identifier: Apache-2.0
"""RFC-001 (v2) 4-Stage Modular Theme Registry for EreOn."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

REQUIRED_KEYS = (
    "manifest_version",
    "theme_id",
    "display_name",
    "layout_preset",
    "slots",
    "tokens",
)
VALID_PRESETS = {"single_timeline", "split_messenger", "classic_buddy_popup"}
REQUIRED_SLOTS = (
    "message_bubble",
    "read_indicator",
    "buddy_row",
    "approval_card",
    "typing_indicator",
)


def validate_theme_manifest(doc: Dict[str, Any]) -> List[str]:
    errs: List[str] = []
    for k in REQUIRED_KEYS:
        if k not in doc:
            errs.append(f"missing required key '{k}'")
    if errs:
        return errs
    if doc.get("layout_preset") not in VALID_PRESETS:
        errs.append(f"invalid layout_preset: {doc.get('layout_preset')!r}")
    slots = doc.get("slots") or {}
    if not isinstance(slots, dict):
        errs.append("slots must be an object")
    else:
        for sk in REQUIRED_SLOTS:
            if sk not in slots:
                errs.append(f"missing slot '{sk}'")
    tokens = doc.get("tokens") or {}
    if not isinstance(tokens, dict) or not tokens:
        errs.append("tokens must be a non-empty object")
    return errs


class ThemeRegistry:
    def __init__(self, themes_dir: Path) -> None:
        self.themes_dir = themes_dir
        self._themes: Dict[str, Dict[str, Any]] = {}
        self.reload()

    def reload(self) -> None:
        loaded: Dict[str, Dict[str, Any]] = {}
        if self.themes_dir.is_dir():
            for fp in sorted(self.themes_dir.glob("*.json")):
                doc = json.loads(fp.read_text(encoding="utf-8"))
                errs = validate_theme_manifest(doc)
                if not errs:
                    loaded[str(doc["theme_id"])] = doc
        self._themes = loaded

    def list_themes(self) -> List[Dict[str, Any]]:
        order = ("minimal-assistant", "classic-messenger", "retro-buddy")
        items = [self._themes[k] for k in order if k in self._themes]
        for k, v in sorted(self._themes.items()):
            if k not in order:
                items.append(v)
        return items

    def get_theme(self, theme_id: str) -> Optional[Dict[str, Any]]:
        return self._themes.get(str(theme_id or "").strip())
