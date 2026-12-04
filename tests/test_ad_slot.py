"""R-08 / P-13: one .ad-slot below the result, no empty <ins>, no dashed placeholder."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest import mock

from pseo_engine import layout
from tests._browser import built_site
from tests._support import make_cfg

BODY = (
    '<nav class="breadcrumb"><a href="../index.html">홈</a> › 예금</nav><h1>정기예금 이자 계산기</h1>'
    '<p class="lead">소개 문장이에요.</p><section class="card" data-widget="deposit-calc"><h2>계산기</h2>'
    '<div class="result-strip"><div class="metric-box highlight"><div class="metric-label">세후</div>'
    '<div class="metric-value" data-out="net">1원</div></div></div></section><p>표</p>'
)


def render(env: dict) -> str:
    cfg = make_cfg(Path("/tmp/none"))
    with mock.patch.dict(os.environ, env, clear=False):
        for k in ("AD_PROVIDER", "ADSENSE_CLIENT_ID", "ADSENSE_SLOT_CALC", "ADFIT_UNIT_CALC"):
            if k not in env:
                os.environ.pop(k, None)
        return layout.render_page(
            cfg, title="정기예금 이자 계산기", description="d", body_html=BODY, json_ld_objects=[],
            canonical_url=f"{cfg.site_url}/deposit/deposit-5000man-12m.html", asset_prefix="../",
        )


class TestAdSlot(unittest.TestCase):
    def test_built_site_has_no_placeholder(self) -> None:
        dist, _ = built_site()
        for p in dist.rglob("*.html"):
            html = p.read_text(encoding="utf-8")
            self.assertNotIn("ad-slot-placeholder", html, p)
            self.assertNotIn("<ins", html, p)  # no unit id in the test env -> no ad markup at all
            self.assertNotIn("ADSENSE_CLIENT_ID 입력 시", html, p)

    def test_slot_below_result_with_unit(self) -> None:
        html = render({"ADSENSE_CLIENT_ID": "ca-pub-1", "ADSENSE_SLOT_CALC": "123"})
        self.assertEqual(html.count('class="ad-slot"'), 1)
        self.assertLess(html.index('data-out="net"'), html.index('class="ad-slot"'))
        self.assertLess(html.index('class="source-note"'), html.index('class="ad-slot"'))
        self.assertIn('<p class="ad-label">광고</p>', html)
        self.assertIn('class="related"', html)  # unfilled fallback list (same height)
        self.assertLess(html.index('class="ad-slot"'), html.index('class="lead"'))

    def test_no_unit_no_slot(self) -> None:
        html = render({"ADSENSE_CLIENT_ID": "ca-pub-1"})
        self.assertNotIn('class="ad-slot"', html)
        self.assertIn('class="next-calc"', html)  # R-18 '다음에 계산해 볼 것'


if __name__ == "__main__":
    unittest.main()
