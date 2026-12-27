# SPDX-License-Identifier: Apache-2.0
import unittest
from pathlib import Path


class TestDesignMd(unittest.TestCase):
    def test_design_md_covers_presets_and_tokens(self):
        p = Path(__file__).resolve().parents[1] / "DESIGN.md"
        self.assertTrue(p.is_file(), "DESIGN.md missing")
        txt = p.read_text(encoding="utf-8")
        for token in (
            "single_timeline",
            "split_messenger",
            "classic_buddy_popup",
            "--bg-canvas",
            "--bg-window",
            "--bubble-self-bg",
            "--font-ui",
            "minimal-assistant",
            "theme-manifest.schema.json",
        ):
            self.assertIn(token, txt, f"DESIGN.md missing {token}")


if __name__ == "__main__":
    unittest.main()
