"""Index policy pass over dist/ (P-11: R-01, R-02, R-03, R-04, R-05, R-07, R-14).

Runs after the pages are written. It never stops the deploy: a page that fails a gate is
switched to noindex (or canonical) and the counts go to the step summary.

R-01  5-gram Jaccard vs the directory representative: J >= 0.8 -> canonical to the representative
      only; 0.6 <= J < 0.8 -> noindex,follow only (self canonical); J < 0.6 -> index.
      A page never carries noindex together with a foreign canonical.
R-02  data/gsc_pages_pseo.csv (90 days): clicks >= 10 or impressions >= 300 -> exempt from noindex,
      representative = most-clicked URL in the directory. Without the CSV only canonical is
      applied (noindex 0). URLs outside the site prefix -> GscPrefixError (seo_audit fails).
R-03  directory index caps (pages over the cap follow the same no-CSV/CSV rule as R-01).
R-04  representative pages need a ``data-unique-block``; when missing -> noindex.
R-05  sitemap.xml = index pages only; noindex,follow pages go to sitemap-deprecated.xml for
      4 weeks (data/deprecated_until.json); canonical variants go to neither.
R-07  noindex / foreign-canonical pages carry no ad scripts or ad slots.
R-14  WebApplication (+operatingSystem, free offer, publisher @id, dateModified from the
      content hash change date), BreadcrumbList; FAQPage removed.
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pseo_engine.rates import today_kst
from pseo_engine.rep_blocks import REPRESENTATIVE_TOOLS, REPRESENTATIVES, representative_for_rel

J_CANONICAL = 0.8
J_NOINDEX = 0.6
GSC_MIN_CLICKS = 10
GSC_MIN_IMPRESSIONS = 300
DEPRECATED_DAYS = 28

DIR_CAPS: dict[str, int] = {"deposit": 2, "saving": 1, "severance": 2, "invest": 3, "convert": 5}
# apt: one page per region, cap = number of region pages
REGION_DIRS = {"apt"}
UNIQUE_BLOCK_DIRS = {"deposit", "loan", "salary", "apt"}
OTHER_DIR_RATIO = 0.4
OTHER_DIR_MIN = 3
# Root legal copies superseded by the hub's /privacy.html and /about.html#disclaimer (every footer links
# there, so these have inbound 0 and fail L-16). The URLs stay (plan 0.3); they are noindex,follow with a
# self canonical (R-01: the hub pages share no 5-gram with them, so a foreign canonical is not allowed).
SUPERSEDED_ROOT = {"privacy.html", "disclaimer.html"}

_MAIN_RE = re.compile(r"<main\b[^>]*>(.*?)</main>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<script\b.*?</script>", re.S | re.I)
_ROBOTS_RE = re.compile(r'<meta name="robots" content="[^"]*">')
_CANON_RE = re.compile(r'<link rel="canonical" href="([^"]*)">')
_LD_BLOCK_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>\s*', re.S)
_ADS_SCRIPT_RE = re.compile(
    r'<script[^>]*src="https://(?:pagead2\.googlesyndication\.com|t1\.daumcdn\.net/kas/)[^"]*"[^>]*></script>\s*'
)
_ADS_META_RE = re.compile(r'<meta name="google-adsense-account" content="[^"]*">\s*')
_ADS_PUSH_RE = re.compile(r"<script>\(adsbygoogle=window\.adsbygoogle\|\|\[\]\)\.push\(\{\}\);</script>\s*")
_AD_SLOT_RE = re.compile(r'<div class="ad-slot[^"]*"[^>]*>.*?</div>\s*', re.S)
_INS_RE = re.compile(r'<ins class="(?:adsbygoogle|kakao_ad_area)".*?</ins>\s*', re.S)
_BREADCRUMB_RE = re.compile(r'<nav class="ygg-breadcrumb"[^>]*>\s*<ol>(.*?)</ol>', re.S)
_A_RE = re.compile(r'<a href="([^"]+)"[^>]*>(.*?)</a>', re.S)


class GscPrefixError(ValueError):
    """GSC CSV contains URLs outside this site's prefix (R-02)."""


