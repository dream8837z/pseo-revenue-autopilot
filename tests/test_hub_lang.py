"""P-09/P-16 (D9): KO category hubs list Korean pages only; card text is never cut mid-phrase;
EN pages carry no lang="ko" and no example.com anywhere (P-15)."""

from __future__ import annotations

import re
import unittest

from pseo_engine.hubs import _phrase
from tests._browser import built_site

_LANG_RE = re.compile(r'<html lang="([a-z-]+)"')


class TestHubLang(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist, _ = built_site()

    def test_ko_hubs_link_no_english_pages(self) -> None:
        base = "/pseo-revenue-autopilot/"
        for hub in sorted((self.dist / "category").glob("*/index.html")):
            main = hub.read_text(encoding="utf-8").split("<main", 1)[1].split("</main>", 1)[0]
            for href in re.findall(r'href="([^"]+\.html)"', main):
                if not href.startswith(base):
                    continue
                target = self.dist / href[len(base):]
                if target.exists():
                    lang = _LANG_RE.search(target.read_text(encoding="utf-8")).group(1)
                    self.assertEqual(lang, "ko", f"{hub.parent.name} -> {href}")

    def test_card_desc_whole_phrases(self) -> None:
        self.assertEqual(_phrase("짧은 제목 | 핀툴랩", 40), "짧은 제목")
        long = "BMI & TDEE Calorie Calculator for 178cm 52kg · Healthy Weight Range"
        self.assertEqual(_phrase(long, 50), "BMI & TDEE Calorie Calculator for 178cm 52kg")
        self.assertEqual(_phrase("A" * 60, 40), "A" * 60)  # no separator -> keep whole

    def test_en_pages_no_lang_ko_and_no_example_com(self) -> None:
        for d in ("en", "en-pro", "en-tools"):
            for p in (self.dist / d).glob("*.html"):
                self.assertNotIn('lang="ko"', p.read_text(encoding="utf-8"), p)
        for p in self.dist.rglob("*"):
            if p.is_file() and p.suffix in {".html", ".xml", ".txt", ".json"}:
                self.assertNotIn("example.com", p.read_text(encoding="utf-8", errors="ignore"), p)


if __name__ == "__main__":
    unittest.main()
