"""P-02 / P-03 / P-04: live data failure handling.

- Live API failure in production -> data/last_good snapshot, or exit 2 (deploy skipped).
- No developer banner and no '(샘플)' rows outside DRY_RUN.
- Region modules with no live data are hidden (no default price value).
- dist/status.html is never produced; the health summary goes to the step summary.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import urllib.error
from dataclasses import asdict
from pathlib import Path
from unittest import mock

from pseo_engine import cli
from pseo_engine.autopilot_brain import save_last_good_snapshot
from pseo_engine.fetchers import _seed_financial_products, _seed_subsidies

from tests._support import html_files, make_cfg


def _fail(*_a, **_k):
    raise urllib.error.URLError("mocked outage")


def _env_without_aff() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("AFF_") and k != "GITHUB_STEP_SUMMARY"}


class TestLiveFailure(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.summary = self.root / "summary.md"
        env = _env_without_aff()
        env["GITHUB_STEP_SUMMARY"] = str(self.summary)
        self._env = mock.patch.dict(os.environ, env, clear=True)
        self._env.start()
        self._net = mock.patch("urllib.request.urlopen", side_effect=_fail)
        self._net.start()

    def tearDown(self) -> None:
        self._net.stop()
        self._env.stop()
        self._tmp.cleanup()

    def test_no_snapshot_exits_2_and_writes_nothing(self) -> None:
        cfg = make_cfg(self.root, dry_run=False, keys=True)
        rc = cli.cmd_run(cfg)
        self.assertEqual(rc, cli.EXIT_NO_DATA)
        self.assertFalse((cfg.dist_dir / "index.html").exists())
        self.assertIn("deploy skipped", self.summary.read_text(encoding="utf-8"))

    def test_last_good_snapshot_is_used_without_banner_or_samples(self) -> None:
        cfg = make_cfg(self.root, dry_run=False, keys=True)
        save_last_good_snapshot(
            cfg.data_dir, "finlife", [asdict(p) for p in _seed_financial_products()], "live_fss_finlife_api"
        )
        save_last_good_snapshot(
            cfg.data_dir, "subsidy24", [asdict(s) for s in _seed_subsidies()], "live_mois_subsidy24_api"
        )
        rc = cli.cmd_run(cfg)
        self.assertEqual(rc, 0)
        self.assertFalse((cfg.dist_dir / "status.html").exists())
        files = html_files(cfg.dist_dir)
        self.assertGreater(len(files), 400)
        for path in files:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn('data-mode="sample"', text, path)
            self.assertNotIn("(샘플)", text, path)
        apt = (cfg.dist_dir / "apt").glob("*.html")
        for path in apt:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn('data-module="apt-trades"', text, path)
            self.assertIn('name="price_eok" value=""', text, path)
        for sub in ("cheongyak", "startup", "medical"):
            for path in (cfg.dist_dir / sub).glob("*.html"):
                self.assertNotIn("data-module=", path.read_text(encoding="utf-8"), path)
        summary = self.summary.read_text(encoding="utf-8")
        self.assertIn("last_good(", summary)
        self.assertIn("## pSEO build health", summary)
        report = json.loads((cfg.data_dir / "health_report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["api_sources"]["finlife"].startswith("last_good("))


class TestDryRunPreview(unittest.TestCase):
    def test_dry_run_keeps_banner_but_never_status_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, _env_without_aff(), clear=True):
            cfg = make_cfg(Path(tmp), dry_run=True)
            cfg.dist_dir.mkdir(parents=True)
            (cfg.dist_dir / "status.html").write_text("stale", encoding="utf-8")
            self.assertEqual(cli.cmd_run(cfg), 0)
            self.assertFalse((cfg.dist_dir / "status.html").exists())
            self.assertIn('data-mode="sample"', (cfg.dist_dir / "index.html").read_text(encoding="utf-8"))
            for path in html_files(cfg.dist_dir):
                self.assertNotIn("(샘플)", path.read_text(encoding="utf-8"), path)


if __name__ == "__main__":
    unittest.main()