@dataclass
class PageDecision:
    rel: str
    directory: str
    jaccard: float
    status: str  # index | noindex | canonical
    canonical_to: str = ""
    reason: str = ""


@dataclass
class IndexSummary:
    decisions: dict[str, PageDecision] = field(default_factory=dict)
    gsc_present: bool = False
    by_dir: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def index_count(self) -> int:
        return sum(1 for d in self.decisions.values() if d.status == "index")

    def counts(self) -> dict[str, int]:
        out = {"index": 0, "noindex": 0, "canonical": 0}
        for d in self.decisions.values():
            out[d.status] += 1
        return out

    def markdown(self) -> str:
        c = self.counts()
        lines = [
            "## pSEO index policy (R-01~05)",
            "",
            f"- gsc_csv: {'present' if self.gsc_present else 'missing (canonical only, noindex 0)'}",
            f"- index {c['index']} / noindex {c['noindex']} / canonical {c['canonical']}",
            "",
            "| dir | index | noindex | canonical |",
            "|---|---|---|---|",
        ]
        for d, v in sorted(self.by_dir.items()):
            lines.append(f"| {d} | {v['index']} | {v['noindex']} | {v['canonical']} |")
        return "\n".join(lines) + "\n"


def main_text(page_html: str) -> str:
    m = _MAIN_RE.search(page_html)
    body = m.group(1) if m else page_html
    body = _SCRIPT_RE.sub(" ", body)
    return html.unescape(_TAG_RE.sub(" ", body))


def shingles(text: str, n: int = 5) -> set[tuple[str, ...]]:
    words = text.split()
    if len(words) < n:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


