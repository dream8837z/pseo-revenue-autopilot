"""V11 / plan 3.6: computed styles of shared selectors match the WS-1 reference gallery (hub accent = pseo accent)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests._browser import built_site, node_playwright_ok, run_node

REF = Path(__file__).resolve().parent / "fixtures" / "reference_styles.json"
PROPS = ("padding", "font-size", "font-weight", "border-radius", "height", "background-color", "color")
# selector -> page where it renders
PAGES = {
    ".ygg-header": "deposit/deposit-5000man-12m.html",
    ".ygg-nav a": "deposit/deposit-5000man-12m.html",
    ".ygg-breadcrumb": "deposit/deposit-5000man-12m.html",
    ".chip": "deposit/deposit-5000man-12m.html",
    ".field input": "deposit/deposit-5000man-12m.html",
    ".field .hint": "deposit/deposit-5000man-12m.html",
    ".btn-secondary": "deposit/deposit-5000man-12m.html",
    ".aff-box": "deposit/deposit-5000man-12m.html",
    ".aff-title": "deposit/deposit-5000man-12m.html",
    ".ygg-footer": "deposit/deposit-5000man-12m.html",
    ".card": "",
    ".card__title": "",
    ".card__desc": "",
    ".ygg-search__input": "",
}
# height of a block depends on its content, not the component spec
SKIP = {(".ygg-breadcrumb", "height"), (".aff-box", "height"), (".ygg-footer", "height"), (".card", "height"),
        (".card__title", "height"), (".card__desc", "height"), (".aff-title", "height"), (".field .hint", "height"),
        (".ygg-header", "padding"),
        (".card", "padding")}  # reference measures the first card, a --service/--featured variant (20/24); --tool is 16


@unittest.skipUnless(node_playwright_ok() and REF.exists(), "node playwright or reference styles missing")
class TestDsParity(unittest.TestCase):
    def test_parity(self) -> None:
        _, base = built_site()
        ref = json.loads(REF.read_text(encoding="utf-8"))["hub"]
        pages = sorted(set(PAGES.values()))
        out = run_node(
            """const res = {};
            for (const [p, sels] of cfg.pages) {
              await page.goto(cfg.base + '/pseo-revenue-autopilot/' + p, {waitUntil: 'load'});
              for (const s of sels) {
                res[s] = await page.evaluate(([s, props]) => { const e = document.querySelector(s); if (!e) return null;
                  const cs = getComputedStyle(e); const o = {}; for (const k of props) o[k] = cs.getPropertyValue(k); return o; }, [s, cfg.props]);
              }
            }
            return res;""",
            {"base": base, "props": list(PROPS),
             "pages": [[p, [s for s, q in PAGES.items() if q == p]] for p in pages]},
        )
        diffs = []
        for sel in PAGES:
            got = out.get(sel)
            self.assertIsNotNone(got, sel)
            for prop in PROPS:
                if (sel, prop) in SKIP or prop not in ref.get(sel, {}):
                    continue
                if got[prop] != ref[sel][prop]:
                    diffs.append(f"{sel} {prop}: {got[prop]} != {ref[sel][prop]}")
        self.assertEqual(diffs, [])


if __name__ == "__main__":
    unittest.main()
