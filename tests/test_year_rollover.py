"""R-19 / P-05·06·23: year resolution, rate files, year-end refund section."""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from pseo_engine import rates as rates_mod
from pseo_engine.extra_calculators import calculate_kr_salary, calculate_year_end_refund
from pseo_engine.fetchers import fetch_financial_products, fetch_subsidy_programs
from pseo_engine.generator import generate_site

from tests._support import make_cfg

ROOT = Path(__file__).resolve().parent.parent


class TestResolveYear(unittest.TestCase):
    def setUp(self) -> None:
        self._env = mock.patch.dict(os.environ, {"PSEO_EFFECTIVE_YEAR": ""})
        self._env.start()
        self.empty = tempfile.TemporaryDirectory()

    def tearDown(self) -> None:
        self._env.stop()
        self.empty.cleanup()

    def test_kst_boundary(self) -> None:
        d = Path(self.empty.name)
        # 2026-12-31 14:59 UTC = 23:59 KST -> 2026
        self.assertEqual(rates_mod.resolve_year(now=datetime(2026, 12, 31, 14, 59, tzinfo=timezone.utc), data_dir=d), 2026)
        # 2026-12-31 15:17 UTC = 2027-01-01 00:17 KST -> 2027
        self.assertEqual(rates_mod.resolve_year(now=datetime(2026, 12, 31, 15, 17, tzinfo=timezone.utc), data_dir=d), 2027)

    def test_data_effective_year_wins(self) -> None:
        d = Path(self.empty.name)
        (d / "effective_year.json").write_text(json.dumps({"effective_year": 2026}), encoding="utf-8")
        self.assertEqual(rates_mod.resolve_year(now=datetime(2027, 3, 1, tzinfo=timezone.utc), data_dir=d), 2026)
        self.assertEqual(rates_mod.resolve_year(effective_year=2028, data_dir=d), 2028)


class TestSettlementYear(unittest.TestCase):
    def test_settlement_year(self) -> None:
        with mock.patch.dict(os.environ, {"PSEO_EFFECTIVE_YEAR": ""}), mock.patch.object(
            rates_mod, "_data_effective_year", return_value=None
        ):
            self.assertEqual(rates_mod.settlement_year(datetime(2026, 12, 3, tzinfo=timezone.utc)), 2026)
            self.assertEqual(rates_mod.settlement_year(datetime(2027, 1, 20, tzinfo=timezone.utc)), 2026)
            self.assertEqual(rates_mod.settlement_year(datetime(2027, 8, 1, tzinfo=timezone.utc)), 2027)


class TestRateFiles(unittest.TestCase):
    def test_rate_files_have_source_and_status(self) -> None:
        for year in (2026, 2027):
            payload = json.loads((ROOT / "data" / f"rates_{year}.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["effective_year"], year)
            for name, item in payload["rates"].items():
                self.assertIn(item["status"], {"확정", "확인 필요"}, name)
                self.assertTrue(item["source"], name)
                self.assertRegex(item["effective_from"], r"^\d{4}-\d{2}-\d{2}$", name)

    def test_2026_employee_rates(self) -> None:
        r = rates_mod.load_rates(2026)["rates"]
        self.assertAlmostEqual(r["national_pension_employee"]["value"], 0.0475)
        self.assertAlmostEqual(r["health_insurance_employee"]["value"], 0.03595)

    def test_year_before_first_file_uses_earliest(self) -> None:
        payload = rates_mod.load_rates(2020)
        self.assertEqual(payload["fallback_from"], 2026)
        self.assertTrue(all(v["status"] == "확인 필요" for v in payload["rates"].values()))

    def test_missing_year_falls_back_and_marks_unconfirmed(self) -> None:
        payload = rates_mod.load_rates(2031)
        self.assertEqual(payload["effective_year"], 2031)
        self.assertEqual(payload["fallback_from"], 2027)
        self.assertTrue(all(v["status"] == "확인 필요" for v in payload["rates"].values()))

    def test_salary_uses_rate_file(self) -> None:
        res = calculate_kr_salary(50_000_000, year=2026)
        taxable = round(50_000_000 / 12) - 200_000
        self.assertEqual(res.national_pension_krw, round(taxable * 0.0475))
        self.assertEqual(res.health_insurance_krw, round(taxable * 0.03595))
        self.assertNotEqual(
            calculate_kr_salary(50_000_000, year=2027).national_pension_krw, res.national_pension_krw
        )


class TestYearEndRefund(unittest.TestCase):
    def test_refund_sign_and_pension_credit(self) -> None:
        base = calculate_year_end_refund(50_000_000, 2_000_000, year=2026)
        with_pension = calculate_year_end_refund(50_000_000, 2_000_000, pension_account_krw=6_000_000, year=2026)
        self.assertEqual(with_pension.refund_krw - base.refund_krw, round(900_000 * 1.1))
        self.assertGreater(calculate_year_end_refund(50_000_000, 5_000_000, year=2026).refund_krw, 0)
        self.assertLess(calculate_year_end_refund(50_000_000, 0, year=2026).refund_krw, 0)

    def test_page_and_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"PSEO_EFFECTIVE_YEAR": "2026"}
        ), mock.patch("pseo_engine.extra_pages.settlement_year", return_value=2026):
            cfg = make_cfg(Path(tmp))
            products, _ = fetch_financial_products(cfg)
            subsidies, _ = fetch_subsidy_programs(cfg)
            generate_site(cfg, products, subsidies, is_sample_data=False)
            page = (cfg.dist_dir / "salary" / "year-end-refund.html").read_text(encoding="utf-8")
            self.assertIn('data-widget="year-end-refund"', page)
            self.assertIn('id="method"', page)
            self.assertIn("2026년 귀속 연말정산 환급 예상 계산기", page)
            salary = (cfg.dist_dir / "salary" / "salary-5000man.html").read_text(encoding="utf-8")
            self.assertIn("year-end-refund.html", salary)
            self.assertIn('data-np-rate="0.0475"', salary)
            self.assertIn("(확인 필요)", salary)  # unconfirmed values are labelled
            hub = cfg.dist_dir / "category" / "salary-tax" / "index.html"
            self.assertIn("year-end-refund.html", hub.read_text(encoding="utf-8"))
            # no hard-coded year left in titles when the year rolls over
            with mock.patch.dict(os.environ, {"PSEO_EFFECTIVE_YEAR": "2027"}):
                generate_site(cfg, products, subsidies, is_sample_data=False)
            titles = []
            for path in cfg.dist_dir.rglob("*.html"):
                m = re.search(r"<title>(.*?)</title>", path.read_text(encoding="utf-8"))
                if m:
                    titles.append(m.group(1))
            # the year-end page names the settlement (tax) year on purpose
            self.assertFalse([t for t in titles if "2026" in t and "귀속" not in t])


class TestRolloverSchedule(unittest.TestCase):
    def test_new_year_rebuild_cron(self) -> None:
        text = (ROOT / ".github" / "workflows" / "daily-pseo-deploy.yml").read_text(encoding="utf-8")
        crons = re.findall(r'cron:\s*"([^"]+)"', text)
        self.assertIn("17 15 31 12 *", crons)  # 2027-01-01 00:17 KST


if __name__ == "__main__":
    unittest.main()
