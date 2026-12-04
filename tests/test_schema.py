"""R-14 structured data (P-11)."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from tests._support import build_live_site

LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
BANNED = re.compile(r"pseo|autopilot|microsaas|devtool", re.I)


class TestSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.cfg = build_live_site(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _objs(self, rel: str) -> list[dict]:
        text = (self.cfg.dist_dir / rel).read_text(encoding="utf-8")
        return [json.loads(x) for x in LD_RE.findall(text)]

    def test_no_faq_page_anywhere(self) -> None:
        for path in self.cfg.dist_dir.rglob("*.html"):
            for raw in LD_RE.findall(path.read_text(encoding="utf-8")):
                self.assertNotEqual(json.loads(raw).get("@type"), "FAQPage", path)

    def test_web_application_fields(self) -> None:
        objs = self._objs("deposit/deposit-5000man-12m.html")
        app = next(o for o in objs if o["@type"] == "WebApplication")
        for key in ("name", "applicationCategory", "operatingSystem", "offers", "publisher", "dateModified"):
            self.assertIn(key, app)
        self.assertEqual(app["offers"]["price"], "0")
        self.assertEqual(app["publisher"]["@id"], "https://dream8837z.github.io/#org")
        self.assertRegex(app["dateModified"], r"^\d{4}-\d{2}-\d{2}$")

    def test_breadcrumb_starts_at_hub_root(self) -> None:
        objs = self._objs("loan/mortgage-3eok-30y.html")
        crumb = next(o for o in objs if o["@type"] == "BreadcrumbList")
        first = crumb["itemListElement"][0]
        self.assertEqual(first["item"], "https://dream8837z.github.io/")
        self.assertEqual(first["name"], "핀툴랩")
        for item in crumb["itemListElement"]:
            self.assertIsNone(BANNED.search(item["name"]))

    def test_og_site_name_and_title_clean(self) -> None:
        for path in list(self.cfg.dist_dir.rglob("*.html"))[:80]:
            text = path.read_text(encoding="utf-8")
            for prop in ("og:site_name", "og:title"):
                m = re.search(rf'property="{prop}" content="([^"]*)"', text)
                if m:
                    self.assertIsNone(BANNED.search(m.group(1)), (path, prop))


if __name__ == "__main__":
    unittest.main()