def jaccard(a: set[Any], b: set[Any]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / max(1, len(a | b))


def load_gsc(data_dir: Path, site_url: str) -> dict[str, tuple[int, int]] | None:
    """Return {rel_path: (clicks, impressions)} or None when the CSV is absent."""
    path = data_dir / "gsc_pages_pseo.csv"
    if not path.exists():
        return None
    prefix = site_url.rstrip("/") + "/"
    out: dict[str, tuple[int, int]] = {}
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            url = (row.get("page") or row.get("url") or row.get("Top pages") or "").strip()
            if not url:
                continue
            if not url.startswith(prefix):
                raise GscPrefixError(f"GSC URL outside site prefix: {url}")
            rel = url[len(prefix) :] or "index.html"
            clicks = int(float(row.get("clicks") or row.get("Clicks") or 0))
            impressions = int(float(row.get("impressions") or row.get("Impressions") or 0))
            out[rel] = (clicks, impressions)
    return out


def dir_cap(directory: str, total: int) -> int:
    if directory in DIR_CAPS:
        return DIR_CAPS[directory]
    if directory in REGION_DIRS:
        return total
    return max(OTHER_DIR_MIN, math.ceil(total * OTHER_DIR_RATIO))


def decide(
    pages: dict[str, str],
    gsc: dict[str, tuple[int, int]] | None,
) -> IndexSummary:
    """pages: {rel: html}. Root-level pages are always index."""
    summary = IndexSummary(gsc_present=gsc is not None)
    curated = any(r in REPRESENTATIVE_TOOLS for r in pages) or "guides/index.html" in pages
    by_dir: dict[str, list[str]] = {}
    for rel in pages:
        if "/" in rel and not rel.startswith("category/"):
            by_dir.setdefault(rel.split("/", 1)[0], []).append(rel)
        else:
            if rel in SUPERSEDED_ROOT:
                summary.decisions[rel] = PageDecision(rel, "", 0.0, "noindex", reason="L-16 superseded by hub policy")
            else:
                summary.decisions[rel] = PageDecision(rel, "", 0.0, "index", reason="root")
    exempt = {
        rel for rel, (c, i) in (gsc or {}).items() if c >= GSC_MIN_CLICKS or i >= GSC_MIN_IMPRESSIONS
    }

    if curated:
        for directory, rels in by_dir.items():
            rels.sort()
            decisions: dict[str, PageDecision] = {}
            for rel in rels:
                if directory == "guides":
                    decisions[rel] = PageDecision(rel, directory, 0.0, "index", reason="guide")
                elif rel in REPRESENTATIVE_TOOLS:
                    if directory in UNIQUE_BLOCK_DIRS and "data-unique-block=" not in pages[rel] and rel not in exempt:
                        decisions[rel] = PageDecision(rel, directory, 0.0, "noindex", "", "R-04 no unique data")
                    else:
                        decisions[rel] = PageDecision(rel, directory, 0.0, "index", reason="representative")
                elif rel in exempt:
                    decisions[rel] = PageDecision(rel, directory, 0.0, "index", reason="gsc_exempt")
                else:
                    decisions[rel] = PageDecision(rel, directory, 0.0, "noindex", "", "V2 curated non-representative")
            summary.decisions.update(decisions)
            counts = {"index": 0, "noindex": 0, "canonical": 0}
            for d in decisions.values():
                counts[d.status] += 1
            summary.by_dir[directory] = counts
        return summary

    sh = {rel: shingles(main_text(h)) for rel, h in pages.items()}

    for directory, rels in by_dir.items():
        rels.sort()
        if gsc and any(r in gsc for r in rels):
            rep = max(rels, key=lambda r: (gsc.get(r, (0, 0))[0], gsc.get(r, (0, 0))[1]))
        else:
            rep = REPRESENTATIVES.get(directory, rels[0])
            if rep not in pages:
                rep = rels[0]
        region_dir = directory in REGION_DIRS
        decisions: dict[str, PageDecision] = {}
        for rel in rels:
            j = 0.0 if region_dir else jaccard(sh[rel], sh[rep])
            if rel == rep or region_dir:
                decisions[rel] = PageDecision(rel, directory, j, "index", reason="representative")
            elif rel in exempt:
                decisions[rel] = PageDecision(rel, directory, j, "index", reason="gsc_exempt")
            elif j >= J_CANONICAL:
                decisions[rel] = PageDecision(rel, directory, j, "canonical", rep, "R-01 J>=0.8")
            elif j >= J_NOINDEX and gsc is not None:
                decisions[rel] = PageDecision(rel, directory, j, "noindex", reason="R-01 0.6<=J<0.8")
            else:
                decisions[rel] = PageDecision(rel, directory, j, "index", reason="R-01 J<0.6")
        # R-03 caps: keep representative + exempt first, then the most distinct pages.
        cap = dir_cap(directory, len(rels))
        keep = [r for r in rels if decisions[r].status == "index"]
        keep.sort(key=lambda r: (r != rep, r not in exempt, decisions[r].jaccard, r))
        for rel in keep[cap:]:
            if rel in exempt or rel == rep:
                continue
            d = decisions[rel]
            if gsc is not None:
                d.status, d.canonical_to, d.reason = "noindex", "", "R-03 cap"
            else:
                d.status, d.canonical_to, d.reason = "canonical", rep, "R-03 cap"
        # R-04: representative pages of data directories need a unique data block
        if directory in UNIQUE_BLOCK_DIRS:
            targets = rels if region_dir else [rep]
            for rel in targets:
                if "data-unique-block=" not in pages[rel] and rel not in exempt:
                    decisions[rel].status, decisions[rel].canonical_to = "noindex", ""
                    decisions[rel].reason = "R-04 no unique data"
                    if not region_dir:
                        # canonical to a noindex page is not allowed: siblings fall back to noindex
                        for other in rels:
                            if decisions[other].canonical_to == rep:
                                decisions[other].status, decisions[other].canonical_to = "noindex", ""
                                decisions[other].reason = "R-04 representative without data"
        summary.decisions.update(decisions)
        counts = {"index": 0, "noindex": 0, "canonical": 0}
        for d in decisions.values():
            counts[d.status] += 1
        summary.by_dir[directory] = counts
    return summary


# ---------------------------------------------------------------- HTML rewriting


def _org_id(site_url: str) -> str:
    parts = urlsplit(site_url)
    return f"{parts.scheme}://{parts.netloc}/#org"


def _site_root(site_url: str) -> str:
    parts = urlsplit(site_url)
    return f"{parts.scheme}://{parts.netloc}/"


def _breadcrumb_ld(page_html: str, page_url: str, site_url: str, title: str) -> dict[str, Any] | None:
    m = _BREADCRUMB_RE.search(page_html)
    if not m:
        return None
    items = [{"@type": "ListItem", "position": 1, "name": "핀툴랩", "item": _site_root(site_url)}]
    base = page_url.rsplit("/", 1)[0] + "/"
    for href, label in _A_RE.findall(m.group(1)):
        name = html.unescape(_TAG_RE.sub("", label)).strip()
        if href == "/" or name in {"핀툴랩", "FinToolLab"} and len(items) == 1:
            continue  # position 1 (site root) is already in the list
        if href.split("#")[0].endswith("index.html") and name in {"홈", "Home"}:
            name = "계산기 홈"
        target = href if href.startswith("http") else _resolve(base, href)
        items.append({"@type": "ListItem", "position": len(items) + 1, "name": name, "item": target})
    items.append({"@type": "ListItem", "position": len(items) + 1, "name": title})
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}


