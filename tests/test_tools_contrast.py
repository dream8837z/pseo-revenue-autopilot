"""Final committee round fixes: B1 (tools pages contrast, no inline style), N-04 (status role), footer
disclosure wording (plan 4.4), N-01 (invalid loan input shows '—'), N-02 (period hint wording)."""

from __future__ import annotations

import re
import unittest

from pseo_engine import layout
from pseo_engine.web_tools import _tool_specs
from tests._browser import built_site, node_playwright_ok, run_node

BP = "/pseo-revenue-autopilot/"
# third-party ad units (inserted after the body sanitizer) are the only markup allowed a style attribute
AD_INS_RE = re.compile(r'<ins class="(?:adsbygoogle|kakao_ad_area)"[^>]*>')
STYLE_ATTR_RE = re.compile(r"<[a-zA-Z][^>]*\sstyle\s*=", re.S)


class TestNoInlineStyle(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, _base = built_site()

    def test_tool_specs_have_no_inline_style(self) -> None:
        for s in _tool_specs():
            for html in (s.ui_html_kr, s.ui_html_en):
                self.assertNotIn("style=", html, s.slug)

    def test_dist_html_has_no_style_attribute(self) -> None:
        pages = sorted(self.dist.rglob("*.html"))
        self.assertGreater(len(pages), 100)
        bad = []
        for p in pages:
            text = AD_INS_RE.sub("", p.read_text(encoding="utf-8"))
            if STYLE_ATTR_RE.search(text):
                bad.append(str(p.relative_to(self.dist)))
        self.assertEqual(bad, [])

    def test_sanitizer_keeps_no_partial_style(self) -> None:
        body = ('<div style="display:none;background:#2563eb;height:44px"><pre style="background:#0f172a;color:#e2e8f0">'
                '</pre><a style="height:3px">x</a></div>')
        out = layout.transform_body(body, lang="ko")
        self.assertNotIn("style", out)

    def test_status_lines_are_polite_live_regions(self) -> None:
        for d in ("tools", "en-tools"):
            for p in sorted((self.dist / d).glob("*.html")):
                text = p.read_text(encoding="utf-8")
                for tag in re.findall(r'<p[^>]*data-out="status"[^>]*>', text):
                    self.assertIn('role="status"', tag, p)
                    self.assertIn('aria-live="polite"', tag, p)

    def test_download_links_start_hidden_without_style(self) -> None:
        for d in ("tools", "en-tools"):
            cand = [p for p in (self.dist / d).glob("*.html") if 'data-out="download"' in p.read_text(encoding="utf-8")]
            self.assertEqual(len(cand), 2, d)
            for p in cand:
                tag = re.search(r'<a[^>]*data-out="download"[^>]*>', p.read_text(encoding="utf-8")).group(0)
                self.assertIn(" hidden", tag, p)

    def test_footer_disclosure_link_is_plan_wording(self) -> None:
        home = (self.dist / "index.html").read_text(encoding="utf-8")
        foot = re.search(r'<footer class="ygg-footer" lang="ko">.*?</footer>', home, re.S).group(0)
        self.assertIn(
            '일부 링크는 제휴 링크이며 수수료를 받을 수 있습니다. <a class="inline" href="/about.html#affiliate">자세히 보기</a>',
            foot,
        )
        self.assertNotIn("제휴 링크 정책", foot)
        n = 0
        for p in self.dist.rglob("*.html"):
            text = p.read_text(encoding="utf-8")
            if 'class="ygg-footer" lang="ko"' in text:
                n += 1
                self.assertIn('href="/about.html#affiliate">자세히 보기</a>', text, p)
        self.assertGreater(n, 100)

    def test_n02_month_period_hint(self) -> None:
        loans = sorted((self.dist / "loan").glob("*.html"))
        self.assertTrue(loans)
        for p in loans:
            m = re.search(r'data-kind="period" data-unit="month"[^>]*><p class="hint" id="[^"]+">([^<]*)</p>',
                          p.read_text(encoding="utf-8"))
            self.assertIsNotNone(m, p)
            self.assertEqual(m.group(1), "개월 수 또는 30년처럼 입력", p)

    def test_unit_hint_unchanged_for_english_and_year_fields(self) -> None:
        body = ('<section class="card" data-widget="x"><div class="field"><label>Term (Months)</label>'
                '<input type="number" name="months" value="12" min="1" max="60"></div></section>')
        self.assertIn(">Unit: Months</p>", layout.transform_body(body, lang="en"))


_CONTRAST_JS = r"""
function lum(c) {
  const m = c.match(/rgba?\(([^)]+)\)/); const v = m[1].split(',').map(Number);
  const f = x => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); };
  return [0.2126 * f(v[0]) + 0.7152 * f(v[1]) + 0.0722 * f(v[2]), v.length > 3 ? v[3] : 1];
}
function bgOf(el) {
  for (let e = el; e; e = e.parentElement) {
    const b = getComputedStyle(e).backgroundColor;
    if (lum(b)[1] > 0.99) return b;
  }
  return 'rgb(255,255,255)';
}
window.__ratio = (sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const fg = getComputedStyle(el).color, bg = bgOf(el);
  const a = lum(fg)[0], b = lum(bg)[0];
  return { ratio: Math.round(((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)) * 100) / 100, fg, bg };
};
"""


@unittest.skipUnless(node_playwright_ok(), "node playwright not available")
class TestToolsContrastBrowser(unittest.TestCase):
    """390px, light and dark: every text on the tools pages that the committee measured is >= 4.5:1."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, cls.base = built_site()

    def measure(self, path: str, prep: str, sels: list[str]) -> dict:
        return run_node(
            f"""const out = {{}};
            for (const scheme of ['light', 'dark']) {{
              await page.emulateMedia({{ colorScheme: scheme }});
              await page.goto(cfg.url, {{ waitUntil: 'load' }});
              {prep}
              await page.addScriptTag({{ content: cfg.js }});
              out[scheme] = {{}};
              for (const s of cfg.sels) out[scheme][s] = await page.evaluate(s => window.__ratio(s), s);
            }}
            return out;""",
            {"url": self.base + path, "js": _CONTRAST_JS, "sels": sels},
        )

    def check(self, out: dict) -> None:
        for scheme, rows in out.items():
            for sel, r in rows.items():
                self.assertIsNotNone(r, f"{scheme} {sel}")
                self.assertGreaterEqual(r["ratio"], 4.5, f"{scheme} {sel} {r}")

    def test_json_formatter(self) -> None:
        root = '[data-widget="tool-json"]'
        out = self.measure(BP + "tools/json-formatter.html", f"await page.click('{root} [data-action=\"format\"]');",
                           [f'{root} [name="output"]', f'{root} [name="input"]', f'{root} [data-out="status"]',
                            f'{root} [data-action="format"]', f'{root} [data-action="minify"]', f'{root} [data-action="copy"]'])
        self.check(out)

    def test_text_diff(self) -> None:
        root = '[data-widget="tool-diff"]'
        out = self.measure(BP + "tools/text-diff.html", f"await page.click('{root} [data-action=\"compare\"]');",
                           [f'{root} [data-out="diff"]', f'{root} [data-action="compare"]'])
        self.check(out)

    def test_password_generator_buttons(self) -> None:
        root = '[data-widget="tool-password"]'
        page = next(p for p in (self.dist / "tools").glob("*.html") if 'data-widget="tool-password"' in p.read_text(encoding="utf-8"))
        out = self.measure(BP + "tools/" + page.name, "",
                           [f'{root} [data-action="generate"]', f'{root} [data-action="copy"]'])
        self.check(out)


@unittest.skipUnless(node_playwright_ok(), "node playwright not available")
class TestLoanInvalidShowsDash(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, cls.base = built_site()
        cls.loan = BP + "loan/" + sorted(p.name for p in (cls.dist / "loan").glob("*.html"))[0]

    def test_n01(self) -> None:
        out = run_node(
            """await page.goto(cfg.url, {waitUntil: 'load'});
            const sel = '[data-widget="loan-calc"] [name="months"]';
            const res = () => page.$$eval('[data-widget="loan-calc"] [data-out]', els => els.map(e => e.textContent));
            const r = {};
            for (const [k, v] of [['ok', '360'], ['high', '600'], ['bad', '3x0'], ['empty', ''], ['back', '240']]) {
              await page.fill(sel, v); await page.waitForTimeout(60); r[k] = await res();
            }
            return r;""",
            {"url": self.base + self.loan},
        )
        for k in ("high", "bad", "empty"):
            self.assertEqual(set(out[k]), {"—"}, k)
        for k in ("ok", "back"):
            self.assertNotIn("—", out[k], k)
            self.assertTrue(all(re.search(r"\d", v) for v in out[k]), out[k])


if __name__ == "__main__":
    unittest.main()
