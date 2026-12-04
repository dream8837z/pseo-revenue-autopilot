"""R-16 / P-14: lastmod = content-hash change date; cache miss -> live lastmod and IndexNow 0."""

from __future__ import annotations

import dataclasses
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from pseo_engine.fetchers import fetch_financial_products, fetch_subsidy_programs
from pseo_engine.generator import generate_site
from pseo_engine.index_policy import HashRun, parse_sitemap_lastmods
from pseo_engine.indexer import ENDPOINTS, submit_indexnow
from tests._support import make_cfg

LIVE_DAY = "2026-10-01"


def _build(cfg, run: HashRun) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AFF_", "GITHUB_STEP_SUMMARY"))}
    with mock.patch.dict(os.environ, env, clear=True):
        products, _ = fetch_financial_products(cfg)
        subsidies, _ = fetch_subsidy_programs(cfg)
        generate_site(cfg, products, subsidies, is_sample_data=False, hash_run=run)
    return (cfg.dist_dir / "sitemap.xml").read_text(encoding="utf-8")


class TestLastmodStable(unittest.TestCase):
    def test_two_builds_same_lastmod_and_cache_miss_sends_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_cfg(Path(tmp))
            base = cfg.site_url.rstrip("/")
            calls: list[str] = []

            def live(site_url: str) -> dict[str, str]:
                calls.append(site_url)
                return {f"{base}/index.html": LIVE_DAY}

            # build 1: no data/page_hashes.json -> cache miss
            run1 = HashRun.begin(cfg.data_dir, cfg.site_url, today=date(2026, 12, 3), fetcher=live)
            self.assertFalse(run1.cache_hit)
            xml1 = _build(cfg, run1)
            self.assertEqual(calls, [cfg.site_url])
            lm1 = parse_sitemap_lastmods(xml1)
            self.assertTrue(lm1)
            self.assertEqual(lm1[f"{base}/index.html"], LIVE_DAY)  # live sitemap lastmod reused
            self.assertEqual(run1.indexnow_urls(), [])  # cache miss -> IndexNow 0

            posted: list[str] = []
            live_cfg = dataclasses.replace(cfg, enable_indexnow=True, dry_run=False)
            res = submit_indexnow(live_cfg, run1.indexnow_urls(), poster=lambda e, p: posted.append(e) or 200)
            self.assertEqual(posted, [])
            self.assertEqual(res["count"], 0)

            # build 2 on a later day with the same content: cache hit, lastmod unchanged
            run2 = HashRun.begin(cfg.data_dir, cfg.site_url, today=date(2026, 12, 9), fetcher=live)
            self.assertTrue(run2.cache_hit)
            xml2 = _build(cfg, run2)
            self.assertEqual(len(calls), 1)  # no live fetch on a cache hit
            self.assertEqual(parse_sitemap_lastmods(xml2), lm1)
            self.assertEqual(run2.indexnow_urls(), [])

    def test_changed_page_only_and_naver_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            pages = {"a/x.html": "<main>one two</main>", "a/y.html": "<main>three four</main>"}
            run1 = HashRun.begin(data, "https://s.example.org/site", today=date(2026, 12, 1))
            run1.dates(pages)
            run2 = HashRun.begin(data, "https://s.example.org/site", today=date(2026, 12, 5))
            dates = run2.dates({**pages, "a/y.html": "<main>three five</main>"})
            run2.indexable = {"a/x.html", "a/y.html"}
            self.assertEqual(dates["a/x.html"], "2026-12-01")
            self.assertEqual(dates["a/y.html"], "2026-12-05")
            self.assertEqual(run2.indexnow_urls(), ["https://s.example.org/site/a/y.html"])

            cfg = make_cfg(data)
            posted: list[str] = []
            poster = lambda e, p: posted.append(e) or 200  # noqa: E731
            off = submit_indexnow(cfg, run2.indexnow_urls(), poster=poster)  # ENABLE_INDEXNOW false
            self.assertEqual((off["mode"], posted), ("disabled", []))
            dry = submit_indexnow(dataclasses.replace(cfg, enable_indexnow=True), run2.indexnow_urls(), poster=poster)
            self.assertEqual((dry["mode"], posted), ("dry_run", []))
            live = submit_indexnow(
                dataclasses.replace(cfg, enable_indexnow=True, dry_run=False), run2.indexnow_urls(), poster=poster
            )
            self.assertTrue(live["submitted"])
            self.assertEqual(posted, list(ENDPOINTS.values()))
            self.assertIn("https://searchadvisor.naver.com/indexnow", posted)


if __name__ == "__main__":
    unittest.main()
