"""R-07: noindex / foreign-canonical pages carry no ad script or ad slot (P-11)."""

from __future__ import annotations

import dataclasses
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pseo_engine.fetchers import fetch_financial_products, fetch_subsidy_programs
from pseo_engine.generator import generate_site

from tests._support import make_cfg


class TestNoAdsOnNoindex(unittest.TestCase):
    def test_ads_only_on_index_pages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dataclasses.replace(make_cfg(Path(tmp)), adsense_client_id="ca-pub-1234567890123456")
            env = {k: v for k, v in os.environ.items() if not k.startswith(("AFF_", "GITHUB_STEP_SUMMARY"))}
            with mock.patch.dict(os.environ, env, clear=True):
                products, _ = fetch_financial_products(cfg)
                subsidies, _ = fetch_subsidy_programs(cfg)
                generate_site(cfg, products, subsidies, is_sample_data=False)
            with_ads = 0
            for path in cfg.dist_dir.rglob("*.html"):
                rel = str(path.relative_to(cfg.dist_dir))
                text = path.read_text(encoding="utf-8")
                robots = re.search(r'name="robots" content="([^"]+)"', text).group(1)
                canon = re.search(r'rel="canonical" href="([^"]+)"', text).group(1)
                has_ads = "googlesyndication" in text or 'class="ad-slot' in text
                if "noindex" in robots or not canon.endswith("/" + rel):
                    self.assertFalse(has_ads, rel)
                elif has_ads:
                    with_ads += 1
            self.assertGreaterEqual(with_ads, 45)


if __name__ == "__main__":
    unittest.main()
