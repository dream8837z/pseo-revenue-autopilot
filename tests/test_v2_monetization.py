"""V2 AdSense remediation & high-CPC monetization verification tests."""

from __future__ import annotations

import dataclasses
import html as html_lib
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pseo_engine import guides
from pseo_engine.fetchers import fetch_financial_products, fetch_subsidy_programs
from pseo_engine.generator import generate_site
from pseo_engine.rep_blocks import REPRESENTATIVE_TOOLS

from tests._support import build_live_site, make_cfg

LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
STYLE_NON_INS_RE = re.compile(r"<(?!ins\b)[a-zA-Z0-9:-]+\b[^>]*\sstyle=", re.I)


def _article_text(doc: str) -> str:
    m = re.search(r'<article class="guide-article">(.*?)</article>', doc, re.S)
    chunk = m.group(1) if m else doc
    chunk = re.sub(r"<svg\b.*?</svg>", " ", chunk, flags=re.S)
    chunk = re.sub(r"<script\b.*?</script>", " ", chunk, flags=re.S)
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", chunk))).strip()


class TestV2Monetization(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.cfg = build_live_site(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_12_deep_guides_and_index(self) -> None:
        self.assertEqual(len(guides.GUIDES), 12)
        idx_html = (self.cfg.dist_dir / "guides" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="index, follow">', idx_html)
        self.assertEqual(idx_html.count('class="card card--guide"'), 12)

        for spec in guides.GUIDES:
            doc = (self.cfg.dist_dir / spec.rel).read_text(encoding="utf-8")
            self.assertIn('<meta name="robots" content="index, follow">', doc, spec.rel)
            self.assertIn(f'<link rel="canonical" href="{self.cfg.site_url}/{spec.rel}">', doc, spec.rel)
            txt = _article_text(doc)
            self.assertGreaterEqual(len(txt), 2000, (spec.rel, len(txt)))
            for marker in ("<svg ", "<table>", 'class="guide-checklist"', 'class="guide-faq"', 'id="sec-sources"', 'data-share-bar'):
                self.assertIn(marker, doc, (spec.rel, marker))
            lds = [json.loads(x) for x in LD_RE.findall(doc)]
            types = {o.get("@type") for o in lds}
            self.assertIn("Article", types, spec.rel)
            self.assertIn("BreadcrumbList", types, spec.rel)
            self.assertNotIn("FAQPage", types, spec.rel)

    def test_representatives_no_static_dash_and_share_bar(self) -> None:
        out_re = re.compile(r'<[^>]*(?:data-out|class="[^"]*result__value[^"]*")[^>]*>(.*?)</[^>]+>', re.S)
        for rel in REPRESENTATIVE_TOOLS:
            doc = (self.cfg.dist_dir / rel).read_text(encoding="utf-8")
            self.assertIn('data-share-bar', doc, rel)
            if rel != "apt/gangnam.html":
                self.assertIn('<meta name="robots" content="index, follow">', doc, rel)
            for raw_val in out_re.findall(doc):
                val = re.sub(r"<[^>]+>", "", raw_val).strip()
                self.assertNotEqual(val, "-", (rel, raw_val))
                self.assertNotIn("계산 중", val, (rel, raw_val))
            self.assertNotIn(">계산 중...<", doc, rel)

    def test_ymyl_sources_corrected(self) -> None:
        checks = {
            "auto/auto-3000man-36m.html": ("행정안전부", "여신금융협회"),
            "medical/all.html": ("건강보험심사평가원",),
            "life/customs-150-200usd.html": ("관세청",),
            "life/jw-10000man-45.html": ("한국은행", "법무부"),
            "life/pension-350man-20y.html": ("국민연금공단",),
        }
        for rel, needles in checks.items():
            doc = (self.cfg.dist_dir / rel).read_text(encoding="utf-8")
            for n in needles:
                self.assertIn(n, doc, (rel, n))

    def test_non_rep_and_en_have_noindex_no_ads_and_variant_banner(self) -> None:
        checked = 0
        for path in self.cfg.dist_dir.rglob("*.html"):
            rel = path.relative_to(self.cfg.dist_dir).as_posix()
            if rel in ("index.html", "privacy.html", "disclaimer.html", "guides/index.html") or rel.startswith(("category/", "guides/")):
                continue
            if rel in REPRESENTATIVE_TOOLS and rel != "apt/gangnam.html":
                continue
            doc = path.read_text(encoding="utf-8")
            self.assertIn('<meta name="robots" content="noindex, follow">', doc, rel)
            self.assertIn(f'<link rel="canonical" href="{self.cfg.site_url}/{rel}">', doc, rel)
            self.assertIn('class="variant-banner"', doc, rel)
            self.assertNotIn("googlesyndication", doc, rel)
            self.assertNotIn("adsbygoogle", doc, rel)
            self.assertNotIn("google-adsense-account", doc, rel)
            self.assertNotIn('class="ad-slot', doc, rel)
            checked += 1
        self.assertGreater(checked, 400)

    def test_zero_non_ins_inline_styles_and_adsense_review_mode(self) -> None:
        for path in self.cfg.dist_dir.rglob("*.html"):
            rel = path.relative_to(self.cfg.dist_dir).as_posix()
            doc = path.read_text(encoding="utf-8")
            self.assertEqual(STYLE_NON_INS_RE.findall(doc), [], rel)
            self.assertNotIn('class="aff-box"', doc, rel)
            self.assertNotIn("coupang.com", doc, rel)
            self.assertNotIn("ad-slot--guide", doc, rel)

    def test_monetize_mode_enables_guide_mid_ad_and_aff_boxes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = make_cfg(Path(tmp), dry_run=True)
            cfg = dataclasses.replace(
                base,
                adsense_client_id="ca-pub-9014872001634608",
                monetization_mode="monetize",
                adsense_slot_guide_mid="1234567890",
            )
            env = {
                "MONETIZATION_MODE": "monetize",
                "ADSENSE_CLIENT_ID": "ca-pub-9014872001634608",
                "ADSENSE_SLOT_GUIDE_MID": "1234567890",
            }
            with mock.patch.dict(os.environ, env, clear=True):
                products, _ = fetch_financial_products(cfg)
                subsidies, _ = fetch_subsidy_programs(cfg)
                generate_site(cfg, products, subsidies, is_sample_data=False)
            guide = (cfg.dist_dir / "guides" / "deposit-vs-saving-guide.html").read_text(encoding="utf-8")
            self.assertIn("ad-slot--guide", guide)
            self.assertIn('data-ad-slot="1234567890"', guide)
            self.assertIn('class="aff-box"', guide)
            self.assertIn("coupang.com", guide)


if __name__ == "__main__":
    unittest.main()
