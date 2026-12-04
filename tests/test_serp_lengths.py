"""R-15 / L-10: SERP title and description templates and lengths.

- KO title <= 30, description <= 80; EN 60 / 155; no em dash, parentheses <= 1 in titles
- every templated KO tool page keeps the core expression in the first 15 title characters and
  in the first 60 description characters (Naver snippet)
- descriptions follow ``{입력}을 넣으면 {결과}를 계산해요. {기관} {기준일} 기준.``
- titles stay unique; category hubs and the calculator home keep their plan 4.3 titles
"""

from __future__ import annotations

import html
import re
import tempfile
import unittest
from pathlib import Path

from pseo_engine import layout, serp, taxonomy
from tests._support import build_live_site, make_cfg

TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
DESC_RE = re.compile(r'<meta name="description" content="([^"]*)">')
LANG_RE = re.compile(r'<html lang="([a-z-]+)"')
DESC_FORM = re.compile(r"(?:(?:을|를) 넣으면 .+(?:을|를) 계산해요\.|계산해요\.|정리했어요\.)(?: \S.* \d{4}-\d{2}-\d{2} 기준\.)?$")


def _rule_for(rel: str) -> serp.Rule | None:
    return next((r for r in serp.RULES if re.search(r.rel, rel)), None)


class TestSerpBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cfg = build_live_site(Path(cls._tmp.name))
        cls.pages: dict[str, tuple[str, str, str]] = {}
        for p in sorted(cfg.dist_dir.rglob("*.html")):
            text = p.read_text(encoding="utf-8")
            t, d, lang = TITLE_RE.search(text), DESC_RE.search(text), LANG_RE.search(text)
            if not (t and d and lang):
                continue  # search-engine verification stubs have no <head>
            rel = p.relative_to(cfg.dist_dir).as_posix()
            cls.pages[rel] = (html.unescape(t.group(1)).strip(), html.unescape(d.group(1)), lang.group(1))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_lengths_l10(self) -> None:
        self.assertGreater(len(self.pages), 400)
        bad = []
        for rel, (t, d, lang) in self.pages.items():
            tmax, dmax = (60, 155) if lang == "en" else (30, 80)
            if len(t) > tmax or len(d) > dmax or "—" in t or t.count("(") > 1 or not d:
                bad.append((rel, len(t), len(d), t))
        self.assertEqual(bad, [])

    def test_templated_pages_core_in_front(self) -> None:
        seen: dict[str, int] = {}
        bad = []
        for rel, (t, d, lang) in self.pages.items():
            rule = _rule_for(rel)
            if rule is None or lang != "ko":
                continue
            seen[rule.name] = seen.get(rule.name, 0) + 1
            # the working title is gone: the page title must itself parse as one of the template's outputs
            core = rule.core.split("{")[0] or None
            if core is None:  # loan: core is the product slot
                core = next(k for k in ("주택담보대출", "전세자금대출") if k in t)
            if not serp.core_in_front(t, core):
                bad.append(("title", rel, t))
            if not serp.core_in_front(d, core, serp.CORE_DESC_SPAN):
                bad.append(("desc", rel, d))
            if not DESC_FORM.search(d):
                bad.append(("form", rel, d))
        self.assertEqual(bad, [])
        # every rule was exercised by the real build (a generator title change would silently skip it)
        self.assertEqual(sorted(seen), sorted(r.name for r in serp.RULES))

    def test_org_and_as_of_sentence(self) -> None:
        t, d, _ = self.pages["deposit/deposit-10000man-12m.html"]
        self.assertEqual(t, "1억 원 정기예금 12개월 이자 계산 · 세후 금액")
        self.assertRegex(d, r"^정기예금 1억 원·12개월 조건을 넣으면 세후 이자와 만기 수령액을 계산해요\. 금융감독원 \d{4}-\d{2}-\d{2} 기준\.$")
        t, d, _ = self.pages["apt/bundang.html"]
        self.assertEqual(t, "성남 분당구 아파트 실거래가·전세가율")
        self.assertTrue(d.endswith("기준.") and "국토교통부" in d)

    def test_titles_unique(self) -> None:
        seen: dict[str, str] = {}
        dups = []
        for rel, (t, _d, _l) in self.pages.items():
            if t in seen:
                dups.append((rel, seen[t], t))
            seen[t] = rel
        self.assertEqual(dups, [])

    def test_hub_and_home_titles_untouched(self) -> None:
        self.assertEqual(self.pages["index.html"][0], "카테고리별 계산기 | 핀툴랩")
        for c in taxonomy.CATEGORIES:
            self.assertEqual(self.pages[f"category/{c['slug']}/index.html"][0], f"{c['h1']} 계산기 | 핀툴랩")


