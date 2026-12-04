"""Self-Diagnostics, Self-Healing, Affiliate Link Guard, and Self-Evolution Brain for FinToolLab."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class LinkHealth:
    name: str
    url: str
    alive: bool
    status_code: int
    replaced_with: str | None = None


@dataclass
class HealthReport:
    checked_at_utc: str
    overall_status: str  # HEALTHY | DEGRADED | CRITICAL
    api_sources: dict[str, str] = field(default_factory=dict)
    api_counts: dict[str, int] = field(default_factory=dict)
    link_checks: list[LinkHealth] = field(default_factory=list)
    total_pages: int = 0
    seo_audit_passed: bool = True
    evolution_new_items: list[str] = field(default_factory=list)
    self_healed_events: list[str] = field(default_factory=list)


def check_affiliate_links(
    links: dict[str, str],
    fallback_url: str,
    *,
    dry_run: bool = False,
    timeout: int = 6,
) -> tuple[dict[str, str], list[LinkHealth], list[str]]:
    """Verify affiliate URLs are alive; auto-heal dead/expired CPA links with fallback URL."""
    resolved: dict[str, str] = {}
    results: list[LinkHealth] = []
    healed: list[str] = []

    for name, url in links.items():
        if dry_run or not url.startswith("http"):
            resolved[name] = url
            results.append(LinkHealth(name=name, url=url, alive=True, status_code=200))
            continue
        code = 0
        alive = False
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; FinToolLab-LinkGuard/1.0)"},
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = resp.status
                final_url = resp.geturl().lower()
                # Detect expired/closed Tenping/CPA campaign redirects
                alive = (200 <= code < 400) and ("error" not in final_url and "expire" not in final_url)
        except urllib.error.HTTPError as exc:
            code = exc.code
            # Some ad networks block headless bots with 403/405 while link is valid for browsers
            alive = code in {403, 405}
        except (urllib.error.URLError, TimeoutError, ValueError):
            alive = False

        if alive:
            resolved[name] = url
            results.append(LinkHealth(name=name, url=url, alive=True, status_code=code))
        else:
            resolved[name] = fallback_url
            healed.append(f"제휴 링크 '{name}' 응답 이상(HTTP {code}) -> 백업 링크({fallback_url})로 자동 자가교체")
            results.append(
                LinkHealth(name=name, url=url, alive=False, status_code=code, replaced_with=fallback_url)
            )
    return resolved, results, healed


def save_last_good_snapshot(data_dir: Path, name: str, items: list[dict[str, Any]], source: str) -> None:
    """Persist verified live API snapshot so future outages self-heal without falling back to dummy data."""
    snap_dir = data_dir / "last_good"
    snap_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "saved_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "count": len(items),
        "items": items,
    }
    (snap_dir / f"{name}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_last_good_snapshot(data_dir: Path, name: str) -> tuple[list[dict[str, Any]], str] | None:
    """Load last verified live API snapshot if available."""
    path = data_dir / "last_good" / f"{name}.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        items = payload.get("items", [])
        if isinstance(items, list) and items:
            return items, f"last_good({payload.get('source', 'cached')})"
    except (json.JSONDecodeError, OSError):
        return None
    return None


def track_evolution(
    data_dir: Path,
    current_highlights: list[str],
) -> list[str]:
    """Compare today's live highlights against previous run to surface newly detected opportunities."""
    evo_path = data_dir / "evolution_state.json"
    prev_seen: set[str] = set()
    history: list[dict[str, Any]] = []

    if evo_path.exists():
        try:
            old = json.loads(evo_path.read_text(encoding="utf-8"))
            prev_seen = set(old.get("seen_items", []))
            history = list(old.get("history", []))[-14:]
        except (json.JSONDecodeError, OSError):
            pass

    new_items = [item for item in current_highlights if item not in prev_seen][:8]
    updated_seen = sorted(prev_seen.union(current_highlights))[-300:]
    history.append(
        {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "new_count": len(new_items),
            "sample_new": new_items[:4],
        }
    )
    evo_path.parent.mkdir(parents=True, exist_ok=True)
    evo_path.write_text(
        json.dumps(
            {
                "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                "seen_items": updated_seen,
                "history": history,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return new_items


def render_health_summary(report: HealthReport) -> str:
    """Markdown summary for $GITHUB_STEP_SUMMARY (P-04: no public status.html)."""
    lines = [
        "## pSEO build health",
        "",
        f"- checked_at_utc: `{report.checked_at_utc}`",
        f"- overall_status: **{report.overall_status}**",
        f"- total_pages: {report.total_pages}",
        f"- seo_audit: {'PASS' if report.seo_audit_passed else 'FAIL'}",
        "",
        "| source | status | count |",
        "|---|---|---|",
    ]
    for k, v in report.api_sources.items():
        lines.append(f"| {k} | `{v}` | {report.api_counts.get(k, 0)} |")
    lines += ["", "| link slot | alive | http |", "|---|---|---|"]
    for lc in report.link_checks:
        lines.append(f"| {lc.name} | {'ok' if lc.alive else 'replaced'} | {lc.status_code} |")
    if report.self_healed_events:
        lines += ["", "### healed events"] + [f"- {ev}" for ev in report.self_healed_events]
    if report.evolution_new_items:
        lines += ["", "### new items"] + [f"- {ev}" for ev in report.evolution_new_items[:20]]
    return "\n".join(lines) + "\n"


def write_health_outputs(
    data_dir: Path,
    dist_dir: Path,
    report: HealthReport,
    site_name: str,
    *,
    summary_path: str | None = None,
) -> Path:
    """Write data/health_report.json and append a Markdown summary to the step summary.

    P-04: status.html is no longer written into dist/ (public site). Any stale copy is removed.
    Returns the path of the JSON report.
    """
    data_dir.mkdir(parents=True, exist_ok=True)
    json_path = data_dir / "health_report.json"
    json_path.write_text(json.dumps(asdict(report), ensure_ascii=False, indent=2), encoding="utf-8")
    stale = dist_dir / "status.html"
    if stale.exists():
        stale.unlink()
    target = summary_path if summary_path is not None else os.environ.get("GITHUB_STEP_SUMMARY", "")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(render_health_summary(report))
    return json_path
