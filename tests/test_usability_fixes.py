"""Usability review fixes (2026-12-04 heuristic review, plan 9.5): F-01, F-02, F-05, F-07, F-08, F-10, F-12, F-14."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from pseo_engine import layout, public_hubs
from tests._browser import built_site, node_playwright_ok, run_node
from tests._support import make_cfg

BP = "/pseo-revenue-autopilot/"


def _options(page: str, name: str) -> list[tuple[int, str]]:
    sel = re.search(rf'<select[^>]*name="{name}"[^>]*>(.*?)</select>', page, re.S).group(1)
    return [(int(v), t) for v, t in re.findall(r'<option value="(\d+)"[^>]*>([^<]*)</option>', sel)]


class TestStaticFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, _base = built_site()

    def page(self, rel: str) -> str:
        return (self.dist / rel).read_text(encoding="utf-8")

    def test_f02_cheongyak_bands_are_the_legal_table(self) -> None:
        pages = sorted((self.dist / "cheongyak").glob("*.html"))
        self.assertTrue(pages)
        for p in pages:
            text = p.read_text(encoding="utf-8")
            home, dep, acc = _options(text, "homeless"), _options(text, "dependents"), _options(text, "account")
            # 무주택기간 17구간 0~32점: 유주택·30세 미만 미혼 0점, 1년 미만 2점, 이후 1년마다 2점, 15년 이상 32점
            self.assertEqual([v for v, _ in home], list(range(0, 33, 2)), p)
            self.assertIn("30세 미만 미혼", home[0][1])
            self.assertIn("유주택", home[0][1])
            self.assertEqual(home[1][1], "1년 미만 (2점)")
            self.assertEqual(home[-1][1], "15년 이상 (32점)")
            # 부양가족 0~6명 이상 7구간: 0명 5점 … 5명 30점, 6명 이상 35점
            self.assertEqual([v for v, _ in dep], [5, 10, 15, 20, 25, 30, 35], p)
            self.assertEqual(dep[5][1], "5명 (30점)")
            self.assertEqual(dep[-1][1], "6명 이상 (35점)")
            # 통장 가입기간 17구간: 6개월 미만 1점, 6개월~1년 미만 2점 … 15년 이상 17점
            self.assertEqual([v for v, _ in acc], list(range(1, 18)), p)
            self.assertEqual(acc[0][1], "6개월 미만 (1점)")
            self.assertEqual(acc[1][1], "6개월~1년 미만 (2점)")
            self.assertEqual(acc[-1][1], "15년 이상 (17점)")
            for opts in (home, dep, acc):
                for v, t in opts:
                    self.assertTrue(t.endswith(f"({v}점)"), t)
            self.assertEqual(home[-1][0] + dep[-1][0] + acc[-1][0], 84)
            # the static first paint matches the selected defaults
            sel = sum(int(re.search(rf'<select[^>]*name="{n}"[^>]*>.*?<option value="(\d+)" selected', text, re.S).group(1))
                      for n in ("homeless", "dependents", "account"))
            self.assertIn(f"{sel}점 / 84점", text)
        self.assertEqual(len(public_hubs.CHEONGYAK_HOMELESS_BANDS), 17)
        self.assertEqual(len(public_hubs.CHEONGYAK_DEPENDENT_BANDS), 7)
        self.assertEqual(len(public_hubs.CHEONGYAK_ACCOUNT_BANDS), 17)

    def test_f01_period_fields_carry_unit_and_range(self) -> None:
        loans = sorted((self.dist / "loan").glob("*.html"))
        self.assertTrue(loans)
        for p in loans:
            text = p.read_text(encoding="utf-8")
            inp = re.search(r'<input[^>]*name="months"[^>]*>', text).group(0)
            self.assertIn('data-kind="period"', inp)
            self.assertIn('data-unit="month"', inp)
            self.assertIn('data-min="6"', inp)
            self.assertIn('data-max="480"', inp)
            fid = re.search(r'id="([^"]+)"', inp).group(1)
            chips = re.findall(rf'<button type="button" class="chip" data-chip-for="{fid}" data-value="(\d+)">([^<]+)</button>', text)
            self.assertEqual(chips, [("120", "10년"), ("240", "20년"), ("360", "30년")], p)
        sev = self.page("severance/sev-250man-10y.html")
        self.assertRegex(sev, r'<input[^>]*data-kind="period" data-unit="year" data-min="1" data-max="40" name="years"')

    def test_f08_json_formatter_in_search_index(self) -> None:
        rows = json.loads(self.page("search-index.json"))
        urls = {r["u"] for r in rows}
        self.assertIn(BP + "tools/json-formatter.html", urls)
        hit = [r for r in rows if "json" in r["t"].lower()]
        self.assertTrue(any(r["u"].endswith("tools/json-formatter.html") and r["lang"] == "ko" for r in hit))
        sub = json.loads(self.page("category/convert-tools/search-index.json"))
        self.assertIn(BP + "tools/json-formatter.html", {r["u"] for r in sub})
        # still no noindex URL in the index (plan 3.5)
        for r in rows:
            rel = r["u"].replace(BP, "", 1) or "index.html"
            rel += "index.html" if rel.endswith("/") else ""
            robots = re.search(r'<meta name="robots" content="([^"]*)"', self.page(rel)).group(1)
            self.assertNotIn("noindex", robots, rel)

    def test_f12_home_has_no_english_section(self) -> None:
        home = self.page("index.html")
        self.assertNotIn("영문 계산기", home)
        self.assertNotIn('id="h-en"', home)
        main = re.search(r"<main\b.*?</main>", home, re.S).group(0)
        for pre in ("en/", "en-pro/", "en-tools/", "convert/margin-cost", "convert/bmi-en"):
            self.assertNotIn(f'href="{BP}{pre}', main, pre)
        self.assertEqual(len(re.findall(r'<h2 id="h-', main)), 7)
        # the English URLs stay (plan 0.3)
        for _pre, _label, path in layout.EN_FAMILIES:
            self.assertTrue((self.dist / path).exists(), path)

    def test_f10_json_buttons_use_ds_classes(self) -> None:
        for rel, primary in (("tools/json-formatter.html", "정렬"), ("en-tools/json-formatter.html", "Format")):
            text = self.page(rel)
            btns = re.findall(r'<button([^>]*)data-action="(format|minify|copy)"[^>]*>([^<]*)', text)
            self.assertEqual([b[1] for b in btns], ["format", "minify", "copy"], rel)
            for attrs, action, label in btns:
                whole = re.search(rf'<button[^>]*data-action="{action}"[^>]*>', text).group(0)
                self.assertNotIn("style=", whole, rel)
                want = "btn btn-primary" if action == "format" else "btn btn-secondary"
                self.assertIn(f'class="{want}"', whole, rel)
            self.assertTrue(btns[0][2].startswith(primary))
            self.assertEqual(text.count("btn-primary"), 1, rel)  # one primary per screen (plan 3.3)


class TestSampleBanner(unittest.TestCase):
    """F-14: the developer banner exists only in DRY_RUN sample builds, never in an operating build."""

    def _render(self, *, dry_run: bool, sample: bool) -> str:
        cfg = make_cfg(Path(tempfile.gettempdir()), dry_run=dry_run)
        return layout.render_page(
            cfg, title="t", description="d", canonical_url=f"{cfg.site_url}/x.html", body_html="<h1>x</h1>",
            json_ld_objects=[], is_sample_data=sample,
        )

    def test_operating_build_never_shows_banner(self) -> None:
        self.assertNotIn("sample-banner", self._render(dry_run=False, sample=True))
        self.assertNotIn("sample-banner", self._render(dry_run=False, sample=False))
        self.assertNotIn("sample-banner", self._render(dry_run=True, sample=False))
        self.assertIn('class="sample-banner" data-mode="sample"', self._render(dry_run=True, sample=True))

    def test_cli_banner_flag_requires_dry_run(self) -> None:
        src = (Path(layout.__file__).parent / "cli.py").read_text(encoding="utf-8")
        self.assertRegex(src, r"is_sample = cfg\.dry_run and \(")


@unittest.skipUnless(node_playwright_ok(), "node playwright not available")
class TestBrowserFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, cls.base = built_site()
        cls.loan = BP + "loan/" + sorted(p.name for p in (cls.dist / "loan").glob("*.html"))[0]

    def run_at(self, path: str, script: str) -> dict:
        return run_node(f"await page.goto(cfg.url, {{waitUntil: 'load'}});\n{script}", {"url": self.base + path})

    def test_f01_loan_period_years_and_errors(self) -> None:
        out = self.run_at(
            self.loan,
            """const sel = '[data-widget="loan-calc"] [name="months"]';
            const other = '[data-widget="loan-calc"] [name="rate"]';
            const raw = () => page.$eval(sel, e => HTMLInputElement.prototype.__lookupGetter__('value').call(e));
            const state = async () => page.$eval(sel, e => ({v: e.value, inv: e.getAttribute('aria-invalid'),
              err: (document.getElementById(e.id + '-err') || {}).textContent || '',
              monthly: document.querySelector('[data-widget="loan-calc"] [data-out="monthly"]').textContent}));
            const settle = async () => { await page.focus(other); await page.waitForTimeout(50); };
            const res = {};
            for (const [k, text] of [['y30', '30년'], ['m360', '360개월'], ['ym', '30년 6개월'], ['yEn', '30y'],
                                     ['plain', '360'], ['bad', '3x0'], ['high', '500'], ['low', '5'], ['yHigh', '41년']]) {
              await page.fill(sel, text);
              await page.waitForTimeout(50);
              const live = await state();
              await settle();
              res[k] = {live, after: await state(), raw: await raw()};
            }
            await page.fill(sel, '12');
            await page.click('[data-widget="loan-calc"] .chip[data-value="360"]');
            await page.waitForTimeout(50);
            res.chip = {v: await page.$eval(sel, e => e.value),
                        focus: await page.evaluate(s => document.activeElement === document.querySelector(s), sel),
                        monthly: (await state()).monthly};
            return res;"""
        )
        # '30년' is 360 months while typing and after blur, never 30 months
        self.assertEqual(out["y30"]["live"]["v"], "360")
        self.assertEqual(out["y30"]["raw"], "360")
        self.assertIsNone(out["y30"]["after"]["inv"])
        self.assertEqual(out["y30"]["after"]["monthly"], out["plain"]["after"]["monthly"])
        self.assertEqual(out["m360"]["after"]["v"], "360")
        self.assertEqual(out["ym"]["after"]["v"], "366")
        self.assertEqual(out["yEn"]["after"]["v"], "360")
        self.assertIsNone(out["plain"]["after"]["inv"])
        # other text is kept as typed and reported, not stripped to '30'
        self.assertEqual(out["bad"]["raw"], "3x0")
        self.assertEqual(out["bad"]["after"]["inv"], "true")
        self.assertIn("30년", out["bad"]["after"]["err"])
        # range 6~480 months
        for k in ("high", "low", "yHigh"):
            self.assertEqual(out[k]["after"]["inv"], "true", k)
            self.assertIn("6~480개월", out[k]["after"]["err"], k)
        self.assertEqual(out["chip"]["v"], "360")
        self.assertTrue(out["chip"]["focus"])
        self.assertEqual(out["chip"]["monthly"], out["plain"]["after"]["monthly"])

    def test_f01_year_unit_field_reads_months(self) -> None:
        out = self.run_at(
            BP + "severance/sev-250man-10y.html",
            """const sel = '[name="years"][data-unit="year"]';
            await page.fill(sel, '18개월'); await page.focus('[name="salary"], [name="monthly"], input:not([name="years"])');
            const a = await page.$eval(sel, e => [e.value, e.getAttribute('aria-invalid')]);
            await page.fill(sel, '50'); await page.focus('input:not([name="years"])');
            const b = await page.$eval(sel, e => [e.value, e.getAttribute('aria-invalid'), (document.getElementById(e.id + '-err') || {}).textContent || '']);
            return {a, b};"""
        )
        self.assertEqual(out["a"], ["1.5", None])
        self.assertEqual(out["b"][1], "true")
        self.assertIn("1~40년", out["b"][2])

    def test_f05_f07_json_tool_korean_status_and_cleared_output(self) -> None:
        out = self.run_at(
            BP + "tools/json-formatter.html",
            """const root = '[data-widget="tool-json"]';
            const st = () => page.$eval(root + ' [data-out="status"]', e => e.textContent);
            const outv = () => page.$eval(root + ' [name="output"]', e => e.value);
            await page.click(root + ' [data-action="format"]');
            const ok = {st: await st(), out: await outv()};
            await page.fill(root + ' [name="input"]', '{"a":1,}');
            await page.click(root + ' [data-action="format"]');
            const bad = {st: await st(), out: await outv()};
            await page.fill(root + ' [name="input"]', '[1,2]');
            await page.click(root + ' [data-action="minify"]');
            const min = {st: await st(), out: await outv()};
            await page.fill(root + ' [name="input"]', 'nope');
            await page.click(root + ' [data-action="minify"]');
            const badMin = {st: await st(), out: await outv()};
            return {ok, bad, min, badMin};"""
        )
        self.assertTrue(out["ok"]["out"])
        self.assertTrue(out["ok"]["st"].startswith("완료: 올바른 JSON이에요("), out["ok"]["st"])
        self.assertEqual(out["bad"]["out"], "")
        self.assertTrue(out["bad"]["st"].startswith("JSON 형식이 맞지 않아요."), out["bad"]["st"])
        self.assertIn("쉼표와 큰따옴표를 확인해 주세요.", out["bad"]["st"])
        self.assertEqual(out["min"]["out"], "[1,2]")
        self.assertTrue(out["min"]["st"].startswith("완료: 한 줄로 압축했어요("))
        self.assertEqual(out["badMin"]["out"], "")
        for k in ("ok", "bad", "min", "badMin"):
            self.assertIsNone(re.search(r"[A-Za-z]{3,}", out[k]["st"].replace("JSON", "")), out[k]["st"])

    def test_f07_english_tool_keeps_english_status(self) -> None:
        out = self.run_at(
            BP + "en-tools/json-formatter.html",
            """const root = '[data-widget="tool-json"]';
            await page.click(root + ' [data-action="format"]');
            const ok = await page.$eval(root + ' [data-out="status"]', e => e.textContent);
            await page.fill(root + ' [name="input"]', '{');
            await page.click(root + ' [data-action="format"]');
            return {ok, bad: await page.$eval(root + ' [data-out="status"]', e => e.textContent),
                    out: await page.$eval(root + ' [name="output"]', e => e.value)};"""
        )
        self.assertTrue(out["ok"].startswith("Valid JSON ("))
        self.assertTrue(out["bad"].startswith("Invalid JSON: "))
        self.assertEqual(out["out"], "")


if __name__ == "__main__":
    unittest.main()