def _resolve(base: str, href: str) -> str:
    parts = urlsplit(base)
    if href.startswith("/"):
        return f"{parts.scheme}://{parts.netloc}{href}"
    path_parts = parts.path.split("/")[:-1]
    for seg in href.split("/"):
        if seg == "..":
            if path_parts:
                path_parts.pop()
        elif seg and seg != ".":
            path_parts.append(seg)
    return f"{parts.scheme}://{parts.netloc}" + "/".join(path_parts)


def rewrite_json_ld(page_html: str, page_url: str, site_url: str, date_modified: str) -> str:
    title_m = re.search(r"<title>(.*?)</title>", page_html, re.S)
    title = html.unescape(title_m.group(1)) if title_m else ""
    objs: list[dict[str, Any]] = []
    for raw in _LD_BLOCK_RE.findall(page_html):
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict) or obj.get("@type") in {"FAQPage", "BreadcrumbList"}:
            continue
        if obj.get("@type") == "WebApplication":
            obj.setdefault("applicationCategory", "FinanceApplication")
            obj["operatingSystem"] = "Web"
            obj["offers"] = {"@type": "Offer", "price": "0", "priceCurrency": "KRW"}
            obj["publisher"] = {"@id": _org_id(site_url)}
            obj["dateModified"] = date_modified
        elif obj.get("@type") == "Article":
            obj["author"] = {"@id": _org_id(site_url)}
            obj["publisher"] = {"@id": _org_id(site_url)}
            obj["dateModified"] = date_modified
        objs.append(obj)
    crumb = _breadcrumb_ld(page_html, page_url, site_url, title)
    if crumb:
        objs.append(crumb)
    stripped = _LD_BLOCK_RE.sub("", page_html)
    block = "\n".join(
        f'<script type="application/ld+json">{json.dumps(o, ensure_ascii=False)}</script>' for o in objs
    )
    return stripped.replace("</head>", f"  {block}\n</head>", 1)


def strip_ads(page_html: str) -> str:
    page_html = _ADS_META_RE.sub("", page_html)
    page_html = _ADS_SCRIPT_RE.sub("", page_html)
    page_html = _ADS_PUSH_RE.sub("", page_html)
    page_html = _INS_RE.sub("", page_html)
    page_html = page_html.replace(' data-anchor-ad="reserve"', "")
    return _AD_SLOT_RE.sub("", page_html)


def _variant_banner(rel: str, page_html: str, site_url: str) -> str:
    rep_rel = representative_for_rel(rel)
    if rep_rel == rel:
        rep_rel = "index.html"
    bp = urlsplit(site_url).path.rstrip("/")
    href = f"{bp}/" if rep_rel == "index.html" else f"{bp}/{rep_rel}"
    is_en = '<html lang="en"' in page_html[:240]
    if is_en:
        return (
            '<aside class="variant-banner" role="note">'
            f'This preset variant is excluded from search indexing. Visit our <a href="{html.escape(href)}">'
            'featured calculator</a> for full comparisons and charts.</aside>'
        )
    return (
        '<aside class="variant-banner" role="note">'
        f'이 페이지는 입력값 프리셋 페이지예요. 상세 비교표와 그래프는 <a href="{html.escape(href)}">'
        '대표 계산기 바로가기</a>에서 확인하세요.</aside>'
    )


