"""Usability review follow-ups (2026-12-04 review, plan 3.3 / 3.5 / 9.5): F-04, F-11, F-13, N-03."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tests._browser import built_site, node_playwright_ok, run_node

BP = "/pseo-revenue-autopilot/"
HUB_INDEX = "/assets/ds/hub-search-index.json"
# the hub's own file when the sibling checkout is there; otherwise its 숏폼랩 entry, copied verbatim
_HUB_FILE = Path("/home/user/dream8837z.github.io/assets/ds/hub-search-index.json")
_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "hub-search-index.json"


def _hub_index_json() -> str:
    return (_HUB_FILE if _HUB_FILE.exists() else _FIXTURE).read_text(encoding="utf-8")


def _mobile_crumb(page: str) -> list[tuple[str, str]]:
    nav = re.search(r'<nav class="ygg-breadcrumb".*?</nav>', page, re.S).group(0)
    return re.findall(r'<a class="bc-mobile" href="([^"]+)" data-hit>([^<]+)</a>', nav)


class TestStatic(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, _base = built_site()

    def page(self, rel: str) -> str:
        return (self.dist / rel).read_text(encoding="utf-8")

    def test_f13_mobile_crumb_starts_at_hub(self) -> None:
        tool = sorted((self.dist / "loan").glob("mortgage-*.html"))[0].relative_to(self.dist).as_posix()
        self.assertEqual(_mobile_crumb(self.page(tool)), [("/", "핀툴랩"), (BP + "category/loan/", "대출")])
        self.assertEqual(_mobile_crumb(self.page("category/loan/index.html"))[0], ("/", "핀툴랩"))
        # the separator is decorative; no repo name in the crumb
        nav = re.search(r'<nav class="ygg-breadcrumb".*?</nav>', self.page(tool), re.S).group(0)
        self.assertIn('<span class="bc-mobile bc-sep" aria-hidden="true">', nav)
        self.assertNotRegex(re.sub(r"<[^>]+>", "", nav), "autopilot|pseo")

    def test_n03_search_boxes_carry_hub_index(self) -> None:
        pages = ["index.html"] + [p.relative_to(self.dist).as_posix() for p in (self.dist / "category").glob("*/index.html")]
        self.assertGreater(len(pages), 1)
        for rel in pages:
            text = self.page(rel)
            for box in re.findall(r"<div class=\"ygg-search\" data-ygg-search[^>]*>", text):
                self.assertIn(f'data-hub-index="{HUB_INDEX}"', box, rel)
        # search.js itself stays the byte-identical DS copy (behaviour switched on by the attribute only)
        hub_js = Path("/home/user/dream8837z.github.io/assets/ds/search.js")
        if hub_js.exists():
            self.assertEqual((self.dist / "assets" / "ds" / "search.js").read_bytes(), hub_js.read_bytes())

    def test_f11_optional_amounts_allow_zero(self) -> None:
        sal = sorted((self.dist / "salary").glob("salary-*man.html"))[0].read_text(encoding="utf-8")
        self.assertRegex(sal, r'<input[^>]*data-zero-ok[^>]*name="nontax"')
        self.assertNotRegex(sal, r'<input[^>]*data-zero-ok[^>]*name="salary"')

    def test_f11_year_end_fields_are_typed(self) -> None:
        page = self.page("salary/year-end-refund.html")
        sec = re.search(r'<section\b[^>]*data-widget="year-end-refund".*?</section>', page, re.S).group(0)
        inputs = re.findall(r"<input\b[^>]*>", sec)
        self.assertEqual(len(inputs), 4)
        for tag in inputs:
            self.assertIn("data-kind=", tag)
        self.assertRegex(sec, r'<input[^>]*data-kind="count"[^>]*data-min="1"[^>]*name="dependents"')
        self.assertRegex(sec, r'<input[^>]*data-zero-ok[^>]*name="pension_account"')
        self.assertNotRegex(sec, r'<input[^>]*data-zero-ok[^>]*name="total_salary"')
        js = "".join(p.read_text(encoding="utf-8") for p in (self.dist / "assets").glob("*.js"))
        self.assertIn('[data-widget="year-end-refund"]', js)
        self.assertNotIn("num(dEl) || 1", js)  # no silent 1 for an empty dependents field

    def test_f04_peek_css_is_tokens_only_and_out_of_flow(self) -> None:
        css = (self.dist / "assets" / "style.css").read_text(encoding="utf-8")
        rules = " ".join(re.findall(r"\.result-peek[^{]*\{[^}]*\}", css))
        self.assertIn("position:fixed", rules)
        self.assertIn("top:0", rules)
        self.assertNotRegex(rules, r"#[0-9a-fA-F]{3,6}|box-shadow|gradient|var\(--brand\)")
        for px in re.findall(r"(\d+)px", rules):
            self.assertIn(int(px), {1, 4, 8, 12, 16, 24, 32, 48, 56}, rules)


def _widget_pages(dist: Path) -> dict[str, str]:
    """One built page per calculator widget that has typed fields (the year-end refund widget included)."""
    out: dict[str, str] = {}
    for p in sorted(dist.rglob("*.html")):
        text = p.read_text(encoding="utf-8")
        for name in re.findall(r'<section\b[^>]*data-widget="([^"]+)"', text):
            if name not in out and "data-kind=" in text and "data-out=" in text:
                out[name] = "/" + p.relative_to(dist).as_posix()
    return out


@unittest.skipUnless(node_playwright_ok(), "node playwright not available")
class TestBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, cls.base = built_site()
        cls.loan = BP + "loan/" + sorted(p.name for p in (cls.dist / "loan").glob("mortgage-*.html"))[0]

    def test_f11_every_widget_shows_dash_and_error_under_its_input(self) -> None:
        pages = _widget_pages(self.dist)
        self.assertGreaterEqual(len(pages), 20)
        self.assertIn("year-end-refund", pages)
        out = run_node(
            """const res = {};
            for (const [name, path] of Object.entries(cfg.pages)) {
              await page.goto(cfg.base + cfg.bp + path, {waitUntil: 'load'});
              const root = `[data-widget="${name}"]`;
              const fields = await page.$$eval(root + ' input[data-kind]:not([data-optional])', es => es.map(e => e.id));
              const r = res[name] = {fields: fields.length, bad: []};
              for (const id of fields) {
                await page.fill('#' + id, 'abc');
                await page.locator('#' + id).blur();
                await page.waitForTimeout(30);
                const s = await page.evaluate(([root, id]) => {
                  const el = document.getElementById(id), err = document.getElementById(id + '-err');
                  return {outs: [...document.querySelectorAll(root + ' [data-out]')].map(o => o.textContent.trim()),
                    next: el.nextElementSibling && el.nextElementSibling.id, inv: el.getAttribute('aria-invalid'),
                    desc: (el.getAttribute('aria-describedby') || '').split(' '), err: err && err.textContent.trim()};
                }, [root, id]);
                if (s.outs.some(t => t !== '\\u2014') || s.next !== id + '-err' || s.inv !== 'true' ||
                    s.desc.indexOf(id + '-err') < 0 || !s.err) r.bad.push([id, s]);
                await page.reload({waitUntil: 'load'});
              }
            }
            return res;""",
            {"base": self.base, "bp": BP.rstrip("/"), "pages": {k: v for k, v in pages.items()}},
        )
        for name, r in out.items():
            self.assertGreater(r["fields"], 0, name)
            self.assertEqual(r["bad"], [], name)

    def test_f11_year_end_dependents_never_substituted(self) -> None:
        out = run_node(
            """await page.goto(cfg.url, {waitUntil: 'load'});
            const r = '[data-widget="year-end-refund"]';
            const state = () => page.evaluate(r => {
              const el = document.getElementById('ye-dep'), err = document.getElementById('ye-dep-err');
              return {outs: [...document.querySelectorAll(r + ' [data-out]')].map(o => o.textContent.trim()),
                err: err && err.textContent.trim(), next: el.nextElementSibling && el.nextElementSibling.id,
                desc: el.getAttribute('aria-describedby') || '', inv: el.getAttribute('aria-invalid')};
            }, r);
            await page.fill('#ye-salary', '50000000');
            await page.fill('#ye-prepaid', '3000000');
            const res = {};
            for (const v of ['', '0', '2']) {
              await page.fill('#ye-dep', v);
              await page.press('#ye-dep', 'Enter');
              await page.locator('#ye-dep').blur();
              await page.waitForTimeout(50);
              res[v === '' ? 'empty' : v] = await state();
            }
            return res;""",
            {"url": self.base + BP + "salary/year-end-refund.html"},
        )
        for key in ("empty", "0"):
            s = out[key]
            self.assertEqual(s["outs"], ["\u2014", "\u2014"], key)
            self.assertTrue(s["err"], key)
            self.assertEqual(s["next"], "ye-dep-err", key)
            self.assertIn("ye-dep-err", s["desc"].split(), key)
            self.assertEqual(s["inv"], "true", key)
        ok = out["2"]
        self.assertIsNone(ok["err"])
        self.assertIsNone(ok["inv"])
        self.assertRegex(ok["outs"][0], r"^[0-9,]+원$")
        self.assertRegex(ok["outs"][1], r"^(환급|추가 납부) 예상 [0-9,]+원$")

    def test_f11_zero_is_fine_where_zero_is_an_answer(self) -> None:
        sal = BP + "salary/" + sorted(p.name for p in (self.dist / "salary").glob("salary-*man.html"))[0]
        out = run_node(
            """await page.goto(cfg.url, {waitUntil: 'load'});
            await page.fill('[name="nontax"]', '0');
            await page.locator('[name="nontax"]').blur();
            await page.waitForTimeout(30);
            return page.$eval('[data-widget="salary-calc"]', r => ({inv: r.querySelector('[name="nontax"]').getAttribute('aria-invalid'),
              net: r.querySelector('[data-out="net"]').textContent}));""",
            {"url": self.base + sal},
        )
        self.assertIsNone(out["inv"])
        self.assertRegex(out["net"], r"^[0-9,]+원$")

    def test_f11_optional_price_keeps_area_conversion(self) -> None:
        apt = BP + "apt/" + sorted(p.name for p in (self.dist / "apt").glob("*.html") if p.name != "index.html")[0]
        out = run_node(
            """await page.goto(cfg.url, {waitUntil: 'load'});
            const r = '[data-widget="apt-pyeong-calc"]';
            await page.fill(r + ' [name="price_eok"]', '');
            await page.fill(r + ' [name="area_m2"]', '59');
            await page.locator(r + ' [name="price_eok"]').focus();
            await page.locator(r + ' [name="price_eok"]').blur();
            await page.waitForTimeout(30);
            return page.$eval(r, x => ({pyeong: x.querySelector('[data-out="pyeong"]').textContent,
              inv: x.querySelector('[name="price_eok"]').getAttribute('aria-invalid'),
              monthly: x.querySelector('[data-out="monthly"]').textContent}));""",
            {"url": self.base + apt},
        )
        self.assertEqual(out["pyeong"], "17.8평")  # 59 / 3.3058
        self.assertIsNone(out["inv"])
        self.assertEqual(out["monthly"], "\u2014")

    def _peek(self, width: int, reduce: bool = False) -> dict:
        return run_node(
            """const ctx = await browser.newContext({viewport: {width: cfg.width, height: 844}, deviceScaleFactor: 1,
                 reducedMotion: cfg.reduce ? 'reduce' : 'no-preference'});
            const p = await ctx.newPage();
            await p.goto(cfg.url, {waitUntil: 'load'});
            await p.evaluate(() => { window.__shift = 0; new PerformanceObserver(l => l.getEntries().forEach(e => {
              if (!e.hadRecentInput) window.__shift += e.value; })).observe({type: 'layout-shift', buffered: false}); });
            const before = await p.evaluate(() => document.querySelector('.metric-box.highlight .metric-value').getBoundingClientRect().top);
            await p.click('[data-widget="loan-calc"] [name="principal"]');
            await p.fill('[data-widget="loan-calc"] [name="principal"]', '');
            await p.type('[data-widget="loan-calc"] [name="principal"]', '25000');
            await p.waitForTimeout(100);
            const shown = await p.evaluate(() => {
              const b = document.querySelector('.result-peek'); if (!b) return null;
              const r = b.getBoundingClientRect(), cs = getComputedStyle(b);
              return {hidden: b.hidden, display: cs.display, top: r.top, bottom: r.bottom, h: r.height,
                value: b.querySelector('.result-peek__value').textContent,
                main: document.querySelector('[data-widget="loan-calc"] .metric-box.highlight .metric-value').textContent,
                ariaHidden: b.getAttribute('aria-hidden'), tab: b.tabIndex};
            });
            let tapped = null;
            if (shown && !shown.hidden && shown.display !== 'none') {
              await p.click('.result-peek');
              const y0 = await p.evaluate(() => window.scrollY);
              await p.waitForTimeout(cfg.reduce ? 0 : 900);
              tapped = await p.evaluate(y0 => { const v = document.querySelector('.metric-box.highlight .metric-value').getBoundingClientRect();
                return {y0, top: v.top, bottom: v.bottom, hidden: document.querySelector('.result-peek').hidden}; }, y0);
            }
            const shift = await p.evaluate(() => window.__shift);
            await ctx.close();
            return {before, shown, tapped, shift};""",
            {"url": self.base + self.loan, "width": width, "reduce": reduce},
        )

    def test_f04_result_peek_on_mobile(self) -> None:
        out = self._peek(390)
        self.assertGreater(out["before"], 844 - 100, "premise: the result starts under the fold at 390")
        s = out["shown"]
        self.assertFalse(s["hidden"])
        self.assertEqual(s["display"], "flex")
        self.assertEqual(s["top"], 0)
        self.assertGreaterEqual(s["h"], 44)
        self.assertLessEqual(s["bottom"], 844 - 100)  # never over the 100px anchor-ad stub
        self.assertEqual(s["value"], s["main"])
        self.assertRegex(s["value"], r"^[0-9,]+원$")
        self.assertEqual((s["ariaHidden"], s["tab"]), ("true", -1))
        t = out["tapped"]
        self.assertTrue(t["hidden"])
        self.assertGreaterEqual(t["top"], 0)
        self.assertLessEqual(t["bottom"], 844 - 100)
        self.assertEqual(out["shift"], 0)

    def test_f04_reduced_motion_jumps_without_smooth_scroll(self) -> None:
        out = self._peek(390, reduce=True)
        t = out["tapped"]
        self.assertIsNotNone(t)
        # no animation frames needed: the result is in view right after the tap
        self.assertGreaterEqual(t["top"], 0)
        self.assertLessEqual(t["bottom"], 844 - 100)

    def test_f04_no_peek_on_desktop(self) -> None:
        out = self._peek(1280)
        self.assertTrue(out["shown"] is None or out["shown"]["hidden"] or out["shown"]["display"] == "none")

    def test_n03_home_search_finds_hub_services(self) -> None:
        out = run_node(
            """await page.route('**/assets/ds/hub-search-index.json', r => r.fulfill({status: 200,
                 contentType: 'application/json', body: cfg.hub}));
            await page.goto(cfg.url, {waitUntil: 'load'});
            const res = {};
            for (const q of ['숏폼', '영상 제작', '문의']) {
              const s = page.locator('.ygg-search__input').first();
              await s.click(); await s.fill(''); await s.type(q);
              await page.waitForSelector('[role=option]', {timeout: 5000});
              await page.waitForTimeout(100);
              res[q] = await page.$$eval('[role=group]', gs => gs.map(g => [g.getAttribute('aria-label'),
                [...g.querySelectorAll('[role=option]')].map(o => [o.textContent.trim(), o.getAttribute('data-url')])]));
            }
            return res;""",
            {"url": self.base + BP, "hub": _hub_index_json()},
        )
        for q, groups in out.items():
            svc = [opts for label, opts in groups if label == "다른 서비스"]
            self.assertTrue(svc, q)
            self.assertIn("/shortform-agency/", [u for _, u in svc[0]], q)


if __name__ == "__main__":
    unittest.main()
