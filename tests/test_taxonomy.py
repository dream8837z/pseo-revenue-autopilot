"""Plan 5.1-5.3 / P-09: taxonomy drives header, breadcrumbs, category hubs, home and search index."""

from __future__ import annotations

import json
import re
import unittest

from pseo_engine import taxonomy
from tests._browser import built_site

LABELS = [c["nav_label"] for c in taxonomy.CATEGORIES]


def _text(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s).strip()


class TestTaxonomy(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, _ = built_site()

    def page(self, rel: str) -> str:
        return (self.dist / rel).read_text(encoding="utf-8")

    def test_table_matches_plan(self) -> None:
        self.assertEqual(LABELS, ["예적금·투자", "대출", "연봉·세금", "부동산·청약", "정부지원", "생활·의료", "변환 도구"])
        self.assertEqual(len(set(taxonomy.DIR_TO_SLUG)), 17)

    def test_header_labels_on_every_ko_page(self) -> None:
        for rel in ("index.html", "deposit/deposit-5000man-12m.html", "category/loan/index.html", "convert/area-84m2-to-pyeong.html"):
            if not (self.dist / rel).exists():
                continue
            html = self.page(rel)
            nav = re.search(r'<nav class="ygg-nav" aria-label="주요 카테고리">(.*?)</nav>', html, re.S).group(1)
            self.assertEqual([_text(a) for a in re.findall(r"<a [^>]*>.*?</a>", nav)], LABELS, rel)
            self.assertIn('<a class="skip-link" href="#main">', html)
            self.assertIn('<main id="main"', html)

    def test_category_hubs(self) -> None:
        for c in taxonomy.CATEGORIES:
            html = self.page(f"category/{c['slug']}/index.html")
            crumb = re.search(r'<nav class="ygg-breadcrumb".*?<ol>(.*?)</ol>', html, re.S).group(1)
            self.assertEqual(_text(re.findall(r"<li[^>]*>.*?</li>", crumb)[-1]), c["nav_label"])
            self.assertEqual(_text(re.search(r"<h1>(.*?)</h1>", html, re.S).group(1)), f"{c['h1']} 계산기")
            self.assertIn(f"<title>{c['h1']} 계산기 | 핀툴랩</title>", html)
            self.assertIn('aria-current="page"', html)
            self.assertIn('"@type": "CollectionPage"', html)

    def test_tool_breadcrumb_points_to_its_category(self) -> None:
        html = self.page("deposit/deposit-5000man-12m.html")
        self.assertIn('class="bc-mobile" href="/pseo-revenue-autopilot/category/savings/"', html)
        self.assertNotIn('class="breadcrumb"', html)
        self.assertNotRegex(_text(re.search(r'<nav class="ygg-breadcrumb".*?</nav>', html, re.S).group(0)), "autopilot|pseo")

    def test_home_role(self) -> None:
        html = self.page("index.html")
        self.assertIn("<h1>카테고리별로 계산기를 찾아요</h1>", html)
        self.assertIn("<title>카테고리별 계산기 | 핀툴랩</title>", html)
        self.assertEqual(html.count('class="card card--tool"'), 7)
        self.assertNotIn('class="aff-box"', html)
        self.assertNotIn("ad-slot", html)
        self.assertNotIn('id="hub-search"', html)
        self.assertNotIn("link-pill", html)
        for c in taxonomy.CATEGORIES:
            sec = re.search(rf'<section class="cat-section" aria-labelledby="h-{c["slug"]}">(.*?)</section>', html, re.S).group(1)
            self.assertLessEqual(sec.count("<li>"), 4)

    def test_search_index(self) -> None:
        raw = (self.dist / "search-index.json").read_bytes()
        self.assertLessEqual(len(raw), 30 * 1024)
        rows = json.loads(raw)
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(set(r), {"t", "u", "c", "site", "lang"})
            self.assertIn(r["c"], LABELS)
            rel = r["u"].replace("/pseo-revenue-autopilot/", "", 1) or "index.html"
            if rel.endswith("/"):
                rel += "index.html"
            html = self.page(rel)
            self.assertNotIn("noindex", re.search(r'<meta name="robots" content="([^"]*)"', html).group(1), rel)
        for c in taxonomy.CATEGORIES:
            sub = json.loads((self.dist / "category" / c["slug"] / "search-index.json").read_text(encoding="utf-8"))
            self.assertTrue(all(r["c"] == c["nav_label"] for r in sub))

    def test_nav_links_export(self) -> None:
        rows = json.loads((self.dist / "assets" / "ds" / "nav_links_ko.json").read_text(encoding="utf-8"))
        self.assertEqual([r["nav_label"] for r in rows], LABELS)


if __name__ == "__main__":
    unittest.main()
