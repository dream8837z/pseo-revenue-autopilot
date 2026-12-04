"""R-09: AD_PROVIDER=adsense|adfit, nothing without a unit id, never both networks on one page."""

from __future__ import annotations

import unittest

from tests.test_ad_slot import render


class TestSingleAdNetwork(unittest.TestCase):
    def test_adsense(self) -> None:
        html = render({"AD_PROVIDER": "adsense", "ADSENSE_CLIENT_ID": "ca-pub-1", "ADSENSE_SLOT_CALC": "9", "ADFIT_UNIT_CALC": "DAN-x"})
        self.assertIn("adsbygoogle", html)
        self.assertNotIn("daumcdn", html)
        self.assertNotIn("kakao_ad_area", html)

    def test_adfit(self) -> None:
        html = render({"AD_PROVIDER": "adfit", "ADSENSE_CLIENT_ID": "ca-pub-1", "ADSENSE_SLOT_CALC": "9", "ADFIT_UNIT_CALC": "DAN-x"})
        self.assertIn("kakao_ad_area", html)
        self.assertNotIn("googlesyndication", html)
        self.assertNotIn("adsbygoogle", html)

    def test_adfit_without_unit(self) -> None:
        html = render({"AD_PROVIDER": "adfit"})
        self.assertNotIn("kakao_ad_area", html)
        self.assertNotIn("ad-slot", html)


if __name__ == "__main__":
    unittest.main()
