"""Autonomous AdSense Approval Rejection Prevention, Self-Healing & Bounded Policy Learning Engine."""

from __future__ import annotations

import html as html_lib
import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pseo_engine.index_policy import (
    GscPrefixError,
    IndexSummary,
    PageDecision,
    apply_decision,
    load_gsc,
    main_text,
    shingles,
    jaccard,
    write_sitemaps,
)
from pseo_engine.rates import today_kst
from pseo_engine.rep_blocks import REPRESENTATIVES

try:
    import gzip
except ImportError:  # pragma: no cover
    gzip = None  # type: ignore[assignment]


PILLARS: tuple[str, ...] = (
    "editorial_depth",
    "uniqueness",
    "index_hygiene",
    "policy_cleanliness",
    "eeat_ymyl",
    "crawl_navigation",
    "ux_mobile",
    "signal_readiness",
)

POLICY_BOUNDS: dict[str, tuple[float | int, float | int]] = {
    "min_guide_chars": (1800, 3500),
    "min_rep_chars": (900, 2200),
    "warn_indexed_jaccard": (0.45, 0.72),
    "hard_indexed_jaccard": (0.62, 0.85),
    "min_indexed_pages": (20, 48),
    "max_indexed_pages_review": (40, 75),
    "readiness_threshold": (85.0, 99.0),
    "required_green_streak": (1, 14),
    "max_auto_quarantine_ratio": (0.05, 0.25),
    "quarantine_cooldown_runs": (2, 14),
    "gsc_deadweight_runs": (3, 21),
}

WEIGHT_BOUNDS: tuple[float, float] = (0.5, 2.5)

DEFAULT_PILLAR_WEIGHTS: dict[str, float] = {
    "editorial_depth": 1.4,
    "uniqueness": 1.3,
    "index_hygiene": 1.3,
    "policy_cleanliness": 1.5,
    "eeat_ymyl": 1.2,
    "crawl_navigation": 1.0,
    "ux_mobile": 0.9,
    "signal_readiness": 0.8,
}

HARD_INVARIANTS: tuple[str, ...] = (
    "block_ads_on_noindex",
    "block_affiliate_in_review",
    "auto_quarantine_enabled",
    "forbid_faqpage_ld",
)

PROTECTED_REPS: frozenset[str] = frozenset(REPRESENTATIVES.values())

DEFAULT_POLICY: dict[str, Any] = {
    "schema_version": 1,
    "policy_version": 1,
    "generation": 0,
    "updated_at_utc": "2026-12-06T00:00:00Z",
    "min_guide_chars": 2000,
    "min_rep_chars": 1100,
    "warn_indexed_jaccard": 0.58,
    "hard_indexed_jaccard": 0.78,
    "min_indexed_pages": 35,
    "max_indexed_pages_review": 65,
    "readiness_threshold": 92.0,
    "required_green_streak": 3,
    "max_auto_quarantine_ratio": 0.15,
    "quarantine_cooldown_runs": 4,
    "gsc_deadweight_runs": 7,
    "pillar_weights": dict(DEFAULT_PILLAR_WEIGHTS),
    "block_ads_on_noindex": True,
    "block_affiliate_in_review": True,
    "auto_quarantine_enabled": True,
    "forbid_faqpage_ld": True,
    "green_streak": 0,
    "adsense_approved_confirmed": False,
    "quarantine_watchlist": {},
    "gsc_zero_streak": {},
    "ema_metrics": {},
    "rejection_history": [],
    "last_rationale": "초기 V2 애드센스 승인 방어 베이스라인 정책",
}

REJECTION_PLAYBOOKS: dict[str, dict[str, Any]] = {
    "low_value_content": {
        "title": "가치가 별로 없는 콘텐츠 (Low value content)",
        "adjustments": {
            "min_guide_chars": 250,
            "min_rep_chars": 150,
            "warn_indexed_jaccard": -0.04,
            "hard_indexed_jaccard": -0.05,
            "readiness_threshold": 2.0,
            "required_green_streak": 2,
        },
        "weight_boost": {"editorial_depth": 0.2, "uniqueness": 0.2},
        "summary": "심층 콘텐츠·대표 페이지 최소 분량 기준을 높이고 유사도 임계치를 강화합니다.",
    },
    "thin_content": {
        "title": "콘텐츠 분량 부족 / 빈약한 페이지 (Thin content)",
        "adjustments": {
            "min_guide_chars": 300,
            "min_rep_chars": 200,
            "readiness_threshold": 1.5,
            "required_green_streak": 1,
        },
        "weight_boost": {"editorial_depth": 0.25},
        "summary": "색인 대상 페이지의 최소 텍스트 길이와 시각화·비교표 요구 기준을 상향합니다.",
    },
    "scaled_content": {
        "title": "대량 생성 / 프로그램식 유사 패턴 (Scaled content)",
        "adjustments": {
            "warn_indexed_jaccard": -0.05,
            "hard_indexed_jaccard": -0.06,
            "max_indexed_pages_review": -8,
            "required_green_streak": 2,
        },
        "weight_boost": {"uniqueness": 0.25, "index_hygiene": 0.2},
        "summary": "심사 중 색인 상한을 축소하고 페이지 간 n-gram 유사도 허용폭을 좁힙니다.",
    },
    "duplicate_content": {
        "title": "중복 / 유사 콘텐츠 (Duplicate content)",
        "adjustments": {
            "warn_indexed_jaccard": -0.05,
            "hard_indexed_jaccard": -0.07,
            "quarantine_cooldown_runs": 2,
        },
        "weight_boost": {"uniqueness": 0.3},
        "summary": "유사 쌍 탐지 기준과 격리 재색인 유예 기간을 보수적으로 강화합니다.",
    },
    "navigation_issue": {
        "title": "탐색 / 사이트 구조 문제 (Navigation & architecture)",
        "adjustments": {
            "readiness_threshold": 1.5,
            "required_green_streak": 1,
        },
        "weight_boost": {"crawl_navigation": 0.3, "ux_mobile": 0.15},
        "summary": "고아 페이지·깨진 링크·내부 탐색 동선 감점 가중치를 높입니다.",
    },
    "policy_violation": {
        "title": "애드센스 프로그램 정책 위반",
        "adjustments": {
            "readiness_threshold": 2.5,
            "required_green_streak": 2,
        },
        "weight_boost": {"policy_cleanliness": 0.3},
        "summary": "ads.txt·제휴 노출·인라인 스타일·광고 스크립트 격리 검증을 엄격화합니다.",
    },
    "ymyl_trust": {
        "title": "YMYL 신뢰성 / 출처·면책 불충분",
        "adjustments": {
            "min_guide_chars": 200,
            "readiness_threshold": 2.0,
        },
        "weight_boost": {"eeat_ymyl": 0.3},
        "summary": "공식 출처·면책 고지·JSON-LD dateModified 검증 가중치를 강화합니다.",
    },
    "ads_on_noindex": {
        "title": "비색인/저품질 페이지 내 광고 노출",
        "adjustments": {
            "readiness_threshold": 2.0,
            "required_green_streak": 2,
        },
        "weight_boost": {"policy_cleanliness": 0.35, "index_hygiene": 0.2},
        "summary": "noindex 페이지 광고 코드 혼입 감시를 최우선 차단 규칙으로 강화합니다.",
    },
    "under_construction": {
        "title": "구축 중 / 미완성 화면 감지",
        "adjustments": {
            "min_rep_chars": 150,
            "required_green_streak": 2,
        },
        "weight_boost": {"editorial_depth": 0.2, "ux_mobile": 0.2},
        "summary": "초기 정적 placeholder('-', '계산 중...') 및 빈 블록 검출 기준을 강화합니다.",
    },
    "language_mismatch": {
        "title": "사이트 언어 불일치 / 영문 페이지 색인 혼입",
        "adjustments": {
            "max_indexed_pages_review": -5,
            "required_green_streak": 1,
        },
        "weight_boost": {"index_hygiene": 0.25, "policy_cleanliness": 0.15},
        "summary": "한국어 단일 브랜드 색인 범위 외 영문/비대표 페이지 격리를 강화합니다.",
    },
}

_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S | re.I)
_DESC_RE = re.compile(r'<meta\s+name="description"\s+content="(.*?)"', re.S | re.I)
_ROBOTS_RE = re.compile(r'<meta\s+name="robots"\s+content="([^"]*)"', re.I)
_CANON_RE = re.compile(r'<link\s+rel="canonical"\s+href="([^"]*)"', re.I)
_LD_RE = re.compile(r'<script\s+type="application/ld\+json">(.*?)</script>', re.S | re.I)
_HREF_RE = re.compile(r'href="([^"]+)"', re.I)
_LOC_RE = re.compile(r"<loc>(.*?)</loc>", re.S | re.I)
_STYLE_NON_INS_RE = re.compile(r"<(?!ins\b)[a-zA-Z0-9:-]+\b[^>]*\sstyle=", re.I)
_OUT_RE = re.compile(r'<[^>]*(?:data-out|class="[^"]*result__value[^"]*")[^>]*>(.*?)</[^>]+>', re.S)
_PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|Lorem\s+ipsum)\b|더미\s*데이터", re.I)
_AD_CODE_RE = re.compile(r"googlesyndication|adsbygoogle|google-adsense-account|class=\"ad-slot", re.I)
_AFF_REVIEW_RE = re.compile(r'class="aff-box"|coupang\.com|ad-slot--guide', re.I)


