"""R-01 / R-05 / R-07 index rules (P-11)."""

from __future__ import annotations

import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from pseo_engine.index_policy import apply_index_policy, decide

from tests._support import build_live_site, synthetic_page, variant

BASE = [f"w{i}" for i in range(200)]
SITE = "https://s.example.org/site"


def _pages(fractions: dict[str, float]) -> dict[str, str]:
    pages = {"tax/a-rep.html": synthetic_page(BASE, rel="tax/a-rep.html")}
    for name, frac in fractions.items():
        rel = f"tax/{name}.html"
        pages[rel] = synthetic_page(variant(BASE, frac, name), rel=rel)
    return pages


class TestDecide(unittest.TestCase):
    def test_bands_with_gsc(self) -> None:
        pages = _pages({"b-high": 0.95, "c-mid": 0.85, "d-low": 0.5})
        s = decide(pages, gsc={"tax/a-rep.html": (50, 900)})
        self.assertEqual(s.decisions["tax/b-high.html"].status, "canonical")
        self.assertEqual(s.decisions["tax/b-high.html"].canonical_to, "tax/a-rep.html")
        self.assertEqual(s.decisions["tax/c-mid.html"].status, "noindex")
        self.assertEqual(s.decisions["tax/c-mid.html"].canonical_to, "")
        self.assertEqual(s.decisions["tax/d-low.html"].status, "index")

    def test_without_gsc_only_canonical(self) -> None:
        pages = _pages({"b-high": 0.95, "c-mid": 0.85, "d-low": 0.5})
        s = decide(pages, gsc=None)
        self.assertEqual(s.decisions["tax/b-high.html"].status, "canonical")
        self.assertEqual(s.decisions["tax/c-mid.html"].status, "index")
        self.assertEqual(s.counts()["noindex"], 0)


class TestApplied(unittest.TestCase):
    def test_rewrite_no_conflict_no_ads_and_sitemaps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dist, data = root / "dist", root / "data"
            pages = _pages({"b-high": 0.95, "c-mid": 0.85, "d-low": 0.5})
            for rel, h in pages.items():
                (dist / rel).parent.mkdir(parents=True, exist_ok=True)
                (dist / rel).write_text(h, encoding="utf-8")
            data.mkdir()
            (data / "gsc_pages_pseo.csv").write_text(
                "page,clicks,impressions\n" f"{SITE}/tax/a-rep.html,50,900\n", encoding="utf-8"
            )
            apply_index_policy(dist, SITE, data, today=date(2026, 12, 3))
            for rel in pages:
                text = (dist / rel).read_text(encoding="utf-8")
                robots = re.search(r'name="robots" content="([^"]+)"', text).group(1)
                canon = re.search(r'rel="canonical" href="([^"]+)"', text).group(1)
                if "noindex" in robots:
                    self.assertEqual(canon, f"{SITE}/{rel}")  # never noindex + foreign canonical
                if "noindex" in robots or not canon.endswith(rel):
                    self.assertNotIn("googlesyndication", text, rel)  # R-07
                    self.assertNotIn("ad-slot", text, rel)
            index_xml = (dist / "sitemap.xml").read_text(encoding="utf-8")
            dep_xml = (dist / "sitemap-deprecated.xml").read_text(encoding="utf-8")
            self.assertIn("tax/a-rep.html", index_xml)
            self.assertIn("tax/d-low.html", index_xml)
            self.assertNotIn("tax/b-high.html", index_xml + dep_xml)  # canonical -> neither
            self.assertIn("tax/c-mid.html", dep_xml)
            self.assertNotIn("tax/c-mid.html", index_xml)
            # after 4 weeks the deprecated entry expires
            apply_index_policy(dist, SITE, data, today=date(2027, 1, 1))
            self.assertNotIn("tax/c-mid.html", (dist / "sitemap-deprecated.xml").read_text(encoding="utf-8"))


class TestBuiltSite(unittest.TestCase):
    def test_site_has_no_conflicts_and_sitemap_is_index_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = build_live_site(Path(tmp))
            sitemap = (cfg.dist_dir / "sitemap.xml").read_text(encoding="utf-8")
            for path in cfg.dist_dir.rglob("*.html"):
                rel = str(path.relative_to(cfg.dist_dir))
                text = path.read_text(encoding="utf-8")
                robots = re.search(r'name="robots" content="([^"]+)"', text).group(1)
                canon = re.search(r'rel="canonical" href="([^"]+)"', text).group(1)
                is_self = canon.endswith("/" + rel)
                self.assertFalse("noindex" in robots and not is_self, rel)
                listed = f"/{rel}</loc>" in sitemap
                self.assertEqual(listed, "noindex" not in robots and is_self, rel)


if __name__ == "__main__":
    unittest.main()
