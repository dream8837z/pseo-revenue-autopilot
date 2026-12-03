"""Shared helpers for the policy tests (no network, no secrets)."""

from __future__ import annotations

import re
from pathlib import Path

from pseo_engine.config import SiteConfig


def make_cfg(root: Path, *, dry_run: bool = True, keys: bool = False) -> SiteConfig:
    return SiteConfig(
        site_name="핀툴랩",
        site_url="https://dream8837z.github.io/pseo-revenue-autopilot",
        site_description="생활 금융 계산기",
        contact_email="ops@example.org",
        finlife_api_key="dummy-finlife" if keys else "",
        data_go_kr_api_key="dummy-datagokr" if keys else "",
        adsense_client_id="",
        ga4_measurement_id="",
        affiliate_deposit_url="",
        affiliate_loan_url="",
        affiliate_subsidy_url="",
        indexnow_key="testkey123456",
        enable_indexnow=False,
        data_dir=root / "data",
        dist_dir=root / "dist",
        dry_run=dry_run,
    )


HREF_RE = re.compile(r'href="([^"]+)"')


def html_files(dist: Path) -> list[Path]:
    return sorted(dist.rglob("*.html"))