@dataclass
class RiskFinding:
    code: str
    pillar: str
    severity: str  # critical | warning | info
    page_rel: str
    message: str
    remediation: str
    auto_healable: bool = False


@dataclass
class GuardianEvaluation:
    pillar_scores: dict[str, float]
    readiness_score: float
    findings: list[RiskFinding]
    indexed_pages: list[str]
    noindex_pages: list[str]
    canonical_pages: list[str]
    max_pairwise_jaccard: float
    top_similar_pair: tuple[str, str] | None
    min_guide_chars_observed: int
    min_rep_chars_observed: int
    gsc_present: bool
    gsc_zero_pages: list[str] = field(default_factory=list)
    monetization_mode: str = "adsense_review"

    @property
    def critical_findings(self) -> list[RiskFinding]:
        return [f for f in self.findings if f.severity == "critical"]

    @property
    def warning_findings(self) -> list[RiskFinding]:
        return [f for f in self.findings if f.severity == "warning"]


@dataclass
class GuardianDecision:
    verdict: str  # APPROVE_READY | HEALED_AND_DEPLOY | HOLD_REVIEW | BLOCK_DEPLOY
    readiness_score: float
    submission_ready: bool
    green_streak: int
    required_green_streak: int
    healed_pages: list[str]
    recommended_monetization_mode: str
    monetization_ready: bool
    monetization_reason: str
    evaluation: GuardianEvaluation
    policy_version: int
    generation: int
    rationale: str


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def verify_policy_bounds(policy: dict[str, Any]) -> None:
    """Reject any evolved or external policy that violates safety bounds or hard invariants."""
    for key, (lo, hi) in POLICY_BOUNDS.items():
        val = policy.get(key)
        if val is None or not isinstance(val, (int, float)) or isinstance(val, bool):
            raise ValueError(f"Policy parameter {key}={val!r} must be numeric")
        if not (lo <= val <= hi):
            raise ValueError(f"Policy parameter {key}={val} out of bounds [{lo}, {hi}]")

    if float(policy["warn_indexed_jaccard"]) >= float(policy["hard_indexed_jaccard"]):
        raise ValueError("warn_indexed_jaccard must be strictly less than hard_indexed_jaccard")
    if int(policy["min_indexed_pages"]) >= int(policy["max_indexed_pages_review"]):
        raise ValueError("min_indexed_pages must be strictly less than max_indexed_pages_review")

    for inv in HARD_INVARIANTS:
        if policy.get(inv) is not True:
            raise ValueError(f"Hard invariant '{inv}' must remain True")

    weights = policy.get("pillar_weights")
    if not isinstance(weights, dict):
        raise ValueError("pillar_weights must be a dict")
    w_lo, w_hi = WEIGHT_BOUNDS
    for pillar in PILLARS:
        w = weights.get(pillar)
        if w is None or not isinstance(w, (int, float)) or isinstance(w, bool) or not (w_lo <= float(w) <= w_hi):
            raise ValueError(f"Pillar weight {pillar}={w!r} out of bounds [{w_lo}, {w_hi}]")


def load_policy(data_dir: Path) -> dict[str, Any]:
    path = data_dir / "adsense_guardian_policy.json"
    policy = json.loads(json.dumps(DEFAULT_POLICY))
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                weights = {**DEFAULT_PILLAR_WEIGHTS, **(loaded.get("pillar_weights") or {})}
                policy.update(loaded)
                policy["pillar_weights"] = weights
        except (OSError, json.JSONDecodeError):
            policy = json.loads(json.dumps(DEFAULT_POLICY))
    verify_policy_bounds(policy)
    return policy


def save_policy(data_dir: Path, policy: dict[str, Any]) -> Path:
    verify_policy_bounds(policy)
    path = data_dir / "adsense_guardian_policy.json"
    _atomic_write_json(path, policy)
    return path


def load_ledger(data_dir: Path) -> list[dict[str, Any]]:
    path = data_dir / "adsense_learning_ledger.json"
    if not path.exists():
        return []
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def append_ledger(data_dir: Path, entry: dict[str, Any], *, max_entries: int = 60) -> Path:
    ledger = load_ledger(data_dir)
    ledger.insert(0, entry)
    ledger = ledger[:max_entries]
    path = data_dir / "adsense_learning_ledger.json"
    _atomic_write_json(path, ledger)
    return path


def classify_rejection_reason(raw_text: str) -> str:
    """Classify Korean or English AdSense rejection feedback into a canonical playbook code."""
    text = (raw_text or "").strip().lower()
    if any(k in text for k in ("ads_on_noindex", "noindex", "비색인")):
        return "ads_on_noindex"
    if any(k in text for k in ("대량 생성", "scaled", "programmatic", "자동 생성")):
        return "scaled_content"
    if any(k in text for k in ("중복", "복제", "duplicate", "scraped", "copied")):
        return "duplicate_content"
    if any(k in text for k in ("thin", "분량 부족", "짧은", "내용 부족", "빈약")):
        return "thin_content"
    if any(k in text for k in ("탐색", "navigation", "메뉴", "링크", "404")):
        return "navigation_issue"
    if any(k in text for k in ("ymyl", "출처", "신뢰", "면책", "eeat", "e-e-a-t")):
        return "ymyl_trust"
    if any(k in text for k in ("구축 중", "under construction", "coming soon", "미완성")):
        return "under_construction"
    if any(k in text for k in ("언어", "language", "supported language")):
        return "language_mismatch"
    if any(k in text for k in ("정책 위반", "policy violation", "program policies", "정책")):
        return "policy_violation"
    if any(k in text for k in ("가치가 별로 없는", "low value", "valueless", "value")):
        return "low_value_content"
    return "low_value_content"


def _article_text(doc: str) -> str:
    m = re.search(r'<article class="guide-article">(.*?)</article>', doc, re.S)
    chunk = m.group(1) if m else doc
    chunk = re.sub(r"<svg\b.*?</svg>", " ", chunk, flags=re.S)
    chunk = re.sub(r"<script\b.*?</script>", " ", chunk, flags=re.S)
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", chunk))).strip()


def _gz_len(data: bytes) -> int:
    if gzip is None:  # pragma: no cover
        return len(data)
    return len(gzip.compress(data))


def _resolve_internal_href(
    href: str,
    page_path: Path,
    dist_dir: Path,
    base_prefix: str,
) -> tuple[bool, str | None]:
    """Return (is_scoped, resolved_rel_path_or_None_if_missing)."""
    if not href or href.startswith(("http://", "https://", "mailto:", "tel:", "#")):
        return False, None
    target_part = href.split("#", 1)[0].split("?", 1)[0]
    if not target_part:
        return False, None
    effective_prefix = base_prefix or "/pseo-revenue-autopilot"
    if target_part.startswith("/"):
        if not target_part.startswith(effective_prefix + "/") and target_part != effective_prefix:
            return False, None
        sub = target_part[len(effective_prefix) + 1 :] if target_part != effective_prefix else ""
        if not sub or sub.endswith("/"):
            sub += "index.html"
        resolved = (dist_dir / sub).resolve()
    else:
        if target_part.endswith("/"):
            target_part += "index.html"
        resolved = (page_path.parent / target_part).resolve()
    try:
        rel = resolved.relative_to(dist_dir.resolve()).as_posix()
    except ValueError:
        return True, None
    return True, rel if resolved.exists() else None


def _is_core_protected(rel: str) -> bool:
    return (
        rel in ("index.html", "guides/index.html", "privacy.html", "disclaimer.html")
        or rel.startswith(("category/", "guides/"))
    )


def _quarantine_priority(rel: str) -> tuple[int, int, str]:
    """Lower tuple = higher protection (kept indexed); higher tuple = preferred quarantine target."""
    if _is_core_protected(rel):
        return (0, 0, rel)
    if rel in PROTECTED_REPS:
        return (1, 0, rel)
    return (2, 0, rel)