def apply_decision(page_html: str, d: PageDecision, page_url: str, site_url: str) -> str:
    if d.status == "noindex":
        robots, canonical = "noindex, follow", page_url
    elif d.status == "canonical":
        robots, canonical = "index, follow", f"{site_url.rstrip('/')}/{d.canonical_to}"
    else:
        robots, canonical = "index, follow", page_url
    page_html = _ROBOTS_RE.sub(f'<meta name="robots" content="{robots}">', page_html, count=1)
    page_html = _CANON_RE.sub(f'<link rel="canonical" href="{html.escape(canonical)}">', page_html, count=1)
    if d.status != "index":
        page_html = strip_ads(page_html)
        if (
            d.rel not in SUPERSEDED_ROOT
            and not d.rel.startswith(("category/", "guides/"))
            and d.rel != "index.html"
            and 'class="variant-banner"' not in page_html
            and "<main" in page_html
        ):
            banner = _variant_banner(d.rel, page_html, site_url)
            page_html = re.sub(r"(<main\b[^>]*>)", lambda m: f"{m.group(1)}\n{banner}", page_html, count=1)
    return page_html


# ---------------------------------------------------------------- hashes, sitemaps


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


_LASTMOD_RE = re.compile(r"<url>\s*<loc>([^<]+)</loc>\s*<lastmod>([0-9]{4}-[0-9]{2}-[0-9]{2})", re.S)


def parse_sitemap_lastmods(xml_text: str) -> dict[str, str]:
    return {html.unescape(loc.strip()): d for loc, d in _LASTMOD_RE.findall(xml_text or "")}


