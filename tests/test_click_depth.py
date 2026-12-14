"""R-18 / L-16 (P-10): click depth from the calculator home, inbound links, '다음에 계산해 볼 것' links."""

from __future__ import annotations

import collections
import posixpath
import re
import tempfile
import unittest
from pathlib import Path

from pseo_engine import layout, taxonomy
from tests._support import build_live_site

ROBOTS = re.compile(r'<meta name="robots" content="([^"]+)"')
CANON = re.compile(r'<link rel="canonical" href="([^"]+)"')
HREF = re.compile(r'href="([^"#?]+)')
NEXT = re.compile(r'<section class="next-calc".*?</section>', re.S)
# Legal copies whose live versions are the hub's /privacy.html and /about.html#disclaimer (footer links go
# there). They are noindex,follow with a self canonical (index_policy.SUPERSEDED_ROOT), so no exception here.
SUPERSEDED = ("privacy.html", "disclaimer.html")


class TestClickDepth(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cfg = build_live_site(Path(cls._tmp.name))
        cls.dist = cfg.dist_dir
        cls.bp = layout.base_path(cfg.site_url) + "/"
        base = cfg.site_url.rstrip("/") + "/"
        cls.pages: dict[str, dict] = {}
        for p in cls.dist.rglob("*.html"):
            rel = p.relative_to(cls.dist).as_posix()
            text = p.read_text(encoding="utf-8")
            robots = (ROBOTS.search(text) or [None, ""])[1]
            canon = (CANON.search(text) or [None, ""])[1]
            target = canon[len(base):] if canon.startswith(base) else canon
            if target == "" or target.endswith("/"):
                target += "index.html"
            links = set()
            for u in HREF.findall(text):
                if u.startswith(cls.bp):
                    u = u[len(cls.bp):]
                elif u.startswith(("http", "/", "mailto:")):
                    continue
                else:
                    u = posixpath.normpath(posixpath.join(posixpath.dirname(rel), u)) + ("/" if u.endswith("/") else "")
                if u == "" or u.endswith("/"):
                    u += "index.html"
                links.add(u)
            links.discard(rel)
            cls.pages[rel] = {"index": "noindex" not in robots and target == rel, "links": links, "text": text}

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _index_pages(self) -> list[str]:
        return [r for r, p in self.pages.items() if p["index"]]

    def _depths(self, starts: list[str]) -> dict[str, int]:
        depth = {s: 0 for s in starts}
        queue = list(starts)
        while queue:
            cur = queue.pop(0)
            for nxt in self.pages[cur]["links"]:
                if nxt in self.pages and nxt not in depth:
                    depth[nxt] = depth[cur] + 1
                    queue.append(nxt)
        return depth

    def _english(self, rel: str) -> bool:
        return '<html lang="en"' in self.pages[rel]["text"]

    def test_home_reaches_every_index_page_in_two_clicks(self) -> None:
        # Korean index pages: <= 2 clicks from the calculator home (L-16)
        depth = self._depths(["index.html"])
        far = [r for r in self._index_pages() if not self._english(r) and depth.get(r, 99) > 2]
        self.assertEqual(far, [])

    def test_english_pages_reached_from_family_entries(self) -> None:
        # plan 5.1 / F-12: English pages are off the KO home; each is <= 2 clicks from an English family entry
        entries = [path for _pre, _l, path in layout.EN_FAMILIES if path in self.pages]
        depth = self._depths(entries)
        far = [r for r in self._index_pages() if self._english(r) and depth.get(r, 99) > 2]
        self.assertEqual(far, [])

    def test_inbound_links(self) -> None:
        inbound = collections.Counter(l for p in self.pages.values() for l in p["links"])
        weak = [(r, inbound[r]) for r in self._index_pages() if r != "index.html" and inbound[r] < 3]
        self.assertEqual(weak, [])

    def test_superseded_legal_pages_noindex_follow(self) -> None:
        for rel in SUPERSEDED:
            text = self.pages[rel]["text"]
            self.assertIn('<meta name="robots" content="noindex, follow">', text, rel)
            canon = (CANON.search(text) or [None, ""])[1]
            self.assertTrue(canon.endswith("/" + rel), (rel, canon))  # R-01: never noindex + foreign canonical

    def test_next_calc_cross_category(self) -> None:
        checked = 0
        for rel, p in self.pages.items():
            if not p["index"] or 'data-widget="' not in p["text"]:
                continue
            m = NEXT.search(p["text"])
            if not m:
                continue
            hrefs = [h[len(self.bp):] for h in re.findall(r'href="([^"]+)"', m.group(0))]
            self.assertTrue(3 <= len(hrefs) <= 6, (rel, hrefs))
            self.assertNotIn(rel, hrefs)
            if 'lang="en"' in p["text"][:200]:
                own = next((pre for pre, _l, _p in layout.EN_FAMILIES if rel.startswith(pre)), None)
                self.assertFalse(own and any(h.startswith(own) for h in hrefs), (rel, hrefs))
            else:
                cat = taxonomy.category_for_rel(rel)
                others = [h for h in hrefs if (taxonomy.category_for_rel(h) or {}).get("slug") != (cat or {}).get("slug")
                          and not h.startswith(f"category/{(cat or {}).get('slug')}/")]
                self.assertTrue(others, (rel, hrefs))
            checked += 1
        self.assertGreaterEqual(checked, 25)

    def test_home_lists_no_english_pages(self) -> None:
        # plan 5.1 / F-12: no '영문 계산기' section on the KO calculator home (the English URLs stay)
        home = self.pages["index.html"]["text"]
        self.assertNotIn('aria-labelledby="h-en"', home)
        self.assertNotIn("영문 계산기", home)
        english = [l for l in self.pages["index.html"]["links"] if l in self.pages and self._english(l)]
        self.assertEqual(english, [])
        for _pre, _label, path in layout.EN_FAMILIES:
            self.assertIn(path, self.pages)


if __name__ == "__main__":
    unittest.main()
