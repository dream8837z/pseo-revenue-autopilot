"""Tests for Tier-1 AdSense Approval Rejection Prevention Autonomous Guardian."""

from __future__ import annotations

import copy
import dataclasses
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pseo_engine import cli
from pseo_engine.adsense_guardian import (
    DEFAULT_POLICY,
    POLICY_BOUNDS,
    WEIGHT_BOUNDS,
    classify_rejection_reason,
    evolve_policy_from_run,
    learn_from_rejection,
    load_ledger,
    load_policy,
    recommend_monetization_mode,
    rollback_policy,
    run_guardian,
    verify_policy_bounds,
    write_guardian_outputs,
)
from pseo_engine.fetchers import fetch_financial_products, fetch_subsidy_programs
from pseo_engine.generator import generate_site
from pseo_engine.seo_audit import audit_dist

from tests._support import build_live_site, make_cfg


def _build_clean_site(root: Path, *, adsense_id: str = "ca-pub-9014872001634608"):
    cfg = make_cfg(root, dry_run=True)
    cfg = dataclasses.replace(cfg, adsense_client_id=adsense_id)
    with mock.patch.dict(os.environ, {}, clear=True):
        products, _ = fetch_financial_products(cfg)
        subsidies, _ = fetch_subsidy_programs(cfg)
        generate_site(cfg, products, subsidies, is_sample_data=False)
    return cfg


