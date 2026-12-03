"""R-02 GSC traffic exemption (P-11)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pseo_engine.index_policy import GscPrefixError, decide, load_gsc
from pseo_engine.seo_audit import audit_dist

from tests._support import synthetic_page, variant

BASE = [f"w{i}" for i in range(200)]
SITE = "https://s.example.org/site"


class TestGscExempt(unittest.TestCase):
    def _pages(self) -> dict[str, str]:
        return {
            "tax/a.html": synthetic_page(BASE),
            "tax/b.html": synthetic_page(variant(BASE, 0.85, "b")),
            "tax/c.html": synthetic_page(variant(BASE, 0.85, "c")),
        }

    def test_clicks_12_variant_kept(self) -> None:
        gsc = {"tax/a.html": (40, 1000), "tax/b.html": (12, 50), "tax/c.html": (1, 20)}
        s = decide(self._pages(), gsc)
        self.assertEqual(s.decisions["tax/b.html"].status, "index")
        self.assertEqual(s.decisions["tax/b.html"].reason, "gsc_exempt")
        self.assertEqual(s.decisions["tax/c.html"].status, "noindex")

    def test_impressions_300_exempt_and_rep_is_most_clicked(self) -> None:
        gsc = {"tax/a.html": (3, 10), "tax/b.html": (30, 100), "tax/c.html": (0, 300)}
        s = decide(self._pages(), gsc)
        self.assertEqual(s.decisions["tax/b.html"].reason, "representative")
        self.assertEqual(s.decisions["tax/c.html"].status, "index")

    def test_no_csv_means_no_noindex(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(load_gsc(Path(tmp), SITE))
        s = decide(self._pages(), None)
        self.assertEqual(s.counts()["noindex"], 0)

    def test_prefix_mismatch_fails_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            dist = Path(tmp) / "dist"
            data.mkdir()
            dist.mkdir()
            (data / "gsc_pages_pseo.csv").write_text(
                "page,clicks,impressions\nhttps://other.example.org/x.html,5,5\n", encoding="utf-8"
            )
            with self.assertRaises(GscPrefixError):
                load_gsc(data, SITE)
            report = audit_dist(dist, site_url=SITE, data_dir=data)
            self.assertTrue(report.gsc_errors)
            self.assertFalse(report.passed)


if __name__ == "__main__":
    unittest.main()
