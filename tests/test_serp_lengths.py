"""R-15 / L-10: SERP title and description templates and lengths.

- KO title <= 30, description <= 80; EN 60 / 155; no em dash, parentheses <= 1 in titles
- every templated KO tool page keeps the core expression in the first 15 title characters and
  in the first 60 description characters (Naver snippet)
- descriptions follow ``{입력}을 넣으면 {결과}를 계산해요. {기관} {기준일} 기준.`` (list pages
  ``…정리했어요.``); every rule carries the 기준 sentence except the explicit ``serp.ORG_EXEMPT``
- every page in a rule's directory was actually templated by that rule (``serp.TRACE``), and every
  rule matched at least one page
- each rule keeps the plan R-15 category wording (``serp.PLAN_WORDING``)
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
DESC_FORM = re.compile(
    r"^(?P<first>.+?(?:을|를) 넣으면 .+?(?:을|를) 계산해요\.|.+? 정리했어요\.)"
    r"(?: (?P<org>\S+) (?P<date>\d{4}-\d{2}-\d{2}) 기준\.)?$"
)


def desc_form_problem(rule: serp.Rule, d: str) -> str | None:
    """Why ``d`` is not the R-15 description form for ``rule`` (None when it is)."""
    m = DESC_FORM.match(d)
    if not m:
        return "form"
    if m.group("first").endswith("정리했어요.") and not rule.desc_list:
        return "list sentence on a calculator rule"
    if rule.name in serp.ORG_EXEMPT:
        return "org sentence on an exempt rule" if m.group("org") else None
    if m.group("org") != rule.org:
        return f"org {m.group('org')!r} != {rule.org!r}"
    return None


_rule_for = serp.rule_for_rel


class TestSerpBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        serp.TRACE = []
        try:
            cfg = build_live_site(Path(cls._tmp.name))
            cls.trace = list(serp.TRACE)
        finally:
            serp.TRACE = None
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

    def test_every_rule_directory_page_templated(self) -> None:
        # the rule that actually rewrote the title (not just the directory) is recorded by serp.apply
        applied: dict[str, int] = {}
        unmatched = []
        for rel, dir_rule, applied_rule in self.trace:
            if dir_rule is None:
                continue
            if applied_rule != dir_rule:
                unmatched.append((rel, dir_rule, applied_rule))
            else:
                applied[applied_rule] = applied.get(applied_rule, 0) + 1
        self.assertEqual(unmatched, [])
        self.assertEqual(sorted(applied), sorted(r.name for r in serp.RULES))
        # every KO page in a rule directory went through serp.apply
        traced = {rel for rel, d, _a in self.trace if d}
        missing = [rel for rel, (_t, _d, lang) in self.pages.items()
                   if lang == "ko" and _rule_for(rel) and rel not in traced]
        self.assertEqual(missing, [])

    def test_templated_pages_core_in_front(self) -> None:
        bad = []
        for rel, (t, d, lang) in self.pages.items():
            rule = _rule_for(rel)
            if rule is None or lang != "ko":
                continue
            # the working title is gone: the page title must itself parse as one of the template's outputs
            core = rule.core.split("{")[0] or None
            if core is None:  # loan: core is the product slot
                core = next(k for k in ("주택담보대출", "전세자금대출") if k in t)
            if not serp.core_in_front(t, core):
                bad.append(("title", rel, t))
            if not serp.core_in_front(d, core, serp.CORE_DESC_SPAN):
                bad.append(("desc", rel, d))
            problem = desc_form_problem(rule, d)
            if problem:
                bad.append((problem, rel, d))
        self.assertEqual(bad, [])

    def test_org_and_as_of_sentence(self) -> None:
        t, d, _ = self.pages["deposit/deposit-10000man-12m.html"]
        self.assertEqual(t, "1억 원 정기예금 12개월 이자 계산 · 세후 금액")
        self.assertRegex(d, r"^정기예금 1억 원·12개월 조건을 넣으면 세후 이자와 만기 수령액을 계산해요\. 금융감독원 \d{4}-\d{2}-\d{2} 기준\.$")
        t, d, _ = self.pages["apt/bundang.html"]
        self.assertEqual(t, "성남 분당구 아파트 실거래가·전세가율")
        self.assertTrue(d.endswith("기준.") and "국토교통부" in d)

    def test_templated_titles_keep_plan_wording_or_deviation(self) -> None:
        # R15-D2b: every templated title of a plan-category rule carries serp.PLAN_WORDING, or the
        # rule's shortening is recorded in serp.DEVIATIONS
        applied = {rel: a for rel, _d, a in self.trace if a}
        checked: dict[str, int] = {}
        bad = []
        for rel, name in applied.items():
            if name not in serp.PLAN_WORDING:
                continue
            t = self.pages[rel][0]
            checked[name] = checked.get(name, 0) + 1
            if serp.PLAN_WORDING[name] not in t and name not in serp.DEVIATIONS:
                bad.append((rel, name, t))
        self.assertEqual(bad, [])
        self.assertEqual(set(checked), set(serp.PLAN_WORDING))
        # the corrected wordings are real substrings of the built titles (no rule leans on DEVIATIONS here)
        missing = [(rel, n, self.pages[rel][0]) for rel, n in applied.items()
                   if n in serp.PLAN_WORDING and serp.PLAN_WORDING[n] not in self.pages[rel][0]]
        self.assertEqual(missing, [])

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
        # R15-D2b: the dropped '· 세후 금액' is a recorded deviation, and the plan wording survives
        self.assertIn(serp.PLAN_WORDING["deposit"], t)
        self.assertIn("세후 금액", serp.DEVIATIONS["deposit"])

    def test_region_trimmed_to_keep_core(self) -> None:
        t, _d, _n = serp.apply("apt/yeongdeungpo.html", "2026 서울 영등포구 아파트 실거래가·전세가율", "x", "2026-12-03")
        self.assertEqual(t, "영등포구 아파트 실거래가·전세가율")
        self.assertTrue(serp.core_in_front(t, "아파트 실거래가"))

    def test_long_customs_keeps_org_sentence(self) -> None:
        _t, d, n = serp.apply("life/customs-1200-150usd.html", "일본·중국·유럽 해외직구 $1200 관부가세 계산기", "x", "2026-12-03")
        self.assertEqual(n, "customs")
        self.assertLessEqual(len(d), serp.DESC_MAX_KO)
        self.assertEqual(d, "일본·중국·유럽 $1200 직구 금액을 넣으면 관부가세와 면세 한도 초과 여부를 계산해요. 관세청 2026-12-03 기준.")

    def test_freelance_keeps_org_sentence(self) -> None:
        _t, d, n = serp.apply("tax/freelance-11000.html", "2026 프리랜서 1억 1,000만 원 3.3% 종소세 계산", "x", "2026-12-03")
        self.assertEqual(n, "freelance")
        self.assertTrue(d.endswith("국세청 2026-12-03 기준."), d)
        self.assertLessEqual(len(d), serp.DESC_MAX_KO)

    def test_org_sentence_never_dropped(self) -> None:
        # a description that cannot carry its 기준 sentence within 80 chars is not templated at all
        rule = next(r for r in serp.RULES if r.name == "severance")
        long_rule = serp.Rule(**{**rule.__dict__, "desc_result": "법정 퇴직금과 실업급여" + "·추가 항목" * 6})
        self.assertIsNone(serp.build_description(long_rule, {"amt": "250만 원", "yrs": "10년"}, "2026-12-03"))

    def test_org_exempt_allowlist(self) -> None:
        no_org = {r.name for r in serp.RULES if not r.org}
        self.assertEqual(no_org, set(serp.ORG_EXEMPT))
        self.assertLessEqual(len(serp.ORG_EXEMPT), 3)

    def test_desc_form_checker(self) -> None:
        dep = next(r for r in serp.RULES if r.name == "deposit")
        area = next(r for r in serp.RULES if r.name == "area")
        ok = "정기예금 1억 원·12개월 조건을 넣으면 세후 이자와 만기 수령액을 계산해요. 금융감독원 2026-12-03 기준."
        self.assertIsNone(desc_form_problem(dep, ok))
        self.assertIsNotNone(desc_form_problem(dep, ok.rsplit(" 금융감독원", 1)[0]))  # org dropped
        self.assertIsNotNone(desc_form_problem(dep, "전용 84㎡가 몇 평인지 계산해요."))  # no 넣으면 clause
        self.assertIsNone(desc_form_problem(area, "전용 84㎡ 면적을 넣으면 평 ↔ ㎡ 변환과 공급면적 기준 평형을 계산해요."))

    def test_trace_records_applied_rule(self) -> None:
        serp.TRACE = []
        try:
            serp.apply("deposit/x.html", "새 예금 페이지", "d", "x")
            serp.apply("deposit/deposit-10000man-12m.html", "정기예금 1억 원 12개월 세후 이자 계산기", "d", "2026-12-03")
            serp.apply("tools/json.html", "JSON", "d", "x")
            self.assertEqual(serp.TRACE, [("deposit/x.html", "deposit", None),
                                          ("deposit/deposit-10000man-12m.html", "deposit", "deposit"),
                                          ("tools/json.html", None, None)])
        finally:
            serp.TRACE = None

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


class TestSerpPlanWording(unittest.TestCase):
    """One assertion per R-15 category: the plan's fixed wording survives in the rule's output."""

    AS_OF = "2026-12-03"

    def _t(self, rel: str, title: str) -> str:
        t, _d, n = serp.apply(rel, title, "x", self.AS_OF)
        self.assertIsNotNone(n, (rel, title))
        self.assertLessEqual(len(t), serp.TITLE_MAX_KO)
        return t

    def test_savings(self) -> None:  # {금액} 정기예금 이자 계산 · 세후 금액
        t = self._t("deposit/deposit-10000man-12m.html", "정기예금 1억 원 12개월 세후 이자 계산기")
        self.assertRegex(t, r"^1억 원 정기예금 \d+개월 이자 계산 · 세후 금액$")

    def test_loan(self) -> None:  # 대출 이자 계산기 · 원리금균등·원금균등
        t = self._t("loan/mortgage-30000-30y.html", "주택담보대출 3억 원 30년 월 상환액 계산기")
        self.assertEqual(t, "주택담보대출 이자 계산기 · 원리금균등 3억 원 30년")
        self.assertIn("대출 이자 계산기 · 원리금균등", t)

    def test_salary_tax(self) -> None:  # {연도} 연봉 실수령액 계산기
        t = self._t("salary/salary-3000man.html", "2026 연봉 3,000만 원 실수령액 계산기")
        self.assertTrue(t.startswith("2026 연봉 실수령액 계산기"))

    def test_realestate(self) -> None:  # {지역} 아파트 실거래가·전세가율
        self.assertEqual(self._t("apt/bundang.html", "2026 성남 분당구 아파트 실거래가·전세가율"),
                         "성남 분당구 아파트 실거래가·전세가율")

    def test_gov_support(self) -> None:  # {연도} 정부지원금·창업 지원 정리
        self.assertEqual(self._t("subsidy/seoul-youth.html", "2026 서울 청년 지원금 자격·신청 방법"),
                         "2026 정부지원금·창업 지원 정리 · 서울 청년")
        self.assertEqual(self._t("startup/rnd.html", "2026 K-Startup 사업화 창업지원사업 공고"),
                         "2026 창업 지원 정리 · 사업화")
        # long conditions keep '{연도} 정부지원금 정리' / '{연도} 창업 지원 정리' (serp.DEVIATIONS)
        self.assertTrue(self._t("subsidy/x.html", "2026 경기 신혼부부·출산 지원금 자격·신청 방법")
                        .startswith("2026 정부지원금 정리 · "))
        self.assertTrue(self._t("startup/y.html", "2026 K-Startup 기술개발(R&D) 창업지원사업 공고")
                        .startswith("2026 창업 지원 정리 · "))

    def test_life(self) -> None:  # {도구} 계산기 · {핵심 결과}
        self.assertTrue(self._t("life/pension-300-20.html", "월소득 300만 원 20년 납부 국민연금 수령액")
                        .startswith("국민연금 계산기 · 월 수령액 ("))
        self.assertRegex(self._t("life/customs-150.html", "미국 해외직구 $150 관부가세 계산기"),
                         r"관부가세 계산기 · (면세 여부|세액) \(")
        self.assertRegex(self._t("life/jw-5000-4.html", "보증금 5,000만 원 전환율 4.5% 전월세 전환 계산"),
                         r"^전월세 (전환 )?계산기 · (적정 )?월세 ")
        self.assertRegex(self._t("auto/car-3000-60.html", "자동차 3,000만 원 60개월 할부·취등록세 계산"),
                         r"^자동차 할부 계산기 · 월")
        self.assertRegex(self._t("medical/mri.html", "2026 MRI·초음파 검사 비급여 진료비·실손 자기부담금"),
                         r"^MRI·초음파 검사 비급여 계산기 · ")

    def test_convert_tools(self) -> None:  # 평 ↔ ㎡ 변환 계산기
        self.assertEqual(self._t("convert/area-84.html", "전용 84㎡ 몇 평? 25.4평 환산"),
                         "평 ↔ ㎡ 변환 계산기 · 전용 84㎡ 25.4평")

    def test_plan_wording_table_covers_categories(self) -> None:
        cats = {taxonomy.DIR_TO_SLUG[re.sub(r"[\^/\\].*$", "", r.rel.lstrip("^")).split("/")[0]]
                for r in serp.RULES if r.name in serp.PLAN_WORDING}
        self.assertEqual(cats, {"savings", "loan", "salary-tax", "realestate", "gov-support", "life", "convert-tools"})
        # every recorded shortening belongs to a rule that exists
        self.assertLessEqual(set(serp.DEVIATIONS), {r.name for r in serp.RULES})


if __name__ == "__main__":
    unittest.main()