class TestAdSenseGuardian(unittest.TestCase):
    def test_clean_live_build_scores_ready_and_low_jaccard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _build_clean_site(Path(tmp))
            dec = run_guardian(
                cfg.dist_dir,
                site_url=cfg.site_url,
                data_dir=cfg.data_dir,
                monetization_mode="adsense_review",
                adsense_client_id=cfg.adsense_client_id,
                is_sample_data=False,
            )
            self.assertEqual(dec.verdict, "APPROVE_READY", dec.evaluation.findings)
            self.assertGreaterEqual(dec.readiness_score, 95.0)
            self.assertEqual(dec.evaluation.critical_findings, [])
            self.assertLess(dec.evaluation.max_pairwise_jaccard, 0.50)
            self.assertEqual(dec.healed_pages, [])
            self.assertEqual(dec.green_streak, 1)
            self.assertEqual(dec.recommended_monetization_mode, "adsense_review")
            rep_path = write_guardian_outputs(cfg.data_dir, dec)
            self.assertTrue(rep_path.exists())
            self.assertFalse((cfg.dist_dir / "adsense_guardian_report.json").exists())

    def test_auto_quarantines_thin_or_en_indexed_leak_and_passes_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _build_clean_site(Path(tmp))
            # Simulate an accidental index leak on an English variant with an ad slot
            leak_rel = "en/mortgage-300k-30y.html"
            leak_path = cfg.dist_dir / leak_rel
            leak_text = leak_path.read_text(encoding="utf-8")
            leak_text = leak_text.replace(
                '<meta name="robots" content="noindex, follow">',
                '<meta name="robots" content="index, follow">',
                1,
            )
            leak_text = leak_text.replace(
                "</head>",
                '<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-9014872001634608"></script></head>',
                1,
            )
            leak_path.write_text(leak_text, encoding="utf-8")
            sm = cfg.dist_dir / "sitemap.xml"
            sm.write_text(
                sm.read_text(encoding="utf-8").replace(
                    "</urlset>",
                    f"  <url><loc>{cfg.site_url}/{leak_rel}</loc><lastmod>2026-12-06</lastmod></url>\n</urlset>",
                ),
                encoding="utf-8",
            )

            dec = run_guardian(
                cfg.dist_dir,
                site_url=cfg.site_url,
                data_dir=cfg.data_dir,
                monetization_mode="adsense_review",
                adsense_client_id=cfg.adsense_client_id,
                is_sample_data=False,
            )
            self.assertEqual(dec.verdict, "HEALED_AND_DEPLOY", dec.evaluation.findings)
            self.assertIn(leak_rel, dec.healed_pages)
            healed_html = leak_path.read_text(encoding="utf-8")
            self.assertIn('<meta name="robots" content="noindex, follow">', healed_html)
            self.assertIn(f'<link rel="canonical" href="{cfg.site_url}/{leak_rel}">', healed_html)
            self.assertNotIn("googlesyndication", healed_html)
            self.assertNotIn(leak_rel, (cfg.dist_dir / "sitemap.xml").read_text(encoding="utf-8"))
            self.assertIn(leak_rel, (cfg.dist_dir / "sitemap-deprecated.xml").read_text(encoding="utf-8"))
            self.assertTrue(audit_dist(cfg.dist_dir, site_url=cfg.site_url, data_dir=cfg.data_dir).passed)

    def test_blocks_unhealable_policy_violations_and_circuit_breaker(self) -> None:
        # 1) Affiliate box leaked in adsense_review -> BLOCK_DEPLOY
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _build_clean_site(Path(tmp))
            guide = cfg.dist_dir / "guides" / "deposit-vs-saving-guide.html"
            guide.write_text(
                guide.read_text(encoding="utf-8").replace("</main>", '<aside class="aff-box">coupang.com</aside></main>', 1),
                encoding="utf-8",
            )
            dec = run_guardian(
                cfg.dist_dir,
                site_url=cfg.site_url,
                data_dir=cfg.data_dir,
                monetization_mode="adsense_review",
                adsense_client_id=cfg.adsense_client_id,
            )
            self.assertEqual(dec.verdict, "BLOCK_DEPLOY")
            self.assertTrue(any(f.code == "affiliate_or_guide_ad_in_review" for f in dec.evaluation.critical_findings))

        # 2) Inline style & FAQPage on core page -> BLOCK_DEPLOY
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _build_clean_site(Path(tmp))
            idx = cfg.dist_dir / "index.html"
            idx.write_text(
                idx.read_text(encoding="utf-8").replace(
                    "</head>",
                    '<script type="application/ld+json">{"@context":"https://schema.org","@type":"FAQPage"}</script></head>',
                    1,
                ).replace("<main ", '<main style="color:red" ', 1),
                encoding="utf-8",
            )
            dec = run_guardian(
                cfg.dist_dir,
                site_url=cfg.site_url,
                data_dir=cfg.data_dir,
                monetization_mode="adsense_review",
                adsense_client_id=cfg.adsense_client_id,
            )
            self.assertEqual(dec.verdict, "BLOCK_DEPLOY")
            codes = {f.code for f in dec.evaluation.critical_findings}
            self.assertIn("forbidden_faqpage_jsonld", codes)
            self.assertIn("non_ins_inline_style", codes)

        # 3) Mass non-rep leaks exceeding max_auto_quarantine_ratio -> circuit breaker trips
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _build_clean_site(Path(tmp))
            leaked = 0
            for p in sorted((cfg.dist_dir / "en").glob("*.html")):
                txt = p.read_text(encoding="utf-8").replace(
                    '<meta name="robots" content="noindex, follow">',
                    '<meta name="robots" content="index, follow">',
                    1,
                )
                p.write_text(txt, encoding="utf-8")
                leaked += 1
                if leaked >= 12:
                    break
            dec = run_guardian(
                cfg.dist_dir,
                site_url=cfg.site_url,
                data_dir=cfg.data_dir,
                monetization_mode="adsense_review",
                adsense_client_id=cfg.adsense_client_id,
            )
            self.assertEqual(dec.verdict, "BLOCK_DEPLOY")
            self.assertEqual(dec.healed_pages, [])
            self.assertTrue(any(f.code == "quarantine_circuit_breaker" for f in dec.evaluation.critical_findings))

    def test_green_streak_evolution_monetization_advisor_and_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _build_clean_site(Path(tmp))
            for i in range(1, 4):
                dec = run_guardian(
                    cfg.dist_dir,
                    site_url=cfg.site_url,
                    data_dir=cfg.data_dir,
                    monetization_mode="adsense_review",
                    adsense_client_id=cfg.adsense_client_id,
                )
                self.assertEqual(dec.verdict, "APPROVE_READY")
                self.assertEqual(dec.green_streak, i)
            self.assertTrue(dec.submission_ready)
            # Without adsense_approved_confirmed, stays adsense_review
            self.assertEqual(dec.recommended_monetization_mode, "adsense_review")

            pol = load_policy(cfg.data_dir)
            pol["adsense_approved_confirmed"] = True
            mode, ready, _ = recommend_monetization_mode(dec.evaluation, pol, current_mode="adsense_review")
            self.assertEqual(mode, "monetize")
            self.assertTrue(ready)

    def test_rejection_learning_bounds_and_rollback(self) -> None:
        self.assertEqual(classify_rejection_reason("가치가 별로 없는 콘텐츠"), "low_value_content")
        self.assertEqual(classify_rejection_reason("Site navigation & menu issue"), "navigation_issue")
        self.assertEqual(classify_rejection_reason("Scaled content abuse"), "scaled_content")

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            base = load_policy(data_dir)
            self.assertEqual(base["generation"], 0)

            r1 = learn_from_rejection(
                data_dir,
                "가치가 별로 없는 콘텐츠",
                affected_urls=["https://dream8837z.github.io/pseo-revenue-autopilot/deposit/deposit-1000man-12m.html"],
                notes="1차 반려",
            )
            self.assertEqual(r1["classified_code"], "low_value_content")
            self.assertEqual(r1["registered_urls"], ["deposit/deposit-1000man-12m.html"])
            p1 = load_policy(data_dir)
            self.assertEqual(p1["min_guide_chars"], 2250)
            self.assertEqual(p1["green_streak"], 0)
            self.assertIn("deposit/deposit-1000man-12m.html", p1["quarantine_watchlist"])

            # Repeated stress rejections must stay clamped cleanly within POLICY_BOUNDS
            for msg in ("가치가 별로 없는 콘텐츠", "Scaled content abuse", "Duplicate content", "AdSense policy violation") * 4:
                learn_from_rejection(data_dir, msg)
            p_stress = load_policy(data_dir)
            verify_policy_bounds(p_stress)
            for key, (lo, hi) in POLICY_BOUNDS.items():
                self.assertTrue(lo <= p_stress[key] <= hi, key)
            for w in p_stress["pillar_weights"].values():
                self.assertTrue(WEIGHT_BOUNDS[0] <= w <= WEIGHT_BOUNDS[1])

            # Rollback cleanly to generation 1
            rb = rollback_policy(data_dir, 1)
            self.assertTrue(rb["ok"])
            self.assertEqual(load_policy(data_dir)["min_guide_chars"], 2250)
            self.assertEqual(load_ledger(data_dir)[0]["event"], "rollback")

    def test_verify_policy_bounds_rejects_violations(self) -> None:
        bad = copy.deepcopy(DEFAULT_POLICY)
        bad["min_guide_chars"] = 500
        with self.assertRaises(ValueError):
            verify_policy_bounds(bad)

        bad2 = copy.deepcopy(DEFAULT_POLICY)
        bad2["block_ads_on_noindex"] = False
        with self.assertRaises(ValueError):
            verify_policy_bounds(bad2)

        bad3 = copy.deepcopy(DEFAULT_POLICY)
        bad3["warn_indexed_jaccard"] = 0.72
        bad3["hard_indexed_jaccard"] = 0.65
        with self.assertRaises(ValueError):
            verify_policy_bounds(bad3)

    def test_gsc_deadweight_streak_and_cli_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _build_clean_site(Path(tmp))
            (cfg.data_dir / "gsc_pages_pseo.csv").write_text(
                "page,clicks,impressions\n"
                f"{cfg.site_url}/deposit/deposit-5000man-12m.html,45,1200\n"
                f"{cfg.site_url}/startup/all.html,0,0\n",
                encoding="utf-8",
            )
            dec = run_guardian(
                cfg.dist_dir,
                site_url=cfg.site_url,
                data_dir=cfg.data_dir,
                monetization_mode="adsense_review",
                adsense_client_id=cfg.adsense_client_id,
            )
            self.assertTrue(dec.evaluation.gsc_present)
            self.assertIn("startup/all.html", dec.evaluation.gsc_zero_pages)
            pol = load_policy(cfg.data_dir)
            self.assertEqual(pol["gsc_zero_streak"]["startup/all.html"], 1)
            self.assertNotIn("deposit/deposit-5000man-12m.html", pol["gsc_zero_streak"])

            # Verify CLI subcommands execute cleanly
            env = {
                "DIST_DIR": str(cfg.dist_dir),
                "DATA_DIR": str(cfg.data_dir),
                "ADSENSE_CLIENT_ID": cfg.adsense_client_id,
                "DRY_RUN": "false",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                self.assertEqual(cli.main(["guardian", "--json"]), 0)
                self.assertEqual(cli.main(["learn-rejection", "--reason", "탐색 문제"]), 0)
                self.assertEqual(cli.main(["guardian-rollback", "--gen", "1"]), 0)


if __name__ == "__main__":
    unittest.main()
