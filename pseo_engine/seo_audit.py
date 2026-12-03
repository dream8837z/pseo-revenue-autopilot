"""Automated SEO & YMYL quality audit gate for generated pSEO sites."""

from __future__ import annotations

import json
import re
from urllib.parse import urlsplit
from dataclasses import dataclass, field
from pathlib import Path

from pseo_engine.index_policy import GscPrefixError, load_gsc


@dataclass
class AuditReport:
    total_html_pages: int = 0
    duplicate_titles: list[str] = field(default_factory=list)
    duplicate_descriptions: list[str] = field(default_factory=list)
    broken_internal_links: list[str] = field(default_factory=list)
    invalid_json_ld: list[str] = field(default_factory=list)
    missing_ymyl_disclaimer: list[str] = field(default_factory=list)
    missing_interactive_widget: list[str] = field(default_factory=list)
    missing_core_files: list[str] = field(default_factory=list)
    index_conflicts: list[str] = field(default_factory=list)  # R-01: noindex + foreign canonical
    faq_page_ld: list[str] = field(default_factory=list)  # R-14: FAQPage 0
    gsc_errors: list[str] = field(default_factory=list)  # R-02: CSV prefix mismatch
    index_counts: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return not (
            self.duplicate_titles
            or self.duplicate_descriptions
            or self.broken_internal_links
            or self.invalid_json_ld
            or self.missing_ymyl_disclaimer
            or self.missing_interactive_widget
            or self.missing_core_files
            or self.index_conflicts
            or self.faq_page_ld
            or self.gsc_errors
        )

    def summary_lines(self) -> list[str]:
        total = {"index": 0, "noindex": 0, "canonical": 0}
        lines = []
        for d, c in sorted(self.index_counts.items()):
            for k in total:
                total[k] += c.get(k, 0)
            lines.append(f"{d or '(root)'}: index {c['index']} / noindex {c['noindex']} / canonical {c['canonical']}")
        lines.append(f"TOTAL: index {total['index']} / noindex {total['noindex']} / canonical {total['canonical']}")
        return lines


_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.DOTALL | re.IGNORECASE)
_DESC_RE = re.compile(
    r'<meta\s+name="description"\s+content="(.*?)"', re.DOTALL | re.IGNORECASE
)
_HREF_RE = re.compile(r'href="([^"]+)"', re.IGNORECASE)
_LD_RE = re.compile(
    r'<script\s+type="application/ld\+json">(.*?)</script>', re.DOTALL | re.IGNORECASE
)


_ROBOTS_META_RE = re.compile(r'<meta name="robots" content="([^"]*)">', re.IGNORECASE)
_CANONICAL_RE = re.compile(r'<link rel="canonical" href="([^"]*)">', re.IGNORECASE)


def audit_dist(dist_dir: Path, *, site_url: str | None = None, data_dir: Path | None = None) -> AuditReport:
    """Audit generated static site for SEO hygiene, broken links, JSON-LD, and YMYL compliance."""
    report = AuditReport()
    base_prefix = urlsplit(site_url).path.rstrip("/") if site_url else "/pseo-revenue-autopilot"
    if site_url and data_dir is not None:
        try:
            load_gsc(data_dir, site_url)
        except GscPrefixError as exc:
            report.gsc_errors.append(str(exc))
    for required in ("index.html", "sitemap.xml", "robots.txt", "ads.txt", "privacy.html", "disclaimer.html"):
        if not (dist_dir / required).exists():
            report.missing_core_files.append(required)

    html_files = sorted(dist_dir.rglob("*.html"))
    report.total_html_pages = len(html_files)

    seen_titles: dict[str, str] = {}
    seen_descs: dict[str, str] = {}

    for path in html_files:
        rel = str(path.relative_to(dist_dir))
        if path.parent == dist_dir and (
            path.name.startswith("google")
            or path.name.startswith("naver")
            or path.name == "status.html"
        ):
            continue
        content = path.read_text(encoding="utf-8")

        m_title = _TITLE_RE.search(content)
        title = m_title.group(1).strip() if m_title else ""
        if title in seen_titles:
            report.duplicate_titles.append(f"{rel} == {seen_titles[title]} ({title})")
        elif title:
            seen_titles[title] = rel

        m_desc = _DESC_RE.search(content)
        desc = m_desc.group(1).strip() if m_desc else ""
        if desc in seen_descs:
            report.duplicate_descriptions.append(f"{rel} == {seen_descs[desc]}")
        elif desc:
            seen_descs[desc] = rel

        # R-01 / R-03 index state
        robots_m = _ROBOTS_META_RE.search(content)
        canon_m = _CANONICAL_RE.search(content)
        robots = robots_m.group(1) if robots_m else "index, follow"
        canonical = canon_m.group(1) if canon_m else ""
        self_url = canonical.endswith("/" + rel) or canonical.endswith(rel)
        if "noindex" in robots:
            state = "noindex"
            if canonical and not self_url:
                report.index_conflicts.append(rel)
        elif canonical and not self_url:
            state = "canonical"
        else:
            state = "index"
        bucket = report.index_counts.setdefault(rel.split("/", 1)[0] if "/" in rel and not rel.startswith("category/") else "", {"index": 0, "noindex": 0, "canonical": 0})
        bucket[state] += 1

        # Check JSON-LD validity
        for raw_ld in _LD_RE.findall(content):
            try:
                ld_obj = json.loads(raw_ld)
            except json.JSONDecodeError as exc:
                report.invalid_json_ld.append(f"{rel}: {exc}")
                continue
            if isinstance(ld_obj, dict) and ld_obj.get("@type") == "FAQPage":
                report.faq_page_ld.append(rel)

        # Check YMYL official source disclaimer
        # (EN pages: English disclaimer "not financial advice", P-16)
        needle = "not financial advice" if '<html lang="en"' in content else "금융감독원"
        if "ymyl-disclaimer" not in content or needle not in content:
            report.missing_ymyl_disclaimer.append(rel)

        # Tool pages must include interactive JS widget to avoid Thin Content penalty
        if rel.startswith(("deposit/", "saving/", "loan/", "subsidy/", "salary/", "severance/", "realestate/", "auto/", "en/", "tools/", "en-tools/", "apt/", "cheongyak/", "startup/", "medical/", "tax/", "life/", "en-pro/", "invest/", "convert/")):
            if "data-widget=" not in content:
                report.missing_interactive_widget.append(rel)

        # Check local relative links
        for href in _HREF_RE.findall(content):
            if href.startswith(("http://", "https://", "mailto:", "tel:", "#")):
                continue
            target_part = href.split("#", 1)[0].split("?", 1)[0]
            if not target_part:
                continue
            if target_part.startswith("/"):
                # root-absolute: this site's prefix resolves inside dist, other same-origin sites are out of scope
                if not target_part.startswith(base_prefix + "/"):
                    continue
                target_part = target_part[len(base_prefix) + 1 :]
                if not target_part or target_part.endswith("/"):
                    target_part += "index.html"
                resolved = (dist_dir / target_part).resolve()
            else:
                if target_part.endswith("/"):
                    target_part += "index.html"
                resolved = (path.parent / target_part).resolve()
            if not resolved.exists():
                report.broken_internal_links.append(f"{rel} -> {href}")

    return report