def evaluate_dist(
    dist_dir: Path,
    *,
    site_url: str,
    data_dir: Path,
    policy: dict[str, Any],
    monetization_mode: str = "adsense_review",
    adsense_client_id: str = "",
    is_sample_data: bool = False,
) -> GuardianEvaluation:
    """Evaluate generated dist/ across 8 AdSense approval readiness pillars."""
    findings: list[RiskFinding] = []
    pillar_scores: dict[str, float] = {p: 100.0 for p in PILLARS}

    def penalize(finding: RiskFinding, points: float) -> None:
        findings.append(finding)
        pillar_scores[finding.pillar] = max(0.0, pillar_scores[finding.pillar] - points)

    base_prefix = urlsplit(site_url).path.rstrip("/")
    site_prefix = site_url.rstrip("/")

    html_paths = [
        p
        for p in sorted(dist_dir.rglob("*.html"))
        if not (p.parent == dist_dir and p.name.startswith(("google", "naver")) or (p.parent == dist_dir and p.name == "status.html"))
    ]
    pages: dict[str, str] = {}
    path_map: dict[str, Path] = {}
    for p in html_paths:
        rel = p.relative_to(dist_dir).as_posix()
        pages[rel] = p.read_text(encoding="utf-8")
        path_map[rel] = p

    gsc: dict[str, tuple[int, int]] | None = None
    gsc_present = False
    try:
        gsc = load_gsc(data_dir, site_url)
        gsc_present = gsc is not None
    except GscPrefixError as exc:
        penalize(
            RiskFinding(
                code="gsc_prefix_mismatch",
                pillar="index_hygiene",
                severity="critical",
                page_rel="data/gsc_pages_pseo.csv",
                message=str(exc),
                remediation="GSC CSV 내 URL 프리픽스를 site_url과 일치시키세요.",
                auto_healable=False,
            ),
            40.0,
        )

    exempt: set[str] = {
        rel for rel, (c, i) in (gsc or {}).items() if c >= 10 or i >= 300
    }

    indexed_pages: list[str] = []
    noindex_pages: list[str] = []
    canonical_pages: list[str] = []
    robots_map: dict[str, str] = {}
    canon_map: dict[str, str] = {}

    for rel, content in pages.items():
        rm = _ROBOTS_RE.search(content)
        cm = _CANON_RE.search(content)
        robots = rm.group(1).strip() if rm else "index, follow"
        canon = cm.group(1).strip() if cm else ""
        robots_map[rel] = robots
        canon_map[rel] = canon
        is_self = canon.endswith("/" + rel) or canon == f"{site_prefix}/{rel}"
        if "noindex" in robots:
            noindex_pages.append(rel)
            if canon and not is_self:
                penalize(
                    RiskFinding(
                        code="noindex_foreign_canonical",
                        pillar="index_hygiene",
                        severity="critical",
                        page_rel=rel,
                        message=f"{rel}에 noindex와 외부 canonical({canon})이 공존합니다.",
                        remediation="noindex 페이지의 canonical을 자기 자신으로 수정하세요.",
                        auto_healable=not _is_core_protected(rel),
                    ),
                    25.0,
                )
        elif canon and not is_self:
            canonical_pages.append(rel)
        else:
            indexed_pages.append(rel)

    # 1. editorial_depth
    guide_rels = sorted(r for r in indexed_pages if r.startswith("guides/") and r != "guides/index.html")
    min_guide_obs = 0
    if len(guide_rels) < 10:
        penalize(
            RiskFinding(
                code="insufficient_guides",
                pillar="editorial_depth",
                severity="critical",
                page_rel="guides/index.html",
                message=f"색인된 심층 가이드 수가 {len(guide_rels)}편으로 최소 기준(10편) 미만입니다.",
                remediation="심층 가이드를 10편 이상 index 상태로 유지하세요.",
                auto_healable=False,
            ),
            40.0,
        )
    guide_lengths: list[int] = []
    for rel in guide_rels:
        doc = pages[rel]
        txt = _article_text(doc)
        guide_lengths.append(len(txt))
        if len(txt) < int(policy["min_guide_chars"]):
            penalize(
                RiskFinding(
                    code="thin_guide_article",
                    pillar="editorial_depth",
                    severity="critical",
                    page_rel=rel,
                    message=f"{rel} 본문 길이가 {len(txt)}자로 기준({policy['min_guide_chars']}자) 미만입니다.",
                    remediation="가이드 본문 분석·사례·체크리스트를 보강해 최소 분량을 충족하세요.",
                    auto_healable=False,
                ),
                30.0,
            )
        missing_markers = [
            m
            for m in ("<svg ", "<table", 'class="guide-checklist"', 'class="guide-faq"', 'id="sec-sources"', "data-share-bar")
            if m not in doc
        ]
        if missing_markers:
            penalize(
                RiskFinding(
                    code="guide_structure_incomplete",
                    pillar="editorial_depth",
                    severity="critical",
                    page_rel=rel,
                    message=f"{rel} 필수 심층 요소 누락: {', '.join(missing_markers)}",
                    remediation="SVG 차트·비교표·체크리스트·FAQ·출처·공유 바를 포함하세요.",
                    auto_healable=False,
                ),
                20.0,
            )
    if guide_lengths:
        min_guide_obs = min(guide_lengths)

    rep_tool_rels = [
        r
        for r in indexed_pages
        if "/" in r and not r.startswith(("guides/", "category/"))
    ]
    rep_lengths: list[int] = []
    for rel in rep_tool_rels:
        doc = pages[rel]
        mt = re.sub(r"\s+", " ", main_text(doc)).strip()
        rep_lengths.append(len(mt))
        if len(mt) < int(policy["min_rep_chars"]):
            penalize(
                RiskFinding(
                    code="thin_calculator_page",
                    pillar="editorial_depth",
                    severity="critical",
                    page_rel=rel,
                    message=f"{rel} 본문 길이가 {len(mt)}자로 기준({policy['min_rep_chars']}자) 미만입니다.",
                    remediation="심층 비교표·해설·주의사항을 보강하거나 색인에서 격리하세요.",
                    auto_healable=not _is_core_protected(rel),
                ),
                20.0,
            )
        if "data-widget=" not in doc:
            penalize(
                RiskFinding(
                    code="missing_interactive_widget",
                    pillar="editorial_depth",
                    severity="critical",
                    page_rel=rel,
                    message=f"{rel}에 인터랙티브 위젯(data-widget)이 없습니다.",
                    remediation="클라이언트 계산 위젯을 추가하거나 색인에서 격리하세요.",
                    auto_healable=not _is_core_protected(rel),
                ),
                25.0,
            )
        static_dash = False
        for raw_val in _OUT_RE.findall(doc):
            val = re.sub(r"<[^>]+>", "", raw_val).strip()
            if val == "-" or "계산 중" in val:
                static_dash = True
                break
        if static_dash or ">계산 중...<" in doc or _PLACEHOLDER_RE.search(mt):
            penalize(
                RiskFinding(
                    code="static_placeholder_detected",
                    pillar="editorial_depth",
                    severity="critical",
                    page_rel=rel,
                    message=f"{rel}에 초기 정적 '-', '계산 중...' 또는 placeholder가 남아 있습니다.",
                    remediation="초기 렌더링 시 실제 기본값 계산 결과를 즉시 표시하세요.",
                    auto_healable=not _is_core_protected(rel),
                ),
                20.0,
            )
        if "data-share-bar" not in doc:
            penalize(
                RiskFinding(
                    code="missing_share_bar",
                    pillar="editorial_depth",
                    severity="warning",
                    page_rel=rel,
                    message=f"{rel}에 결과 URL 공유 바(.share-bar)가 없습니다.",
                    remediation="대표 도구 레이아웃에 share-bar를 연결하세요.",
                    auto_healable=False,
                ),
                5.0,
            )
    min_rep_obs = min(rep_lengths) if rep_lengths else 0

    # 2. uniqueness
    seen_titles: dict[str, str] = {}
    seen_descs: dict[str, str] = {}
    for rel in indexed_pages:
        doc = pages[rel]
        tm = _TITLE_RE.search(doc)
        dm = _DESC_RE.search(doc)
        title = html_lib.unescape(tm.group(1)).strip() if tm else ""
        desc = html_lib.unescape(dm.group(1)).strip() if dm else ""
        if title:
            if title in seen_titles:
                penalize(
                    RiskFinding(
                        code="duplicate_title",
                        pillar="uniqueness",
                        severity="critical",
                        page_rel=rel,
                        message=f"{rel}의 제목이 {seen_titles[title]}와 중복됩니다: {title}",
                        remediation="페이지 고유 키워드로 title을 분리하세요.",
                        auto_healable=not _is_core_protected(rel),
                    ),
                    25.0,
                )
            else:
                seen_titles[title] = rel
        if desc:
            if desc in seen_descs:
                penalize(
                    RiskFinding(
                        code="duplicate_description",
                        pillar="uniqueness",
                        severity="critical",
                        page_rel=rel,
                        message=f"{rel}의 meta description이 {seen_descs[desc]}와 중복됩니다.",
                        remediation="고유한 meta description을 부여하세요.",
                        auto_healable=not _is_core_protected(rel),
                    ),
                    20.0,
                )
            else:
                seen_descs[desc] = rel

    compare_rels = guide_rels + rep_tool_rels
    shingle_map = {
        rel: shingles(re.sub(r"\s+", " ", main_text(pages[rel])).strip(), 5)
        for rel in compare_rels
    }
    max_j = 0.0
    top_pair: tuple[str, str] | None = None
    warn_j = float(policy["warn_indexed_jaccard"])
    hard_j = float(policy["hard_indexed_jaccard"])
    warned_pairs = 0
    for i in range(len(compare_rels)):
        a = compare_rels[i]
        sa = shingle_map[a]
        for j_idx in range(i + 1, len(compare_rels)):
            b = compare_rels[j_idx]
            sim = jaccard(sa, shingle_map[b])
            if sim > max_j:
                max_j = sim
                top_pair = (a, b)
            if sim >= hard_j:
                victim = max(a, b, key=_quarantine_priority)
                penalize(
                    RiskFinding(
                        code="near_duplicate_indexed_pair",
                        pillar="uniqueness",
                        severity="critical",
                        page_rel=victim,
                        message=f"색인 페이지 유사도 {sim:.3f} >= 상한 {hard_j:.2f}: {a} <-> {b}",
                        remediation="블록 콘텐츠를 차별화하거나 중복 측을 noindex로 격리하세요.",
                        auto_healable=not _is_core_protected(victim),
                    ),
                    35.0,
                )
            elif sim >= warn_j:
                warned_pairs += 1
                if warned_pairs <= 5:
                    penalize(
                        RiskFinding(
                            code="elevated_similarity_pair",
                            pillar="uniqueness",
                            severity="warning",
                            page_rel=b,
                            message=f"색인 페이지 유사도 주의 {sim:.3f} (경고선 {warn_j:.2f}): {a} <-> {b}",
                            remediation="비교표·사례 문구를 추가 차별화해 0.50 이하로 유지하세요.",
                            auto_healable=False,
                        ),
                        8.0,
                    )

    # 3. index_hygiene
    idx_cnt = len(indexed_pages)
    min_idx = int(policy["min_indexed_pages"])
    max_idx = int(policy["max_indexed_pages_review"])
    if idx_cnt < min_idx:
        penalize(
            RiskFinding(
                code="indexed_count_below_floor",
                pillar="index_hygiene",
                severity="critical",
                page_rel="sitemap.xml",
                message=f"색인 페이지 수({idx_cnt})가 최소 기준({min_idx})보다 적어 사이트가 빈약하게 보일 수 있습니다.",
                remediation="대표 계산기와 심층 가이드의 live data 및 unique block 상태를 확인하세요.",
                auto_healable=False,
            ),
            35.0,
        )
    elif monetization_mode == "adsense_review" and idx_cnt > max_idx:
        penalize(
            RiskFinding(
                code="indexed_count_above_review_cap",
                pillar="index_hygiene",
                severity="critical",
                page_rel="sitemap.xml",
                message=f"심사 모드 색인 페이지 수({idx_cnt})가 상한({max_idx})을 초과했습니다.",
                remediation="비대표 파생 페이지를 noindex 처리하고 큐레이션 수량을 유지하세요.",
                auto_healable=False,
            ),
            35.0,
        )

    sitemap_path = dist_dir / "sitemap.xml"
    if sitemap_path.exists():
        locs = {html_lib.unescape(u.strip()) for u in _LOC_RE.findall(sitemap_path.read_text(encoding="utf-8"))}
        expected_locs = {f"{site_prefix}/{rel}" for rel in indexed_pages}
        extra_in_sitemap = sorted(locs - expected_locs)
        missing_in_sitemap = sorted(expected_locs - locs)
        if extra_in_sitemap:
            penalize(
                RiskFinding(
                    code="sitemap_contains_nonindex",
                    pillar="index_hygiene",
                    severity="critical",
                    page_rel="sitemap.xml",
                    message=f"sitemap.xml에 비색인/불명 URL {len(extra_in_sitemap)}건 포함: {extra_in_sitemap[0]}",
                    remediation="write_sitemaps를 재실행해 sitemap.xml을 색인 대상만으로 동기화하세요.",
                    auto_healable=False,
                ),
                40.0,
            )
        if missing_in_sitemap:
            penalize(
                RiskFinding(
                    code="sitemap_missing_indexed_url",
                    pillar="index_hygiene",
                    severity="critical",
                    page_rel="sitemap.xml",
                    message=f"sitemap.xml에 색인 페이지 {len(missing_in_sitemap)}건 누락: {missing_in_sitemap[0]}",
                    remediation="sitemap.xml에 모든 index,follow 페이지를 포함하세요.",
                    auto_healable=False,
                ),
                30.0,
            )

    for rel in indexed_pages:
        doc = pages[rel]
        if rel.startswith(("en/", "en-tools/", "en-pro/")):
            penalize(
                RiskFinding(
                    code="english_variant_indexed",
                    pillar="index_hygiene",
                    severity="critical",
                    page_rel=rel,
                    message=f"한국어 핀툴랩 색인에 영문 파생 페이지({rel})가 포함되었습니다.",
                    remediation="영문 파생 페이지는 noindex, follow 및 variant-banner 상태로 격리하세요.",
                    auto_healable=True,
                ),
                30.0,
            )
        elif "/" in rel and not rel.startswith(("guides/", "category/")) and rel not in PROTECTED_REPS and rel not in exempt:
            # Allow only declared 30 curated representative tools unless exempt by GSC
            from pseo_engine.rep_blocks import REPRESENTATIVE_SET
            if rel not in REPRESENTATIVE_SET:
                penalize(
                    RiskFinding(
                        code="non_representative_indexed",
                        pillar="index_hygiene",
                        severity="critical",
                        page_rel=rel,
                        message=f"비대표 파생 페이지({rel})가 색인(index) 상태입니다.",
                        remediation="대표 30종 외 파생 페이지는 noindex, follow로 격리하세요.",
                        auto_healable=True,
                    ),
                    25.0,
                )

    for rel, doc in pages.items():
        for raw_ld in _LD_RE.findall(doc):
            try:
                obj = json.loads(raw_ld)
            except json.JSONDecodeError as exc:
                if rel in indexed_pages:
                    penalize(
                        RiskFinding(
                            code="invalid_json_ld",
                            pillar="eeat_ymyl",
                            severity="critical",
                            page_rel=rel,
                            message=f"{rel} JSON-LD 파싱 오류: {exc}",
                            remediation="구조화 데이터 JSON 문법을 수정하세요.",
                            auto_healable=not _is_core_protected(rel),
                        ),
                        25.0,
                    )
                continue
            if isinstance(obj, dict) and obj.get("@type") == "FAQPage":
                penalize(
                    RiskFinding(
                        code="forbidden_faqpage_jsonld",
                        pillar="index_hygiene",
                        severity="critical",
                        page_rel=rel,
                        message=f"{rel}에 금지된 FAQPage JSON-LD가 존재합니다.",
                        remediation="FAQPage 스키마를 제거하고 HTML 본문 FAQ만 유지하세요.",
                        auto_healable=not _is_core_protected(rel),
                    ),
                    30.0,
                )

    # 4. policy_cleanliness
    for rel in noindex_pages + canonical_pages:
        doc = pages[rel]
        if _AD_CODE_RE.search(doc):
            penalize(
                RiskFinding(
                    code="ads_on_nonindex_page",
                    pillar="policy_cleanliness",
                    severity="critical",
                    page_rel=rel,
                    message=f"비색인 페이지({rel})에 광고 스크립트 또는 슬롯이 남아 있습니다.",
                    remediation="strip_ads 또는 noindex 격리로 광고 코드를 완전히 제거하세요.",
                    auto_healable=not _is_core_protected(rel),
                ),
                40.0,
            )

    for rel, doc in pages.items():
        if monetization_mode == "adsense_review" and _AFF_REVIEW_RE.search(doc):
            penalize(
                RiskFinding(
                    code="affiliate_or_guide_ad_in_review",
                    pillar="policy_cleanliness",
                    severity="critical",
                    page_rel=rel,
                    message=f"adsense_review 모드에서 제휴 박스/쿠팡/중간 광고가 감지되었습니다: {rel}",
                    remediation="MONETIZATION_MODE=adsense_review 상태에서는 제휴 박스와 중간 광고를 비활성화하세요.",
                    auto_healable=False,
                ),
                50.0,
            )
        if _STYLE_NON_INS_RE.search(doc):
            penalize(
                RiskFinding(
                    code="non_ins_inline_style",
                    pillar="policy_cleanliness",
                    severity="critical",
                    page_rel=rel,
                    message=f"{rel}에 <ins> 외 인라인 style= 속성이 존재합니다.",
                    remediation="인라인 style= 대신 CSS 클래스를 사용하세요.",
                    auto_healable=not _is_core_protected(rel),
                ),
                20.0,
            )

    ads_txt_path = dist_dir / "ads.txt"
    if not ads_txt_path.exists():
        penalize(
            RiskFinding(
                code="missing_ads_txt",
                pillar="policy_cleanliness",
                severity="critical",
                page_rel="ads.txt",
                message="dist/ads.txt 파일이 존재하지 않습니다.",
                remediation="ads.txt 파일을 생성하세요.",
                auto_healable=False,
            ),
            35.0,
        )
    else:
        ads_txt = ads_txt_path.read_text(encoding="utf-8")
        if adsense_client_id:
            pub_id = adsense_client_id.replace("ca-", "")
            expected_line = f"google.com, {pub_id}, DIRECT, f08c47fec0942fa0"
            if expected_line not in ads_txt:
                penalize(
                    RiskFinding(
                        code="ads_txt_mismatch",
                        pillar="policy_cleanliness",
                        severity="critical",
                        page_rel="ads.txt",
                        message=f"ads.txt에 기대한 게시자 라인({expected_line})이 없습니다.",
                        remediation="ADSENSE_CLIENT_ID와 일치하는 Google publisher ID를 ads.txt에 기록하세요.",
                        auto_healable=False,
                    ),
                    40.0,
                )
        elif "google.com, pub-" not in ads_txt:
            penalize(
                RiskFinding(
                    code="adsense_id_unset_in_ads_txt",
                    pillar="policy_cleanliness",
                    severity="warning",
                    page_rel="ads.txt",
                    message="ADSENSE_CLIENT_ID 미설정 상태로 ads.txt가 플레이스홀더입니다.",
                    remediation="배포 시 GitHub Secrets의 ADSENSE_CLIENT_ID가 주입되는지 확인하세요.",
                    auto_healable=False,
                ),
                5.0,
            )

    # 5. eeat_ymyl
    for rel in indexed_pages:
        doc = pages[rel]
        if "ymyl-disclaimer" not in doc or "금융감독원" not in doc:
            penalize(
                RiskFinding(
                    code="missing_ymyl_disclaimer",
                    pillar="eeat_ymyl",
                    severity="critical",
                    page_rel=rel,
                    message=f"{rel}에 YMYL 면책 고지 또는 기본 출처가 누락되었습니다.",
                    remediation="ymyl-disclaimer 블록과 공식 출처를 추가하세요.",
                    auto_healable=not _is_core_protected(rel),
                ),
                30.0,
            )
        domain_needles: tuple[str, ...] = ()
        if rel.startswith("auto/"):
            domain_needles = ("행정안전부", "여신금융협회")
        elif rel.startswith("medical/"):
            domain_needles = ("건강보험심사평가원",)
        elif rel.startswith("life/customs-"):
            domain_needles = ("관세청",)
        elif rel.startswith("life/jw-"):
            domain_needles = ("한국은행", "법무부")
        elif rel.startswith("life/pension-"):
            domain_needles = ("국민연금공단",)
        missing_needles = [n for n in domain_needles if n not in doc]
        if missing_needles:
            penalize(
                RiskFinding(
                    code="ymyl_domain_source_missing",
                    pillar="eeat_ymyl",
                    severity="critical",
                    page_rel=rel,
                    message=f"{rel} 도메인 공식 출처 누락: {', '.join(missing_needles)}",
                    remediation="해당 분야 공식 기관 출처 표기를 보완하세요.",
                    auto_healable=not _is_core_protected(rel),
                ),
                25.0,
            )

        ld_objs: list[dict[str, Any]] = []
        for raw_ld in _LD_RE.findall(doc):
            try:
                obj = json.loads(raw_ld)
                if isinstance(obj, dict):
                    ld_objs.append(obj)
            except json.JSONDecodeError:
                pass
        ld_types = {str(o.get("@type") or "") for o in ld_objs}
        if rel.startswith("guides/") and rel != "guides/index.html":
            if "Article" not in ld_types or "BreadcrumbList" not in ld_types:
                penalize(
                    RiskFinding(
                        code="guide_schema_missing",
                        pillar="eeat_ymyl",
                        severity="critical",
                        page_rel=rel,
                        message=f"{rel}에 Article 또는 BreadcrumbList JSON-LD가 누락되었습니다.",
                        remediation="심층 가이드에 Article과 BreadcrumbList JSON-LD를 포함하세요.",
                        auto_healable=False,
                    ),
                    20.0,
                )
        elif "/" in rel and not rel.startswith(("guides/", "category/")):
            if not ({"WebApplication", "SoftwareApplication"} & ld_types) or "BreadcrumbList" not in ld_types:
                penalize(
                    RiskFinding(
                        code="tool_schema_missing",
                        pillar="eeat_ymyl",
                        severity="critical",
                        page_rel=rel,
                        message=f"{rel}에 WebApplication/SoftwareApplication 또는 BreadcrumbList JSON-LD가 누락되었습니다.",
                        remediation="대표 도구에 WebApplication/SoftwareApplication과 BreadcrumbList JSON-LD를 포함하세요.",
                        auto_healable=not _is_core_protected(rel),
                    ),
                    15.0,
                )
        for o in ld_objs:
            if o.get("@type") in ("Article", "WebApplication") and not o.get("dateModified"):
                penalize(
                    RiskFinding(
                        code="missing_date_modified",
                        pillar="eeat_ymyl",
                        severity="warning",
                        page_rel=rel,
                        message=f"{rel} 구조화 데이터에 dateModified가 누락되었습니다.",
                        remediation="rewrite_json_ld를 통해 dateModified를 유지하세요.",
                        auto_healable=False,
                    ),
                    5.0,
                )

    # 6. crawl_navigation
    required_core = ("index.html", "sitemap.xml", "robots.txt", "ads.txt", "privacy.html", "disclaimer.html", "guides/index.html")
    for core in required_core:
        if not (dist_dir / core).exists():
            penalize(
                RiskFinding(
                    code="missing_core_file",
                    pillar="crawl_navigation",
                    severity="critical",
                    page_rel=core,
                    message=f"필수 사이트 파일({core})이 dist/에 없습니다.",
                    remediation="빌드 파이프라인이 모든 핵심 파일을 출력하는지 확인하세요.",
                    auto_healable=False,
                ),
                35.0,
            )

    hub_reachable: set[str] = {"index.html", "guides/index.html"}
    for rel in indexed_pages:
        doc = pages[rel]
        p_path = path_map[rel]
        is_hub_source = rel in ("index.html", "guides/index.html") or rel.startswith("category/")
        for href in _HREF_RE.findall(doc):
            scoped, resolved_rel = _resolve_internal_href(href, p_path, dist_dir, base_prefix)
            if not scoped:
                continue
            if resolved_rel is None:
                penalize(
                    RiskFinding(
                        code="broken_internal_link",
                        pillar="crawl_navigation",
                        severity="critical",
                        page_rel=rel,
                        message=f"깨진 내부 링크: {rel} -> {href}",
                        remediation="대상 파일 경로를 수정하거나 링크를 제거하세요.",
                        auto_healable=not _is_core_protected(rel),
                    ),
                    25.0,
                )
            elif is_hub_source:
                hub_reachable.add(resolved_rel)

    for rel in compare_rels:
        if rel not in hub_reachable:
            penalize(
                RiskFinding(
                    code="orphan_indexed_page",
                    pillar="crawl_navigation",
                    severity="warning",
                    page_rel=rel,
                    message=f"색인 페이지({rel})가 홈/카테고리/가이드 허브에서 직접 연결되지 않았습니다.",
                    remediation="허브 또는 카테고리 페이지 목록에 링크를 추가해 크롤 깊이를 2클릭 이하로 유지하세요.",
                    auto_healable=False,
                ),
                10.0,
            )

    # 7. ux_mobile
    for rel in indexed_pages:
        doc = pages[rel]
        if 'name="viewport"' not in doc:
            penalize(
                RiskFinding(
                    code="missing_viewport_meta",
                    pillar="ux_mobile",
                    severity="critical",
                    page_rel=rel,
                    message=f"{rel}에 반응형 viewport 메타 태그가 없습니다.",
                    remediation="레이아웃 <head>에 viewport 메타 태그를 포함하세요.",
                    auto_healable=not _is_core_protected(rel),
                ),
                20.0,
            )
        t_cnt = len(re.findall(r"<table\b", doc))
        w_cnt = len(re.findall(r'class="[^"]*(?:table-wrap|table-scroll)', doc))
        if t_cnt > w_cnt:
            penalize(
                RiskFinding(
                    code="unwrapped_table_overflow_risk",
                    pillar="ux_mobile",
                    severity="warning",
                    page_rel=rel,
                    message=f"{rel}에 반응형 래퍼(.table-wrap/.table-scroll) 없는 <table>이 있습니다 ({t_cnt} > {w_cnt}).",
                    remediation="모든 표를 .table-wrap 또는 .table-scroll 컨테이너로 감싸세요.",
                    auto_healable=False,
                ),
                12.0,
            )

    app_js = dist_dir / "assets" / "app.js"
    if app_js.exists():
        gz = _gz_len(app_js.read_bytes())
        if gz > 18 * 1024:
            penalize(
                RiskFinding(
                    code="app_js_over_budget",
                    pillar="ux_mobile",
                    severity="warning",
                    page_rel="assets/app.js",
                    message=f"assets/app.js gzip 크기({gz}B)가 18KB 예산을 초과했습니다.",
                    remediation="위젯 번들 크기를 줄이거나 지연 로딩으로 분리하세요.",
                    auto_healable=False,
                ),
                15.0,
            )
    style_css = dist_dir / "assets" / "style.css"
    if style_css.exists():
        gz = _gz_len(style_css.read_bytes())
        if gz > 20 * 1024:
            penalize(
                RiskFinding(
                    code="style_css_over_budget",
                    pillar="ux_mobile",
                    severity="warning",
                    page_rel="assets/style.css",
                    message=f"assets/style.css gzip 크기({gz}B)가 20KB 예산을 초과했습니다.",
                    remediation="공통 CSS 규칙을 최적화하세요.",
                    auto_healable=False,
                ),
                12.0,
            )
    search_idx = dist_dir / "search-index.json"
    if search_idx.exists():
        raw_sz = search_idx.stat().st_size
        if raw_sz > 30 * 1024:
            penalize(
                RiskFinding(
                    code="search_index_over_budget",
                    pillar="ux_mobile",
                    severity="warning",
                    page_rel="search-index.json",
                    message=f"search-index.json 크기({raw_sz}B)가 30KB 예산을 초과했습니다.",
                    remediation="검색 인덱스 항목을 대표 페이지·가이드 중심으로 유지하세요.",
                    auto_healable=False,
                ),
                10.0,
            )

    # 8. signal_readiness
    if is_sample_data:
        penalize(
            RiskFinding(
                code="sample_data_active",
                pillar="signal_readiness",
                severity="warning",
                page_rel="index.html",
                message="샘플/폴백 데이터 기반 빌드입니다. 애드센스 심사 제출 전 실데이터 빌드가 필요합니다.",
                remediation="FINLIFE_API_KEY·DATA_GO_KR_API_KEY 또는 last_good 스냅샷 기반 실데이터 빌드를 실행하세요.",
                auto_healable=False,
            ),
            20.0,
        )

    gsc_zero_pages: list[str] = []
    if gsc is not None:
        tracked = [r for r in indexed_pages if "/" in r and not r.startswith(("category/",)) and r != "guides/index.html"]
        active_cnt = 0
        for rel in tracked:
            clicks, imps = gsc.get(rel, (0, 0))
            if imps > 0 or clicks > 0:
                active_cnt += 1
            else:
                gsc_zero_pages.append(rel)
        if tracked:
            active_ratio = active_cnt / len(tracked)
            if active_ratio < 0.3:
                penalize(
                    RiskFinding(
                        code="low_gsc_active_ratio",
                        pillar="signal_readiness",
                        severity="warning",
                        page_rel="data/gsc_pages_pseo.csv",
                        message=f"GSC 노출 보유 색인 페이지 비율이 {active_ratio:.0%}로 낮습니다.",
                        remediation="장기간 노출이 0인 비효율 페이지를 주기적으로 정비하세요.",
                        auto_healable=False,
                    ),
                    15.0,
                )

    weights = policy["pillar_weights"]
    weighted_sum = sum(pillar_scores[p] * float(weights[p]) for p in PILLARS)
    weight_total = sum(float(weights[p]) for p in PILLARS) or 1.0
    readiness = round(weighted_sum / weight_total, 2)

    return GuardianEvaluation(
        pillar_scores={k: round(v, 2) for k, v in pillar_scores.items()},
        readiness_score=readiness,
        findings=findings,
        indexed_pages=indexed_pages,
        noindex_pages=noindex_pages,
        canonical_pages=canonical_pages,
        max_pairwise_jaccard=round(max_j, 4),
        top_similar_pair=top_pair,
        min_guide_chars_observed=min_guide_obs,
        min_rep_chars_observed=min_rep_obs,
        gsc_present=gsc_present,
        gsc_zero_pages=gsc_zero_pages,
        monetization_mode=monetization_mode,
    )


