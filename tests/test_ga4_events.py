"""R-13 / P-21: GA4 only with GA4_MEASUREMENT_ID; event names and params via dataLayer/gtag.

Also checks P-21 ``?v=`` = first 10 hex of each shipped file's own sha256.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
import tempfile
import unittest
from pathlib import Path

from pseo_engine import layout
from tests._browser import built_site, node_playwright_ok, run_node
from tests._support import make_cfg

DEPOSIT = "/pseo-revenue-autopilot/deposit/deposit-5000man-12m.html"
HOME = "/pseo-revenue-autopilot/"


class TestGa4Head(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, cls.base = built_site()

    def test_no_id_no_gtag(self) -> None:
        for path in self.dist.rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("googletagmanager.com", text, path)
            self.assertNotIn("gtag('config'", text, path)

    def test_with_id_async_before_head_end_and_consent_denied(self) -> None:
        cfg = dataclasses.replace(make_cfg(Path(tempfile.gettempdir())), ga4_measurement_id="G-TEST12345")
        page = layout.render_page(
            cfg, title="예금 이자 계산기", description="d", canonical_url=f"{cfg.site_url}/deposit/x.html",
            body_html="<h1>예금</h1>", json_ld_objects=[],
        )
        head = page.split("</head>", 1)[0]
        self.assertIn('<script async src="https://www.googletagmanager.com/gtag/js?id=G-TEST12345"></script>', head)
        self.assertTrue(head.rstrip().endswith("</script>"))
        self.assertIn("analytics_storage:'denied'", head)
        self.assertIn("'EEA'", head)


class TestAssetVersion(unittest.TestCase):
    def test_v_is_own_file_sha256_10(self) -> None:
        dist, _ = built_site()
        want = {
            "style.css": hashlib.sha256((dist / "assets" / "style.css").read_bytes()).hexdigest()[:10],
            "app.js": hashlib.sha256((dist / "assets" / "app.js").read_bytes()).hexdigest()[:10],
            "ds/search.js": hashlib.sha256((dist / "assets" / "ds" / "search.js").read_bytes()).hexdigest()[:10],
        }
        self.assertEqual(len(set(want.values())), 3)
        seen: dict[str, set[str]] = {k: set() for k in want}
        for path in [dist / "index.html", dist / "deposit" / "deposit-5000man-12m.html",
                     dist / "category" / "savings" / "index.html"]:
            text = path.read_text(encoding="utf-8")
            for name in want:
                for v in re.findall(r"assets/" + re.escape(name) + r"\?v=([0-9a-f]+)", text):
                    seen[name].add(v)
        for name, v in want.items():
            self.assertEqual(seen[name], {v}, name)


@unittest.skipUnless(node_playwright_ok(), "node playwright not available")
class TestGa4Events(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, cls.base = built_site()

    PRE = """
    const reqs = [];
    page.on('request', r => { if (/googletagmanager|google-analytics/.test(r.url())) reqs.push(r.url()); });
    await page.addInitScript(() => { window.__ev = []; window.gtag = function () { window.__ev.push(Array.from(arguments)); }; });
    """

    def test_calc_aff_nav_events(self) -> None:
        out = run_node(self.PRE + """
            await page.goto(cfg.url, {waitUntil: 'load'});
            await page.fill('[data-widget="deposit-calc"] [name="principal"]', '20000000');
            await page.waitForTimeout(900);
            await page.evaluate(() => document.addEventListener('click', e => e.preventDefault()));
            const aff = await page.$('.aff-box a');
            if (aff) await aff.click();
            await page.click('.ygg-nav a');
            const ev = await page.evaluate(() => window.__ev);
            return {ev, reqs, aff: !!aff};
        """, {"url": self.base + DEPOSIT})
        names = [e[1] for e in out["ev"] if e[0] == "event"]
        self.assertEqual(out["reqs"], [])  # no GA4 ID -> no gtag request
        self.assertEqual(names.count("calc_complete"), 1, names)
        calc = next(e[2] for e in out["ev"] if e[1] == "calc_complete")
        self.assertEqual(calc["calc_id"], "deposit-calc")
        self.assertIn("category", calc)
        nav = next(e[2] for e in out["ev"] if e[1] == "nav_click")
        self.assertEqual(set(nav), {"label", "area"})
        if out["aff"]:
            aff = next(e[2] for e in out["ev"] if e[1] == "aff_click")
            self.assertEqual(set(aff), {"placement", "category", "page_type"})

    def test_search_and_card_events(self) -> None:
        out = run_node(self.PRE + """
            await page.goto(cfg.url, {waitUntil: 'load'});
            const q = await page.$('[data-ygg-search] input');
            await q.click();
            await page.keyboard.type('적금');
            await page.waitForTimeout(1200);
            await q.fill('');
            await page.keyboard.type('zzqx 1234567');
            await page.waitForTimeout(1200);
            await page.evaluate(() => document.addEventListener('click', e => e.preventDefault()));
            await page.click('a[data-card]');
            return {ev: await page.evaluate(() => window.__ev), reqs};
        """, {"url": self.base + HOME})
        ev = [e for e in out["ev"] if e[0] == "event"]
        self.assertEqual(out["reqs"], [])
        searches = [e[2] for e in ev if e[1] == "search"]
        self.assertGreaterEqual(len(searches), 2, ev)
        self.assertGreater(searches[0]["results"], 0)
        self.assertEqual(searches[0]["q_len"], 2)
        nores = [e[2] for e in ev if e[1] == "search_no_result"]
        self.assertEqual(len(nores), 1, ev)
        self.assertNotRegex(nores[0]["q"], r"[0-9]")  # digits masked
        self.assertLessEqual(len(nores[0]["q"]), 30)
        self.assertTrue(any(e[1] == "card_click" and e[2].get("slug") for e in ev), ev)


if __name__ == "__main__":
    unittest.main()
