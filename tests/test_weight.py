"""Stage 3 weight rules (plan 2.3, L-15): file caps, per-page breakdown, widget bundles, fonts, render-blocking."""

from __future__ import annotations

import gzip
import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

from tests._support import build_live_site

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_weight", ROOT / "scripts" / "check_weight.py")
check_weight = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_weight)

WIDGET = re.compile(r'data-widget="([^"]+)"')
BUNDLE = re.compile(r'assets/(w-[a-z]+\.js)\?v=[0-9a-f]{10}"')


def gz(path: Path) -> int:
    return len(gzip.compress(path.read_bytes(), 6, mtime=0))


class TestWeight(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.cfg = build_live_site(Path(cls._tmp.name))
        cls.dist = cls.cfg.dist_dir

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_check_weight_passes(self) -> None:
        res = check_weight.check(self.dist, "pseo")
        self.assertEqual(res["file_errors"], [])
        self.assertEqual(res["page_errors"], [])
        self.assertTrue(res["pages"])
        self.assertTrue(all(not row["missing"] for row in res["pages"]), [r for r in res["pages"] if r["missing"]][:3])

    def test_app_js_budget(self) -> None:
        # pseo app.js <= 18 KB gzip (2.3); after the split the core stays well under half of that
        self.assertLessEqual(gz(self.dist / "assets" / "app.js"), 9 * 1024)

    def test_every_widget_has_its_bundle(self) -> None:
        assets = self.dist / "assets"
        core = set(WIDGET.findall((assets / "app.js").read_text(encoding="utf-8")))
        bundles = {p.name: set(WIDGET.findall(p.read_text(encoding="utf-8"))) for p in assets.glob("w-*.js")}
        self.assertEqual(len(bundles), 5)
        known = core.union(*bundles.values())
        for page in self.dist.rglob("*.html"):
            html = page.read_text(encoding="utf-8")
            present = set(WIDGET.findall(html.split("</main>")[0])) & known
            loaded = set(BUNDLE.findall(html))
            handled = core.union(*(bundles[b] for b in loaded))
            self.assertFalse(present - handled, f"{page}: no script for {present - handled}")
            # no bundle without a widget it serves
            for b in loaded:
                self.assertTrue(bundles[b] & present, f"{page}: {b} loaded for nothing")
            if loaded:
                self.assertLess(html.index("assets/app.js"), min(html.index(f"assets/{b}") for b in loaded))

    def test_home_and_hubs_ship_core_only(self) -> None:
        for rel in ("index.html", "category/savings/index.html", "category/convert-tools/index.html"):
            self.assertEqual(BUNDLE.findall((self.dist / rel).read_text(encoding="utf-8")), [], rel)

    def test_no_webfonts_and_one_blocking_resource(self) -> None:
        css = (self.dist / "assets" / "style.css").read_text(encoding="utf-8")
        self.assertNotIn("@font-face", css)
        self.assertFalse(list(self.dist.rglob("*.woff*")) + list(self.dist.rglob("*.ttf")) + list(self.dist.rglob("*.otf")))
        blocking = re.compile(r'<link[^>]+rel="stylesheet"(?![^>]*media="print")[^>]*>|<script\b(?![^>]*\b(?:async|defer)\b)(?![^>]*type="(?:module|application/ld\+json)")[^>]*\bsrc=[^>]*>')
        for page in self.dist.rglob("*.html"):
            html = page.read_text(encoding="utf-8")
            if "<head>" not in html:
                continue
            head = html.split("</head>")[0]
            self.assertNotIn("fonts.googleapis", head, page)
            self.assertLessEqual(len(blocking.findall(head)), 1, page)


if __name__ == "__main__":
    unittest.main()
