"""R-11 / P-01: affiliate CTA policy."""

from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pseo_engine import aff_policy
from pseo_engine.fetchers import fetch_financial_products, fetch_subsidy_programs
from pseo_engine.generator import generate_site

from tests._support import html_files, make_cfg

ANCHOR_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S)
ASIDE_RE = re.compile(r'<aside class="aff-box".*?</aside>', re.S)


def _clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("AFF_")}


def _build(env: dict[str, str]) -> tuple[tempfile.TemporaryDirectory, Path]:
    tmp = tempfile.TemporaryDirectory()
    cfg = make_cfg(Path(tmp.name), dry_run=True)
    with mock.patch.dict(os.environ, env, clear=True):
        products, _ = fetch_financial_products(cfg)
        subsidies, _ = fetch_subsidy_programs(cfg)
        generate_site(cfg, products, subsidies, is_sample_data=False)
    return tmp, cfg.dist_dir


class TestResolve(unittest.TestCase):
    def test_default_is_single_fallback(self) -> None:
        self.assertEqual(aff_policy.render_box("loan", "loan", env={}), "")
        link = aff_policy.resolve("loan", "loan", env={})
        self.assertIn(link.href, aff_policy.FALLBACK_LINKS)
        self.assertEqual(link.label, aff_policy.FALLBACK_LABEL)
        self.assertEqual(link.kind, "coupang")
        box = aff_policy.render_box("loan", "loan", env={"MONETIZATION_MODE": "monetize"})
        self.assertEqual(len(re.findall(r"<a\b", box)), 1)

    def test_fin_cpa_domains_dropped_without_review(self) -> None:
        for url in ("https://iryan.kr/t8hdd04j25", "https://tenping.kr/abc"):
            for label in ("카드 발급", "대출 한도 조회", "장기렌트 견적"):
                env = {"AFF_LINK_LOAN": f"{url}|{label}"}
                link = aff_policy.resolve("loan", "loan", env=env)
                self.assertEqual(link.kind, "coupang", (url, label))
                self.assertNotIn("iryan", link.href)
                self.assertNotIn("tenping", link.href)
                fin = aff_policy.FinCpa(url, label, label)
                self.assertEqual(aff_policy.resolve("life", "auto", fin_cpa=fin, env={}).kind, "coupang")
                # only review number without advertiser OK -> still dropped
                env2 = {"AFF_FIN_REVIEW_NO": "제2026-001호"}
                self.assertEqual(aff_policy.resolve("life", "auto", fin_cpa=fin, env=env2).kind, "coupang")

    def test_fin_cpa_rendered_with_review_number(self) -> None:
        env = {
            "MONETIZATION_MODE": "monetize",
            "AFF_FIN_REVIEW_NO": "여신금융협회 심의필 제2026-123호",
            "AFF_FIN_ADVERTISER_OK": "true",
        }
        box = aff_policy.render_box("salary-tax", "salary", fin_cpa=aff_policy.MONEY_CARD, env=env)
        self.assertIn("iryan.kr", box)
        self.assertIn("제2026-123호", box)
        self.assertLess(box.index("심의필"), box.index("<a "))

    def test_coupang_never_gets_finance_label(self) -> None:
        env = {"AFF_LINK_SAVINGS": "https://link.coupang.com/a/custom|고금리 예금 비교하기"}
        link = aff_policy.resolve("savings", "deposit", env=env)
        self.assertEqual(link.href, "https://link.coupang.com/a/custom")
        self.assertEqual(link.label, aff_policy.FALLBACK_LABEL)

    def test_placement_env_wins_over_category(self) -> None:
        env = {
            "AFF_LINK_LOAN": "https://link.coupang.com/a/cat",
            "AFF_LINK_LOAN_LOAN": "https://link.coupang.com/a/placement|생활용품 보기",
        }
        link = aff_policy.resolve("loan", "loan", env=env)
        self.assertEqual(link.href, "https://link.coupang.com/a/placement")
        self.assertEqual(link.label, "생활용품 보기")


class TestBuiltSiteAdSenseReview(unittest.TestCase):
    def test_default_adsense_review_has_zero_aff_boxes(self) -> None:
        tmp, dist = _build(_clean_env())
        try:
            for path in html_files(dist):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn('class="aff-box"', text, path)
                self.assertNotIn("coupang.com", text, path)
        finally:
            tmp.cleanup()


class TestBuiltSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        env = _clean_env()
        env["MONETIZATION_MODE"] = "monetize"
        cls._tmp, cls.dist = _build(env)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_no_finance_cpa_and_no_finance_label_on_coupang(self) -> None:
        offenders = []
        for path in html_files(self.dist):
            text = path.read_text(encoding="utf-8")
            if "iryan.kr" in text or "tenping" in text:
                offenders.append((path.name, "fin-cpa"))
            for attrs, label in ANCHOR_RE.findall(text):
                if "coupang.com" in attrs and aff_policy.FIN_LABEL_RE.search(re.sub("<[^>]+>", "", label)):
                    offenders.append((path.name, label))
        self.assertEqual(offenders, [])

    def test_one_link_per_placement_and_no_duplicate_href(self) -> None:
        boxes_seen = 0
        for path in html_files(self.dist):
            text = path.read_text(encoding="utf-8")
            boxes = ASIDE_RE.findall(text)
            boxes_seen += len(boxes)
            self.assertLessEqual(len(boxes), 1, path)
            aff_hrefs = [
                h for h in re.findall(r'href="([^"]+)"', text) if "coupang.com" in h or "iryan" in h or "tenping" in h
            ]
            self.assertEqual(len(aff_hrefs), len(set(aff_hrefs)), path)
            for box in boxes:
                self.assertEqual(len(re.findall(r"<a\b", box)), 1, path)
                # disclosure above the CTA
                self.assertLess(box.index("aff-disclosure"), box.index("<a "), path)
                self.assertIn("쿠팡 파트너스 활동의 일환", box)
                self.assertIsNone(re.search(r"골드박스|특가|오늘의", box), path)
        self.assertGreater(boxes_seen, 100)

    def test_money_tree_claims_removed(self) -> None:
        for path in html_files(self.dist):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("발급 조건 없", text, path)
            self.assertNotIn("누구나 간편 신청", text, path)

    def test_home_box_is_at_bottom_without_goldbox(self) -> None:
        # plan 5.3: the calculator home carries no affiliate/ad block; category hubs keep one at the bottom
        home = (self.dist / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("골드박스", home)
        self.assertNotIn('class="aff-box"', home)
        hub = (self.dist / "category" / "savings" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("골드박스", hub)
        main = hub[hub.index("<main"): hub.index("</main>")]
        self.assertEqual(main.count('class="aff-box"'), 1)
        self.assertGreater(main.rindex('class="aff-box"'), main.rindex("<section"))


class TestBuiltSiteWithReview(unittest.TestCase):
    def test_fin_cpa_only_with_both_env(self) -> None:
        env = _clean_env()
        env.update({"MONETIZATION_MODE": "monetize", "AFF_FIN_REVIEW_NO": "제2026-777호", "AFF_FIN_ADVERTISER_OK": "true"})
        tmp, dist = _build(env)
        try:
            # glob order is filesystem-dependent and salary/ also holds year-end-refund.html
            # (no affiliate box); pick a salary-*man page deterministically.
            salary = sorted((dist / "salary").glob("salary-*man.html"))[0].read_text(encoding="utf-8")
            self.assertIn("iryan.kr", salary)
            self.assertIn("제2026-777호", salary)
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
