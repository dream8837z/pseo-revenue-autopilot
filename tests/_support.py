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


def synthetic_page(words: list[str], *, unique_block: bool = False, rel: str = "x/y.html") -> str:
    block = '<section data-unique-block="t">data</section>' if unique_block else ""
    return (
        "<!DOCTYPE html><html><head><title>" + rel + "</title>"
        '<meta name="robots" content="index, follow">'
        f'<link rel="canonical" href="https://s.example.org/site/{rel}">'
        '<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-1" crossorigin="anonymous"></script>'
        "</head><body><main>" + " ".join(words) + block
        + '<div class="ad-slot ad-slot-placeholder" data-ad-slot="t" aria-label="광고 영역"><span>ad</span></div>'
        "</main></body></html>"
    )


def variant(base: list[str], shared_fraction: float, tag: str) -> list[str]:
    """Words sharing a prefix with ``base``; the rest replaced so that 5-gram overlap drops."""
    keep = int(len(base) * shared_fraction)
    return base[:keep] + [f"{tag}{i}" for i in range(len(base) - keep)]


def build_live_site(root: Path, env: dict[str, str] | None = None):
    """Build with seed data rendered as live (no developer banner, unique blocks on)."""
    import os
    from unittest import mock

    from pseo_engine.fetchers import fetch_financial_products, fetch_subsidy_programs
    from pseo_engine.generator import generate_site

    cfg = make_cfg(root, dry_run=True)
    base_env = {k: v for k, v in os.environ.items() if not k.startswith(("AFF_", "GITHUB_STEP_SUMMARY"))}
    base_env.update(env or {})
    with mock.patch.dict(os.environ, base_env, clear=True):
        products, _ = fetch_financial_products(cfg)
        subsidies, _ = fetch_subsidy_programs(cfg)
        generate_site(cfg, products, subsidies, is_sample_data=False)
    return cfg