def _quarantine_pages(
    dist_dir: Path,
    *,
    site_url: str,
    data_dir: Path,
    targets: dict[str, str],
) -> list[str]:
    """Rewrite targeted pages to noindex, follow + self-canonical + 0 ads and refresh sitemaps."""
    if not targets:
        return []
    site_prefix = site_url.rstrip("/")
    all_html = sorted(
        p
        for p in dist_dir.rglob("*.html")
        if not (p.parent == dist_dir and p.name.startswith(("google", "naver")) or (p.parent == dist_dir and p.name == "status.html"))
    )
    quarantined: list[str] = []
    decisions: dict[str, PageDecision] = {}

    for path in all_html:
        rel = path.relative_to(dist_dir).as_posix()
        doc = path.read_text(encoding="utf-8")
        directory = rel.split("/", 1)[0] if "/" in rel and not rel.startswith("category/") else ""
        if rel in targets and not _is_core_protected(rel):
            reason = targets[rel]
            dec = PageDecision(rel, directory, 0.0, "noindex", "", f"guardian_quarantine:{reason}")
            updated = apply_decision(doc, dec, f"{site_prefix}/{rel}", site_url)
            path.write_text(updated, encoding="utf-8")
            quarantined.append(rel)
            decisions[rel] = dec
            continue

        rm = _ROBOTS_RE.search(doc)
        cm = _CANON_RE.search(doc)
        robots = rm.group(1).strip() if rm else "index, follow"
        canon = cm.group(1).strip() if cm else ""
        is_self = canon.endswith("/" + rel) or canon == f"{site_prefix}/{rel}"
        if "noindex" in robots:
            status, c_to = "noindex", ""
        elif canon and not is_self:
            status = "canonical"
            c_to = canon[len(site_prefix) + 1 :] if canon.startswith(site_prefix + "/") else canon
        else:
            status, c_to = "index", ""
        decisions[rel] = PageDecision(rel, directory, 0.0, status, c_to)

    if quarantined:
        today = today_kst()
        hashes_path = data_dir / "page_hashes.json"
        dates: dict[str, str] = {}
        if hashes_path.exists():
            try:
                raw = json.loads(hashes_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    dates = {k: str(v.get("date")) for k, v in raw.items() if isinstance(v, dict) and v.get("date")}
            except (OSError, json.JSONDecodeError):
                dates = {}
        for rel in decisions:
            dates.setdefault(rel, today.isoformat())
        data_dir.mkdir(parents=True, exist_ok=True)
        write_sitemaps(dist_dir, IndexSummary(decisions=decisions), site_url, dates, data_dir, today)

    return sorted(quarantined)


def recommend_monetization_mode(
    evaluation: GuardianEvaluation,
    policy: dict[str, Any],
    *,
    current_mode: str,
) -> tuple[str, bool, str]:
    """Recommend whether site can safely operate in `monetize` or must remain in `adsense_review`."""
    threshold = float(policy["readiness_threshold"])
    req_streak = int(policy["required_green_streak"])
    green_streak = int(policy.get("green_streak", 0))

    if evaluation.critical_findings:
        codes = ", ".join(sorted({f.code for f in evaluation.critical_findings})[:4])
        return "adsense_review", False, f"치명 결함 남아 있음({codes})"
    if evaluation.readiness_score < threshold:
        return "adsense_review", False, f"준비도 점수 {evaluation.readiness_score:.1f} < 기준 {threshold:.1f}"
    if current_mode == "monetize" or (bool(policy.get("adsense_approved_confirmed")) and green_streak >= req_streak):
        return "monetize", True, "치명 결함 0건 · 승인 및 연속 안정 기준 충족"
    return (
        "adsense_review",
        False,
        f"연속 녹색 점수 {green_streak}/{req_streak} 또는 애드센스 승인 확정(adsense_approved_confirmed) 대기 중",
    )


def _update_ema(ema: dict[str, float], key: str, value: float, alpha: float = 0.3) -> float:
    prev = ema.get(key)
    nxt = round(value if prev is None else (alpha * value + (1.0 - alpha) * float(prev)), 4)
    ema[key] = nxt
    return nxt


def evolve_policy_from_run(
    data_dir: Path,
    policy: dict[str, Any],
    evaluation: GuardianEvaluation,
    *,
    verdict: str,
    healed_pages: list[str],
    dry_run: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Apply bounded self-evolution updates from evaluation metrics and persist ledger snapshot."""
    updated = json.loads(json.dumps(policy))
    rationale: list[str] = []

    ema = dict(updated.get("ema_metrics") or {})
    _update_ema(ema, "readiness_score", evaluation.readiness_score)
    _update_ema(ema, "max_pairwise_jaccard", evaluation.max_pairwise_jaccard)
    if evaluation.min_guide_chars_observed:
        _update_ema(ema, "min_guide_chars", float(evaluation.min_guide_chars_observed))
    if evaluation.min_rep_chars_observed:
        _update_ema(ema, "min_rep_chars", float(evaluation.min_rep_chars_observed))
    updated["ema_metrics"] = ema

    if verdict == "APPROVE_READY":
        updated["green_streak"] = int(updated.get("green_streak", 0)) + 1
        rationale.append(f"준비도 {evaluation.readiness_score:.1f}점 통과 (연속 {updated['green_streak']}회)")
    elif verdict in ("BLOCK_DEPLOY", "HEALED_AND_DEPLOY"):
        updated["green_streak"] = 0
        rationale.append(f"결함/격리({verdict}) 감지로 연속 녹색 스트릭 초기화")
    else:
        rationale.append("샘플 또는 대기 상태(HOLD_REVIEW)로 스트릭 유지")

    watchlist = dict(updated.get("quarantine_watchlist") or {})
    cooldown_default = int(updated["quarantine_cooldown_runs"])
    for rel in healed_pages:
        watchlist[rel] = {
            "cooldown_left": cooldown_default,
            "reason": "auto_quarantined",
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        rationale.append(f"격리 대상 등록: {rel} (쿨다운 {cooldown_default}회)")

    if verdict == "APPROVE_READY":
        for rel in list(watchlist):
            entry = dict(watchlist[rel])
            left = int(entry.get("cooldown_left", 0)) - 1
            if left <= 0:
                watchlist.pop(rel, None)
                rationale.append(f"쿨다운 만료 해제: {rel}")
            else:
                entry["cooldown_left"] = left
                watchlist[rel] = entry
    updated["quarantine_watchlist"] = watchlist

    # GSC deadweight tracking (signal_readiness)
    gsc_streak = dict(updated.get("gsc_zero_streak") or {})
    if evaluation.gsc_present:
        zero_set = set(evaluation.gsc_zero_pages)
        for rel in zero_set:
            gsc_streak[rel] = int(gsc_streak.get(rel, 0)) + 1
        for rel in list(gsc_streak):
            if rel not in zero_set:
                gsc_streak.pop(rel, None)
    updated["gsc_zero_streak"] = gsc_streak

    weights = dict(updated["pillar_weights"])
    w_lo, w_hi = WEIGHT_BOUNDS

    # Tighten uniqueness if Jaccard margin is thin
    hard_j = float(updated["hard_indexed_jaccard"])
    warn_j = float(updated["warn_indexed_jaccard"])
    if evaluation.max_pairwise_jaccard > 0 and (hard_j - evaluation.max_pairwise_jaccard) < 0.05:
        lo_w, hi_w = POLICY_BOUNDS["warn_indexed_jaccard"]
        updated["warn_indexed_jaccard"] = round(_clamp(warn_j - 0.01, float(lo_w), min(hard_j - 0.02, float(hi_w))), 4)
        weights["uniqueness"] = round(_clamp(float(weights["uniqueness"]) + 0.05, w_lo, w_hi), 3)
        rationale.append("유사도 여유폭 축소로 uniqueness 경계 보수화")

    # Tighten weights for pillars that had critical/warning findings (excluding sample_data_active)
    triggered_pillars = {
        f.pillar for f in evaluation.findings if f.code != "sample_data_active"
    }
    for pillar in sorted(triggered_pillars):
        weights[pillar] = round(_clamp(float(weights[pillar]) + 0.05, w_lo, w_hi), 3)
    if triggered_pillars:
        rationale.append(f"경고 발생 축 가중치 보강: {', '.join(sorted(triggered_pillars))}")

    # Gentle homeostasis toward defaults when consistently healthy
    req_streak = int(updated["required_green_streak"])
    if int(updated["green_streak"]) >= req_streak * 2 and not evaluation.findings:
        for p in PILLARS:
            cur_w = float(weights[p])
            base_w = float(DEFAULT_PILLAR_WEIGHTS[p])
            if cur_w > base_w:
                weights[p] = round(max(base_w, cur_w - 0.02), 3)
        rationale.append("장기 무결점 유지로 과도 상향 가중치 소폭 안정화")

    updated["pillar_weights"] = weights
    updated["generation"] = int(updated.get("generation", 0)) + 1
    updated["policy_version"] = int(updated.get("policy_version", 1)) + 1
    updated["updated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    updated["last_rationale"] = "; ".join(rationale) if rationale else "변동 없음"

    verify_policy_bounds(updated)

    if not dry_run:
        save_policy(data_dir, updated)
        append_ledger(
            data_dir,
            {
                "event": "evaluation_cycle",
                "generation": updated["generation"],
                "policy_version": updated["policy_version"],
                "timestamp_utc": updated["updated_at_utc"],
                "verdict": verdict,
                "readiness_score": evaluation.readiness_score,
                "green_streak": updated["green_streak"],
                "indexed_count": len(evaluation.indexed_pages),
                "max_pairwise_jaccard": evaluation.max_pairwise_jaccard,
                "healed_pages": healed_pages,
                "rationale": updated["last_rationale"],
                "policy_snapshot": updated,
            },
        )

    return updated, rationale


def learn_from_rejection(
    data_dir: Path,
    reason_text: str,
    *,
    affected_urls: list[str] | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Ingest a real AdSense rejection notice, tighten bounded parameters, and queue URLs for quarantine."""
    policy = load_policy(data_dir)
    code = classify_rejection_reason(reason_text)
    playbook = REJECTION_PLAYBOOKS[code]

    for key, delta in playbook["adjustments"].items():
        lo, hi = POLICY_BOUNDS[key]
        raw_val = float(policy[key]) + float(delta)
        clamped = _clamp(raw_val, float(lo), float(hi))
        policy[key] = int(round(clamped)) if isinstance(lo, int) and isinstance(hi, int) else round(clamped, 4)

    # Keep relational invariants valid after independent clamps
    if float(policy["warn_indexed_jaccard"]) >= float(policy["hard_indexed_jaccard"]):
        lo_w, hi_w = POLICY_BOUNDS["warn_indexed_jaccard"]
        policy["warn_indexed_jaccard"] = round(
            _clamp(float(policy["hard_indexed_jaccard"]) - 0.05, float(lo_w), float(hi_w)),
            4,
        )
    if int(policy["min_indexed_pages"]) >= int(policy["max_indexed_pages_review"]):
        lo_m, hi_m = POLICY_BOUNDS["min_indexed_pages"]
        policy["min_indexed_pages"] = int(_clamp(int(policy["max_indexed_pages_review"]) - 5, lo_m, hi_m))

    w_lo, w_hi = WEIGHT_BOUNDS
    weights = dict(policy["pillar_weights"])
    for pillar, boost in playbook["weight_boost"].items():
        weights[pillar] = round(_clamp(float(weights[pillar]) + float(boost), w_lo, w_hi), 3)
    policy["pillar_weights"] = weights

    watchlist = dict(policy.get("quarantine_watchlist") or {})
    registered_urls: list[str] = []
    for raw_url in affected_urls or []:
        rel = raw_url.strip().lstrip("/")
        if rel.startswith("http://") or rel.startswith("https://"):
            rel = urlsplit(rel).path.lstrip("/")
        for prefix in ("pseo-revenue-autopilot/",):
            if rel.startswith(prefix):
                rel = rel[len(prefix) :]
        if rel and not _is_core_protected(rel):
            watchlist[rel] = {
                "cooldown_left": int(policy["quarantine_cooldown_runs"]),
                "reason": f"rejection:{code}",
                "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            registered_urls.append(rel)
    policy["quarantine_watchlist"] = watchlist
    policy["green_streak"] = 0
    policy["adsense_approved_confirmed"] = False

    history = list(policy.get("rejection_history") or [])
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    history.insert(
        0,
        {
            "timestamp_utc": now_utc,
            "classified_code": code,
            "raw_reason": reason_text,
            "notes": notes,
            "affected_urls": registered_urls,
        },
    )
    policy["rejection_history"] = history[:20]
    policy["generation"] = int(policy.get("generation", 0)) + 1
    policy["policy_version"] = int(policy.get("policy_version", 1)) + 1
    policy["updated_at_utc"] = now_utc
    policy["last_rationale"] = f"반려 학습({code}): {playbook['summary']}"

    save_policy(data_dir, policy)
    append_ledger(
        data_dir,
        {
            "event": "rejection_feedback",
            "classified_code": code,
            "raw_reason": reason_text,
            "generation": policy["generation"],
            "policy_version": policy["policy_version"],
            "timestamp_utc": now_utc,
            "affected_urls": registered_urls,
            "rationale": policy["last_rationale"],
            "policy_snapshot": policy,
        },
    )
    return {
        "ok": True,
        "classified_code": code,
        "title": playbook["title"],
        "summary": playbook["summary"],
        "generation": policy["generation"],
        "policy_version": policy["policy_version"],
        "registered_urls": registered_urls,
    }


def rollback_policy(data_dir: Path, target_generation: int) -> dict[str, Any]:
    """Safely roll back policy parameters to a recorded historical generation snapshot."""
    if int(target_generation) == 0:
        restored = json.loads(json.dumps(DEFAULT_POLICY))
    else:
        ledger = load_ledger(data_dir)
        match = next(
            (e for e in ledger if int(e.get("generation", -1)) == int(target_generation) and isinstance(e.get("policy_snapshot"), dict)),
            None,
        )
        if match is None:
            raise KeyError(f"세대 {target_generation} 스냅샷을 학습 이력에서 찾을 수 없습니다.")
        restored = json.loads(json.dumps(match["policy_snapshot"]))

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    restored["updated_at_utc"] = now_utc
    restored["last_rationale"] = f"[롤백] Generation #{target_generation} 정책 스냅샷으로 안전 복원"
    save_policy(data_dir, restored)
    append_ledger(
        data_dir,
        {
            "event": "rollback",
            "target_generation": int(target_generation),
            "generation": restored["generation"],
            "policy_version": restored["policy_version"],
            "timestamp_utc": now_utc,
            "rationale": restored["last_rationale"],
            "policy_snapshot": restored,
        },
    )
    return {"ok": True, "restored_generation": int(target_generation), "policy": restored}


def run_guardian(
    dist_dir: Path,
    *,
    site_url: str,
    data_dir: Path,
    monetization_mode: str = "adsense_review",
    adsense_client_id: str = "",
    is_sample_data: bool = False,
    auto_heal: bool = True,
    persist_learning: bool = True,
) -> GuardianDecision:
    """Execute full evaluation -> self-healing quarantine -> re-evaluation -> bounded learning cycle."""
    policy = load_policy(data_dir)
    eval1 = evaluate_dist(
        dist_dir,
        site_url=site_url,
        data_dir=data_dir,
        policy=policy,
        monetization_mode=monetization_mode,
        adsense_client_id=adsense_client_id,
        is_sample_data=is_sample_data,
    )

    healed_pages: list[str] = []
    circuit_breaker_tripped = False
    if auto_heal and policy.get("auto_quarantine_enabled", True):
        quarantine_targets: dict[str, str] = {}
        for f in eval1.critical_findings:
            if f.auto_healable and not _is_core_protected(f.page_rel) and (dist_dir / f.page_rel).exists():
                quarantine_targets.setdefault(f.page_rel, f.code)

        watchlist = policy.get("quarantine_watchlist") or {}
        indexed_set = set(eval1.indexed_pages)
        for rel, meta in watchlist.items():
            if rel in indexed_set and int(meta.get("cooldown_left", 0)) > 0 and not _is_core_protected(rel):
                quarantine_targets.setdefault(rel, "watchlist_cooldown")

        if quarantine_targets:
            total_idx = len(eval1.indexed_pages)
            max_allowed = max(1, int(total_idx * float(policy["max_auto_quarantine_ratio"])))
            if len(quarantine_targets) > max_allowed or (total_idx - len(quarantine_targets)) < int(policy["min_indexed_pages"]):
                circuit_breaker_tripped = True
                eval1.findings.append(
                    RiskFinding(
                        code="quarantine_circuit_breaker",
                        pillar="index_hygiene",
                        severity="critical",
                        page_rel="sitemap.xml",
                        message=(
                            f"자율 격리 서킷 브레이커 작동: 대상 {len(quarantine_targets)}건이 "
                            f"허용 상한({max_allowed}건) 또는 최소 색인({policy['min_indexed_pages']})을 침범합니다."
                        ),
                        remediation="대규모 결함 원인을 근본 수정한 뒤 재빌드하세요.",
                        auto_healable=False,
                    )
                )
            else:
                healed_pages = _quarantine_pages(
                    dist_dir,
                    site_url=site_url,
                    data_dir=data_dir,
                    targets=quarantine_targets,
                )

    final_eval = (
        evaluate_dist(
            dist_dir,
            site_url=site_url,
            data_dir=data_dir,
            policy=policy,
            monetization_mode=monetization_mode,
            adsense_client_id=adsense_client_id,
            is_sample_data=is_sample_data,
        )
        if healed_pages
        else eval1
    )

    threshold = float(policy["readiness_threshold"])
    if final_eval.critical_findings or circuit_breaker_tripped:
        verdict = "BLOCK_DEPLOY"
    elif healed_pages:
        verdict = "HEALED_AND_DEPLOY"
    elif not is_sample_data and final_eval.readiness_score >= threshold:
        verdict = "APPROVE_READY"
    else:
        verdict = "HOLD_REVIEW"

    rationale = ""
    if persist_learning:
        policy, rationale_list = evolve_policy_from_run(
            data_dir,
            policy,
            final_eval,
            verdict=verdict,
            healed_pages=healed_pages,
            dry_run=False,
        )
        rationale = "; ".join(rationale_list)

    rec_mode, mon_ready, mon_reason = recommend_monetization_mode(
        final_eval, policy, current_mode=monetization_mode
    )
    req_streak = int(policy["required_green_streak"])
    green_streak = int(policy.get("green_streak", 0))
    submission_ready = (verdict == "APPROVE_READY") and (green_streak >= req_streak)

    return GuardianDecision(
        verdict=verdict,
        readiness_score=final_eval.readiness_score,
        submission_ready=submission_ready,
        green_streak=green_streak,
        required_green_streak=req_streak,
        healed_pages=healed_pages,
        recommended_monetization_mode=rec_mode,
        monetization_ready=mon_ready,
        monetization_reason=mon_reason,
        evaluation=final_eval,
        policy_version=int(policy["policy_version"]),
        generation=int(policy["generation"]),
        rationale=rationale or str(policy.get("last_rationale", "")),
    )


def render_guardian_markdown(decision: GuardianDecision) -> str:
    ev = decision.evaluation
    lines = [
        "## AdSense Approval Guardian Scorecard (pSEO)",
        "",
        f"- **verdict**: `{decision.verdict}`",
        f"- **readiness_score**: `{decision.readiness_score:.2f} / 100` (green streak `{decision.green_streak}/{decision.required_green_streak}`, submission_ready=`{decision.submission_ready}`)",
        f"- **policy**: gen `{decision.generation}` (v`{decision.policy_version}`)",
        f"- **indexed / noindex / max_jaccard**: `{len(ev.indexed_pages)}` / `{len(ev.noindex_pages)}` / `{ev.max_pairwise_jaccard:.3f}`",
        f"- **recommended_monetization_mode**: `{decision.recommended_monetization_mode}` ({decision.monetization_reason})",
        "",
        "| Pillar | Score |",
        "|---|---|",
    ]
    for pillar in PILLARS:
        lines.append(f"| {pillar} | {ev.pillar_scores.get(pillar, 0.0):.1f} |")
    if decision.healed_pages:
        lines += ["", "### Self-Healed Quarantined Pages"] + [f"- `{r}`" for r in decision.healed_pages]
    if ev.findings:
        lines += ["", "### Findings"]
        for f in ev.findings[:25]:
            lines.append(f"- **[{f.severity.upper()}] `{f.code}`** (`{f.page_rel}`): {f.message}")
    return "\n".join(lines) + "\n"


def write_guardian_outputs(
    data_dir: Path,
    decision: GuardianDecision,
    *,
    summary_path: str | None = None,
) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    report_path = data_dir / "adsense_guardian_report.json"
    ev = decision.evaluation
    payload = {
        "checked_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "verdict": decision.verdict,
        "readiness_score": decision.readiness_score,
        "submission_ready": decision.submission_ready,
        "green_streak": decision.green_streak,
        "required_green_streak": decision.required_green_streak,
        "healed_pages": decision.healed_pages,
        "recommended_monetization_mode": decision.recommended_monetization_mode,
        "monetization_ready": decision.monetization_ready,
        "monetization_reason": decision.monetization_reason,
        "policy_version": decision.policy_version,
        "generation": decision.generation,
        "rationale": decision.rationale,
        "pillar_scores": ev.pillar_scores,
        "indexed_count": len(ev.indexed_pages),
        "noindex_count": len(ev.noindex_pages),
        "max_pairwise_jaccard": ev.max_pairwise_jaccard,
        "top_similar_pair": list(ev.top_similar_pair) if ev.top_similar_pair else None,
        "min_guide_chars_observed": ev.min_guide_chars_observed,
        "min_rep_chars_observed": ev.min_rep_chars_observed,
        "findings": [asdict(f) for f in ev.findings],
    }
    _atomic_write_json(report_path, payload)
    target = summary_path if summary_path is not None else os.environ.get("GITHUB_STEP_SUMMARY", "")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(render_guardian_markdown(decision))
    return report_path
