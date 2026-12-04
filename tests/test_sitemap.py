"""R-05: sitemap.xml holds index pages only; noindex variants go to sitemap-deprecated.xml (P-11)."""

from __future__ import annotations

import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from tests._support import build_live_site

NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


class TestSitemap(unittest.TestCase):
    def test_sitemaps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = build_live_site(Path(tmp))
            main = {e.text for e in ET.parse(cfg.dist_dir / "sitemap.xml").iter(f"{NS}loc")}
            dep = {e.text for e in ET.parse(cfg.dist_dir / "sitemap-deprecated.xml").iter(f"{NS}loc")}
            self.assertTrue(main)
            self.assertFalse(main & dep)
            base = cfg.site_url.rstrip("/") + "/"
            for loc in main | dep:
                text = (cfg.dist_dir / loc[len(base):]).read_text(encoding="utf-8")
                robots = re.search(r'name="robots" content="([^"]+)"', text).group(1)
                canon = re.search(r'rel="canonical" href="([^"]+)"', text).group(1)
                self.assertEqual(canon, loc)  # canonical variants are in neither file
                self.assertEqual("noindex" in robots, loc in dep)


if __name__ == "__main__":
    unittest.main()
