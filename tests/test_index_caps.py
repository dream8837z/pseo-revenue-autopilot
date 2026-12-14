"""R-03 directory index caps and L-17 summary (P-11)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pseo_engine.index_policy import DIR_CAPS, decide, dir_cap
from pseo_engine.seo_audit import audit_dist

from tests._support import build_live_site, synthetic_page

FIXED = {"deposit": 2, "saving": 1, "severance": 2, "invest": 3, "convert": 5}


class TestCaps(unittest.TestCase):
    def test_cap_values(self) -> None:
        self.assertEqual(DIR_CAPS, FIXED)
        self.assertEqual(dir_cap("apt", 10), 10)
        self.assertEqual(dir_cap("tax", 40), 16)
        self.assertEqual(dir_cap("medical", 6), 3)

    def test_distinct_pages_are_capped(self) -> None:
        pages = {f"invest/p{i:02d}.html": synthetic_page([f"p{i}w{k}" for k in range(80)]) for i in range(10)}
        s = decide(pages, None)
        self.assertEqual(s.by_dir["invest"]["index"], 3)
        self.assertEqual(s.by_dir["invest"]["noindex"], 0)

    def test_built_site_respects_caps_and_reports_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = build_live_site(Path(tmp))
            report = audit_dist(cfg.dist_dir, site_url=cfg.site_url, data_dir=cfg.data_dir)
            self.assertTrue(report.passed, report)
            for d, cap in FIXED.items():
                self.assertLessEqual(report.index_counts[d]["index"], cap, d)
            for d, c in report.index_counts.items():
                if d and d not in FIXED and d not in ("apt", "guides"):
                    total = sum(c.values())
                    self.assertLessEqual(c["index"], max(3, -(-total * 4 // 10)), d)
            total_index = sum(c["index"] for c in report.index_counts.values())
            self.assertGreaterEqual(total_index, 45)
            self.assertLessEqual(total_index, 65)
            self.assertTrue(report.summary_lines()[-1].startswith("TOTAL"))


if __name__ == "__main__":
    unittest.main()