def fetch_live_lastmods(site_url: str, *, timeout: float = 10.0) -> dict[str, str]:
    """GET the live sitemap.xml (read-only). Any failure -> {} (lastmod falls back to today)."""
    import urllib.request

    try:
        with urllib.request.urlopen(f"{site_url.rstrip('/')}/sitemap.xml", timeout=timeout) as resp:
            return parse_sitemap_lastmods(resp.read().decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001 - network is optional here
        return {}


@dataclass
class HashRun:
    """R-16 state for one build: lastmod = day the main-content hash last changed.

    The previous ``data/page_hashes.json`` (restored from the ``pseo-hashes-${run_id}`` cache)
    is snapshotted once, so both index-policy passes of a build compare against the same
    baseline. Cache miss (file absent) -> dates come from the live sitemap lastmod and this
    run sends 0 IndexNow URLs; cache hit -> only URLs whose hash changed are submitted.
    """

    data_dir: Path
    site_url: str
    today: date
    cache_hit: bool
    previous: dict[str, Any]
    live_lastmods: dict[str, str] = field(default_factory=dict)
    changed: set[str] = field(default_factory=set)
    indexable: set[str] = field(default_factory=set)

    @classmethod
    def begin(
        cls,
        data_dir: Path,
        site_url: str,
        *,
        today: date | None = None,
        live_fetch: bool = False,
        fetcher: Any = None,
    ) -> "HashRun":
        path = data_dir / "page_hashes.json"
        previous = _load_json(path) if path.exists() else {}
        cache_hit = bool(previous)
        live: dict[str, str] = {}
        if not cache_hit and (live_fetch or fetcher is not None):
            live = (fetcher or fetch_live_lastmods)(site_url)
        return cls(data_dir, site_url, today or today_kst(), cache_hit, previous, live)

    def dates(self, pages: dict[str, str]) -> dict[str, str]:
        path = self.data_dir / "page_hashes.json"
        store = _load_json(path)
        base = self.site_url.rstrip("/")
        out: dict[str, str] = {}
        for rel, page_html in pages.items():
            digest = hashlib.sha256(main_text(page_html).encode("utf-8")).hexdigest()[:16]
            prev = self.previous.get(rel)
            if isinstance(prev, dict) and prev.get("hash") == digest and prev.get("date"):
                out[rel] = prev["date"]
            else:
                if self.cache_hit:
                    out[rel] = self.today.isoformat()
                    self.changed.add(rel)
                else:
                    url = f"{base}/{rel}"
                    alt = f"{base}/{rel[: -len('index.html')]}" if rel.endswith("index.html") else url
                    out[rel] = self.live_lastmods.get(url) or self.live_lastmods.get(alt) or self.today.isoformat()
            store[rel] = {"hash": digest, "date": out[rel]}
        self.data_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(store, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        return out

    def indexnow_urls(self) -> list[str]:
        """Changed index URLs only; 0 on a cache miss (R-16)."""
        if not self.cache_hit:
            return []
        base = self.site_url.rstrip("/")
        rels = sorted(r for r in self.changed if r in self.indexable)
        return [f"{base}/{r[: -len('index.html')]}" if r.endswith("index.html") else f"{base}/{r}" for r in rels]


def content_dates(pages: dict[str, str], data_dir: Path, today: date) -> dict[str, str]:
    """dateModified = day the main-content hash last changed (data/page_hashes.json)."""
    path = data_dir / "page_hashes.json"
    run = HashRun(data_dir, "", today, True, _load_json(path) if path.exists() else {})
    return run.dates(pages)


def _urlset(entries: list[tuple[str, str]]) -> str:
    body = "\n".join(
        f"  <url><loc>{html.escape(u)}</loc><lastmod>{d}</lastmod></url>" for u, d in entries
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{body}\n</urlset>\n"
    )


def write_sitemaps(
    dist: Path, summary: IndexSummary, site_url: str, dates: dict[str, str], data_dir: Path, today: date
) -> None:
    base = site_url.rstrip("/")
    idx = [(f"{base}/{rel}", dates.get(rel, today.isoformat())) for rel, d in sorted(summary.decisions.items()) if d.status == "index"]
    (dist / "sitemap.xml").write_text(_urlset(idx), encoding="utf-8")
    dep_path = data_dir / "deprecated_until.json"
    until = _load_json(dep_path)
    current_noindex = {rel for rel, d in summary.decisions.items() if d.status == "noindex"}
    for rel in current_noindex:
        until.setdefault(rel, (today + timedelta(days=DEPRECATED_DAYS)).isoformat())
    until = {rel: u for rel, u in until.items() if rel in current_noindex and u >= today.isoformat()}
    dep_path.write_text(json.dumps(until, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    dep = [(f"{base}/{rel}", dates.get(rel, today.isoformat())) for rel in sorted(until)]
    (dist / "sitemap-deprecated.xml").write_text(_urlset(dep), encoding="utf-8")


# ---------------------------------------------------------------- entry point


def apply_index_policy(
    dist: Path, site_url: str, data_dir: Path, *, today: date | None = None, hash_run: HashRun | None = None
) -> IndexSummary:
    today = hash_run.today if hash_run is not None else (today or today_kst())
    files = {
        str(p.relative_to(dist)): p
        for p in sorted(dist.rglob("*.html"))
        if not (p.parent == dist and (p.name.startswith(("google", "naver")) or p.name == "status.html"))
    }
    pages = {rel: p.read_text(encoding="utf-8") for rel, p in files.items()}
    try:
        gsc = load_gsc(data_dir, site_url)
    except GscPrefixError as exc:
        # seo_audit reports the failure; the build keeps the safe default (canonical only).
        print(f"::warning title=gsc_prefix::{exc}")
        gsc = None
    summary = decide(pages, gsc)
    dates = hash_run.dates(pages) if hash_run is not None else content_dates(pages, data_dir, today)
    if hash_run is not None:
        hash_run.indexable = {rel for rel, d in summary.decisions.items() if d.status == "index"}
    base = site_url.rstrip("/")
    for rel, page_html in pages.items():
        url = f"{base}/{rel}"
        new = apply_decision(page_html, summary.decisions[rel], url, site_url)
        new = rewrite_json_ld(new, url, site_url, dates[rel])
        if new != page_html:
            files[rel].write_text(new, encoding="utf-8")
    write_sitemaps(dist, summary, site_url, dates, data_dir, today)
    (data_dir / "index_summary.json").write_text(
        json.dumps(
            {"counts": summary.counts(), "by_dir": summary.by_dir, "gsc_present": summary.gsc_present},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    target = os.environ.get("GITHUB_STEP_SUMMARY", "")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(summary.markdown())
    return summary
