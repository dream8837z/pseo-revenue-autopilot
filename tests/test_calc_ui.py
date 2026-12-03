"""P-08: .calc fields and chips (plan 3.3) in a real browser (node Playwright)."""

from __future__ import annotations

import unittest

from tests._browser import built_site, node_playwright_ok, run_node

DEPOSIT = "/pseo-revenue-autopilot/deposit/deposit-5000man-12m.html"


@unittest.skipUnless(node_playwright_ok(), "node playwright not available")
class TestCalcUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, cls.base = built_site()

    def run_page(self, script: str) -> dict:
        return run_node(f"await page.goto(cfg.url, {{waitUntil: 'load'}});\n{script}", {"url": self.base + DEPOSIT})

    def test_attributes(self) -> None:
        out = self.run_page(
            """const q = n => document.querySelector(`[data-widget="deposit-calc"] [name="${n}"]`);
            return await page.evaluate(() => {
              const q = n => document.querySelector(`[data-widget="deposit-calc"] [name="${n}"]`);
              const p = q('principal'), r = q('rate');
              const lab = document.querySelector(`label[for="${p.id}"]`);
              return {pm: p.inputMode, rm: r.inputMode, type: p.type, ekh: p.getAttribute('enterkeyhint'),
                ac: p.getAttribute('autocomplete'), fs: parseFloat(getComputedStyle(p).fontSize),
                h: p.getBoundingClientRect().height, label: !!lab,
                main: parseFloat(getComputedStyle(document.querySelector('.metric-box.highlight .metric-value')).fontSize)};
            });"""
        )
        self.assertEqual(out["pm"], "numeric")
        self.assertEqual(out["rm"], "decimal")
        self.assertEqual(out["type"], "text")
        self.assertEqual(out["ekh"], "done")
        self.assertEqual(out["ac"], "off")
        self.assertGreaterEqual(out["fs"], 16)
        self.assertEqual(out["h"], 48)
        self.assertTrue(out["label"])
        self.assertEqual(out["main"], 22)

    def test_empty_hint_then_error_on_blur(self) -> None:
        out = self.run_page(
            """const sel = '[data-widget="deposit-calc"] [name="principal"]';
            await page.fill(sel, '');
            const before = await page.$eval(sel, e => e.getAttribute('aria-invalid'));
            await page.focus('[data-widget="deposit-calc"] [name="months"]');
            const after = await page.$eval(sel, e => [e.getAttribute('aria-invalid'), e.getAttribute('aria-describedby'),
              (document.getElementById(e.id + '-err') || {}).textContent || '']);
            await page.fill(sel, '1000');
            const fixed = await page.$eval(sel, e => e.getAttribute('aria-invalid'));
            return {before, after, fixed};"""
        )
        self.assertIsNone(out["before"])
        self.assertEqual(out["after"][0], "true")
        self.assertIn("-err", out["after"][1])
        self.assertTrue(out["after"][2])
        self.assertIsNone(out["fixed"])

    def test_caret_paste_enter(self) -> None:
        out = self.run_page(
            """const sel = '[data-widget="deposit-calc"] [name="principal"]';
            const el = await page.$(sel);
            await el.fill('50000');
            await el.evaluate(e => e.setSelectionRange(0, 0));
            await page.keyboard.type('1234');
            const caret = await el.evaluate(e => [HTMLInputElement.prototype.__lookupGetter__('value').call(e), e.selectionStart]);
            const paste = async (sel2, text) => { await page.$eval(sel2, (e, t) => {
                e.focus(); const dt = new DataTransfer(); dt.setData('text', t);
                e.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true})); }, text);
              return page.$eval(sel2, e => e.value); };
            const won = await paste(sel, '1,000원 ');
            const eok = await paste(sel, '1억 5천');
            const pct = await paste('[data-widget="deposit-calc"] [name="rate"]', '3.5%');
            const url0 = page.url();
            await page.focus(sel); await page.keyboard.press('Enter');
            return {caret, won, eok, pct, moved: page.url() !== url0};"""
        )
        self.assertEqual(out["caret"][0], "123,450,000")
        self.assertEqual(out["caret"][1], 5)  # caret stays right after the typed '1234' (one comma in between)
        self.assertEqual(out["won"], "1000")
        self.assertEqual(out["eok"], "150000000")
        self.assertEqual(out["pct"], "3.5")
        self.assertFalse(out["moved"])

    def test_live_region_once_and_chip_focus(self) -> None:
        out = self.run_page(
            """const sel = '[data-widget="deposit-calc"] [name="principal"]';
            const live = '[data-widget="deposit-calc"] [aria-live="polite"]';
            let changes = 0;
            await page.$eval(live, e => { window.__n = 0; new MutationObserver(() => window.__n++).observe(e, {childList: true, characterData: true, subtree: true}); });
            await page.focus(sel);
            for (const ch of '123456') { await page.keyboard.type(ch); await page.waitForTimeout(50); }
            await page.waitForTimeout(900);
            changes = await page.evaluate(() => window.__n);
            await page.click('[data-widget="deposit-calc"] .chip');
            const chip = await page.evaluate(() => ({active: document.activeElement.name,
              pressed: document.querySelector('.chip').hasAttribute('aria-pressed')}));
            return {changes, chip};"""
        )
        self.assertEqual(out["changes"], 1)
        self.assertEqual(out["chip"]["active"], "principal")
        self.assertFalse(out["chip"]["pressed"])

    def test_small_tables_do_not_scroll(self) -> None:
        out = self.run_page(
            """return await page.evaluate(() => [...document.querySelectorAll('.table-wrap')].map(w => {
              const cols = w.querySelector('tr') ? w.querySelector('tr').children.length : 0;
              return [cols, w.scrollWidth <= w.clientWidth]; }));"""
        )
        small = [ok for cols, ok in out if cols <= 3]
        self.assertTrue(small)
        self.assertTrue(all(small), out)


    def test_result_render_batched_per_frame(self) -> None:
        """P-08: five synchronous inputs -> one requestAnimationFrame render with the last value."""
        out = self.run_page(
            """const sel = '[data-widget="deposit-calc"] [name="principal"]';
            await page.waitForTimeout(100);
            return await page.evaluate(async (sel) => {
              const el = document.querySelector(sel);
              const outEl = document.querySelector('[data-widget="deposit-calc"] [data-out="maturity"]');
              const f0 = window.__yggCalcFrames;
              const seen = [];
              for (const v of ['1000000', '2000000', '3000000', '4000000', '10000000']) {
                el.value = v; el.dispatchEvent(new Event('input', {bubbles: true}));
                seen.push(outEl.textContent);
              }
              const sync = seen.every(t => t === seen[0]);
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              return {frames: window.__yggCalcFrames - f0, sync, before: seen[0], after: outEl.textContent};
            }, sel);"""
        )
        self.assertEqual(out["frames"], 1, out)
        self.assertTrue(out["sync"], out)  # nothing rendered synchronously inside the burst
        self.assertNotEqual(out["after"], out["before"])
        self.assertTrue(out["after"].startswith("10,"), out)


if __name__ == "__main__":
    unittest.main()
