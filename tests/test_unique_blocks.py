"""R-04 representative unique data blocks and method section (P-11)."""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from pseo_engine.rep_blocks import REPRESENTATIVES

from tests._support import build_live_site, make_cfg

EXPECTED = {
    "deposit": "deposit-bank-top10",
    "loan": "loan-rate-brackets",
    "salary": "salary-brackets",
}


class TestUniqueBlocks(unittest.TestCase):
    def test_representatives_have_block_method_and_are_indexed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = build_live_site(Path(tmp))
            for d, block in EXPECTED.items():
                text = (cfg.dist_dir / REPRESENTATIVES[d]).read_text(encoding="utf-8")
                self.assertIn(f'data-unique-block="{block}"', text, d)
                self.assertIn('id="method"', text, d)
                self.assertIn('id="example"', text, d)
                self.assertIn('id="cautions"', text, d)
                self.assertIn('id="sources"', text, d)
                self.assertIn('content="index, follow"', text, d)
            deposit = (cfg.dist_dir / REPRESENTATIVES["deposit"]).read_text(encoding="utf-8")
            block = re.search(r'data-unique-block="deposit-bank-top10".*?</table>', deposit, re.S).group(0)
            rows = block.count("<tr><td>")
            self.assertTrue(1 <= rows <= 10, rows)  # top 10 (seed has 8 deposit products)

    def test_missing_data_hides_block_and_noindexes(self) -> None:
        from unittest import mock
        import os

        from pseo_engine.fetchers import fetch_financial_products, fetch_subsidy_programs
        from pseo_engine.generator import generate_site

        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_cfg(Path(tmp), dry_run=True)
            env = {k: v for k, v in os.environ.items() if not k.startswith("AFF_")}
            with mock.patch.dict(os.environ, env, clear=True):
                products, _ = fetch_financial_products(cfg)
                subsidies, _ = fetch_subsidy_programs(cfg)
                generate_site(cfg, products, subsidies, is_sample_data=True)  # seed data = no live data
            deposit = (cfg.dist_dir / REPRESENTATIVES["deposit"]).read_text(encoding="utf-8")
            self.assertNotIn("data-unique-block", deposit)
            self.assertIn('content="noindex, follow"', deposit)
            for path in (cfg.dist_dir / "apt").glob("*.html"):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("data-unique-block", text)
                self.assertIn('content="noindex, follow"', text)


if __name__ == "__main__":
    unittest.main()
