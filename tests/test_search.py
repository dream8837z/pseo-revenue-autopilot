"""Plan 3.5 search combobox on the calculator home (search.js is the byte-identical WS-1 copy)."""

from __future__ import annotations

import hashlib
import unittest
from pathlib import Path

from tests._browser import built_site, node_playwright_ok, run_node

HUB_SEARCH = Path("/home/user/dream8837z.github.io/assets/ds/search.js")


@unittest.skipUnless(node_playwright_ok(), "node playwright not available")
class TestSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, cls.base = built_site()

    def test_copy_is_byte_identical(self) -> None:
        mine = (self.dist / "assets" / "ds" / "search.js").read_bytes()
        if HUB_SEARCH.exists():
            self.assertEqual(hashlib.sha256(mine).hexdigest(), hashlib.sha256(HUB_SEARCH.read_bytes()).hexdigest())

    def test_combobox(self) -> None:
        out = run_node(
            """const reqs = [];
            page.on('request', r => reqs.push(r.url()));
            await page.goto(cfg.url, {waitUntil: 'load'});
            const firstLoad = reqs.filter(u => u.includes('search-index')).length;
            const inp = page.locator('.ygg-search__input').first();
            const aria = await inp.evaluate(e => ({role: e.getAttribute('role'), exp: e.getAttribute('aria-expanded'),
              ctl: e.getAttribute('aria-controls'), ac: e.getAttribute('aria-autocomplete'),
              fs: parseFloat(getComputedStyle(e).fontSize)}));
            await inp.click();
            await inp.type('연봉');
            await page.waitForSelector('[role=option]', {timeout: 5000});
            const opts = await page.$$eval('[role=option]', os => os.map(o => [o.textContent.trim(), o.getBoundingClientRect().height]));
            await page.keyboard.press('ArrowDown');
            const active = await inp.evaluate(e => e.getAttribute('aria-activedescendant'));
            await page.keyboard.press('Escape');
            const afterEsc1 = await inp.evaluate(e => [e.value, e.getAttribute('aria-expanded')]);
            await page.keyboard.press('Escape');
            const afterEsc2 = await inp.evaluate(e => e.value);
            await inp.type('ㅇㅂ');
            await page.waitForSelector('[role=option]', {timeout: 5000});
            const cho = await page.$$eval('[role=option]', os => os.length);
            return {firstLoad, aria, opts, active, afterEsc1, afterEsc2, cho,
              lazy: reqs.filter(u => u.includes('search-index')).length};""",
            {"url": self.base + "/pseo-revenue-autopilot/"},
        )
        self.assertEqual(out["firstLoad"], 0)
        self.assertEqual(out["aria"]["role"], "combobox")
        self.assertEqual(out["aria"]["ac"], "list")
        self.assertTrue(out["aria"]["ctl"])
        self.assertGreaterEqual(out["aria"]["fs"], 16)
        self.assertGreaterEqual(out["lazy"], 1)
        self.assertTrue(any("연봉" in t for t, _ in out["opts"]))
        self.assertTrue(all(h >= 44 for _, h in out["opts"]))
        self.assertTrue(out["active"])
        self.assertEqual(out["afterEsc1"], ["연봉", "false"])
        self.assertEqual(out["afterEsc2"], "")
        self.assertGreaterEqual(out["cho"], 1)


if __name__ == "__main__":
    unittest.main()