class TestSerpUnits(unittest.TestCase):
    def test_salary_template_keeps_year(self) -> None:
        t, d, name = serp.apply("salary/salary-2400man.html", "2031 연봉 2,400만 원 실수령액 계산기", "x", "2031-01-01")
        self.assertEqual(name, "salary")
        self.assertEqual(t, "2031 연봉 실수령액 계산기 · 2,400만 원")
        self.assertTrue(d.endswith("국세청 2031-01-01 기준."))

    def test_long_candidate_falls_back(self) -> None:
        # '1,000만 원' makes the first deposit candidate 32 chars -> the shorter one wins
        t, _d, _n = serp.apply("deposit/deposit-1000man-12m.html", "정기예금 1,000만 원 12개월 세후 이자 계산기", "x", "2026-12-03")
        self.assertEqual(t, "1,000만 원 정기예금 12개월 이자 계산")
        self.assertLessEqual(len(t), serp.TITLE_MAX_KO)

    def test_region_trimmed_to_keep_core(self) -> None:
        t, _d, _n = serp.apply("apt/yeongdeungpo.html", "2026 서울 영등포구 아파트 실거래가·전세가율", "x", "2026-12-03")
        self.assertEqual(t, "영등포구 아파트 실거래가·전세가율")
        self.assertTrue(serp.core_in_front(t, "아파트 실거래가"))

    def test_desc_drops_org_sentence_when_over_80(self) -> None:
        _t, d, _n = serp.apply("life/customs-1200-150usd.html", "일본·중국·유럽 해외직구 $1200 관부가세 계산기", "x", "2026-12-03")
        self.assertLessEqual(len(d), serp.DESC_MAX_KO)
        self.assertTrue(d.endswith("계산해요."))

    def test_unmatched_passes_through(self) -> None:
        self.assertEqual(serp.apply("tools/json-formatter.html", "JSON 정리·검증·압축 도구", "d", "x"),
                         ("JSON 정리·검증·압축 도구", "d", None))
        # a rule's directory with an unknown title shape is left alone (and caught by the build test)
        self.assertIsNone(serp.apply("deposit/x.html", "새 예금 페이지", "d", "x")[2])

    def test_josa(self) -> None:
        self.assertEqual(serp.josa("조건"), "조건을")
        self.assertEqual(serp.josa("진료비"), "진료비를")
        self.assertEqual(serp.josa("$150"), "$150을")

    def test_render_page_applies_template_and_l10(self) -> None:
        cfg = make_cfg(Path(tempfile.gettempdir()))
        page = layout.render_page(
            cfg, title="월급 250만 원 10년 근속 퇴직금 계산기", description="긴 설명 " * 30,
            canonical_url=f"{cfg.site_url}/severance/sev-250man-10y.html", body_html="<h1>퇴직금</h1>",
            json_ld_objects=[], as_of="2026-12-03",
        )
        self.assertIn("<title>퇴직금 계산기 · 월급 250만 원 10년 근속</title>", page)
        self.assertIn('content="퇴직금 계산에 월급 250만 원·근속 10년 조건을 넣으면 법정 퇴직금과 실업급여를 계산해요. 고용노동부 2026-12-03 기준."', page)
        # H1 stays the task sentence (R-15: H1 is not the SERP title)
        self.assertIn("<h1>퇴직금</h1>", page)


if __name__ == "__main__":
    unittest.main()
