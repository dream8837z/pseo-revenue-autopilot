"""R-17: Naver/Daum ownership metas only when NAVER_SITE_VERIFICATION / DAUM_SITE_VERIFICATION are set.

noindex is the generic ``<meta name="robots">`` (Naver Yeti and Daum honour it), never a
bot-specific robots meta. No env -> no verification meta anywhere (plan 10 default).
"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from pseo_engine import index_policy, layout
from tests._support import build_live_site

NAVER = "naver-site-verification"
DAUM = "daum-site-verification"
BOT_ROBOTS = re.compile(r'<meta name="(?:googlebot|yeti|naverbot|daumoa|bingbot)"', re.I)


def _pages(dist: Path) -> list[tuple[str, str]]:
    out = []
    for p in sorted(dist.rglob("*.html")):
        text = p.read_text(encoding="utf-8")
        if "</head>" in text:  # skip head-less verification stubs (googleXXXX.html)
            out.append((p.relative_to(dist).as_posix(), text))
    return out


class TestVerificationUnit(unittest.TestCase):
    def test_absent_or_blank_env_renders_nothing(self) -> None:
        self.assertEqual(layout.site_verification_meta({}), "")
        self.assertEqual(layout.site_verification_meta({"NAVER_SITE_VERIFICATION": "  ", "DAUM_SITE_VERIFICATION": ""}), "")

    def test_each_env_independent_and_escaped(self) -> None:
        only_naver = layout.site_verification_meta({"NAVER_SITE_VERIFICATION": "abc123"})
        self.assertEqual(only_naver, f'<meta name="{NAVER}" content="abc123">')
        self.assertNotIn(DAUM, only_naver)
        both = layout.site_verification_meta({"NAVER_SITE_VERIFICATION": 'x"><script>', "DAUM_SITE_VERIFICATION": " d1 "})
        self.assertIn(f'<meta name="{NAVER}" content="x&quot;&gt;&lt;script&gt;">', both)
        self.assertIn(f'<meta name="{DAUM}" content="d1">', both)
        self.assertNotIn("<script>", both)

    def test_noindex_uses_generic_robots(self) -> None:
        page = '<html><head><meta name="robots" content="index, follow"><link rel="canonical" href="u"></head></html>'
        d = index_policy.PageDecision("a/b.html", "a", 0.7, "noindex")
        out = index_policy.apply_decision(page, d, "https://s.example.org/site/a/b.html", "https://s.example.org/site")
        self.assertIn('<meta name="robots" content="noindex, follow">', out)
        self.assertIsNone(BOT_ROBOTS.search(out))


class TestVerificationBuild(unittest.TestCase):
    def test_no_env_no_meta(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = build_live_site(Path(tmp), env={"NAVER_SITE_VERIFICATION": "", "DAUM_SITE_VERIFICATION": ""})
            pages = _pages(cfg.dist_dir)
            self.assertGreater(len(pages), 400)
            leaked = [rel for rel, text in pages if NAVER in text or DAUM in text]
            self.assertEqual(leaked, [])

    def test_env_set_every_page_once_in_head(self) -> None:
        env = {"NAVER_SITE_VERIFICATION": "naver-token-1", "DAUM_SITE_VERIFICATION": "daum-token-2"}
        with tempfile.TemporaryDirectory() as tmp:
            cfg = build_live_site(Path(tmp), env=env)
            bad = []
            for rel, text in _pages(cfg.dist_dir):
                head = text.split("</head>", 1)[0]
                if head.count(f'<meta name="{NAVER}" content="naver-token-1">') != 1 or \
                        head.count(f'<meta name="{DAUM}" content="daum-token-2">') != 1:
                    bad.append(rel)
                if BOT_ROBOTS.search(text):
                    bad.append(("bot-robots", rel))
                robots = re.findall(r'<meta name="robots" content="([^"]+)">', head)
                if len(robots) != 1:
                    bad.append(("robots", rel, robots))
            self.assertEqual(bad, [])
            # category hubs and the calculator home are included
            for rel in ("index.html", "category/loan/index.html"):
                self.assertIn(NAVER, (cfg.dist_dir / rel).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
