"""Affiliate CTA policy (plan R-11, task P-01).

Rules implemented here (single source of truth for every affiliate box):
- One placement renders exactly one link (no duplicate CTA inside a box).
- Link resolution order: ``AFF_LINK_<CATEGORY>_<PLACEMENT>`` -> ``AFF_LINK_<CATEGORY>``
  -> one of the three Coupang fallback links.
- A Coupang link never carries a finance label (rate / insurance / loan / tax / securities ...).
- Finance CPA links (cards, loans, rentals: iryan.kr, tenping) are rendered only when both
  ``AFF_FIN_REVIEW_NO`` and ``AFF_FIN_ADVERTISER_OK=true`` are set, and then the review number
  is rendered next to the CTA. Otherwise they are dropped and the next tier is used.
- The disclosure sentence is placed above the CTA button.
- Partner/tracking IDs are never shown as text.
"""

from __future__ import annotations

import html
import os
import re
from dataclasses import dataclass
from typing import Mapping

FALLBACK_LINKS: tuple[str, str, str] = (
    "https://link.coupang.com/a/iSVpT5nClE",
    "https://link.coupang.com/a/iSVq4TcSLA",
    "https://link.coupang.com/a/iSVrev2q5s",
)
FALLBACK_LABEL = "쿠팡에서 생활용품 할인 상품 보기"
FALLBACK_TITLE = "생활비 줄이는 데 도움 되는 상품"
DISCLOSURE_KO = (
    "이 링크는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다. "
    "구매가 이 사이트 운영에 도움이 되며, 가격에는 영향이 없습니다."
)
FIN_DISCLOSURE_KO = (
    "이 링크는 제휴 광고 링크이며, 신청 시 일정액의 수수료를 받을 수 있습니다. "
    "가입 전 상품 설명서와 약관을 확인해 주세요."
)

# Finance words that must never label a Coupang link.
FIN_LABEL_RE = re.compile(
    r"금리|이자|보험|대출|주담대|대환|세무|절세|환급|증권|주식|카드|렌트|리스|IRP|ISA|예금|적금|파킹통장|연금|펀드|투자|신용"
)
FIN_CPA_DOMAINS: tuple[str, ...] = ("iryan.kr", "tenping")
COUPANG_DOMAIN = "coupang.com"

# Category -> fallback index (deterministic so the same page keeps the same link).
_FALLBACK_INDEX = {
    "SAVINGS": 0,
    "LOAN": 1,
    "REALESTATE": 1,
}


@dataclass(frozen=True)
class FinCpa:
    """A finance CPA candidate (only rendered when review env vars are present)."""

    url: str
    title: str
    label: str


@dataclass(frozen=True)
class ResolvedLink:
    href: str
    label: str
    title: str
    kind: str  # "coupang" | "custom" | "fin_cpa"
    review_no: str = ""


def _key(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_")


def is_coupang(url: str) -> bool:
    return COUPANG_DOMAIN in url.lower()


def is_fin_cpa(url: str) -> bool:
    low = url.lower()
    return any(d in low for d in FIN_CPA_DOMAINS)


def fin_cpa_allowed(env: Mapping[str, str] | None = None) -> tuple[bool, str]:
    env = os.environ if env is None else env
    review_no = (env.get("AFF_FIN_REVIEW_NO") or "").strip()
    ok = (env.get("AFF_FIN_ADVERTISER_OK") or "").strip().lower() == "true"
    return (bool(review_no) and ok), review_no


def _parse_env_link(raw: str) -> tuple[str, str]:
    """Env value is ``URL`` or ``URL|label``."""
    url, _, label = raw.partition("|")
    return url.strip(), label.strip()


def resolve(
    category: str,
    placement: str,
    *,
    fin_cpa: FinCpa | None = None,
    env: Mapping[str, str] | None = None,
) -> ResolvedLink:
    env = os.environ if env is None else env
    cat = _key(category)
    plc = _key(placement)
    allowed, review_no = fin_cpa_allowed(env)

    if fin_cpa is not None and allowed and fin_cpa.url.startswith("https://"):
        return ResolvedLink(fin_cpa.url, fin_cpa.label, fin_cpa.title, "fin_cpa", review_no)

    for name in (f"AFF_LINK_{cat}_{plc}", f"AFF_LINK_{cat}"):
        raw = (env.get(name) or "").strip()
        if not raw:
            continue
        url, label = _parse_env_link(raw)
        if not url.startswith("https://"):
            continue
        if is_fin_cpa(url):
            if not allowed:
                continue
            return ResolvedLink(url, label or "제휴 상품 조건 확인하기", FALLBACK_TITLE, "fin_cpa", review_no)
        if is_coupang(url):
            if not label or FIN_LABEL_RE.search(label):
                label = FALLBACK_LABEL
            return ResolvedLink(url, label, FALLBACK_TITLE, "coupang")
        return ResolvedLink(url, label or "제휴 상품 보기", FALLBACK_TITLE, "custom")

    idx = _FALLBACK_INDEX.get(cat, 2)
    return ResolvedLink(FALLBACK_LINKS[idx], FALLBACK_LABEL, FALLBACK_TITLE, "coupang")


def monetization_mode(env: Mapping[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    raw = (env.get("MONETIZATION_MODE") or "adsense_review").strip().lower()
    return "monetize" if raw == "monetize" else "adsense_review"


def render_box(
    category: str,
    placement: str,
    *,
    fin_cpa: FinCpa | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    if monetization_mode(env) != "monetize":
        return ""
    link = resolve(category, placement, fin_cpa=fin_cpa, env=env)
    esc = html.escape
    if link.kind == "fin_cpa":
        disclosure = f"{FIN_DISCLOSURE_KO} 심의필 번호: {esc(link.review_no)}"
    elif link.kind == "coupang":
        disclosure = DISCLOSURE_KO
    else:
        disclosure = "이 링크는 제휴 링크이며, 구매 시 일정액의 수수료를 받을 수 있습니다. 가격에는 영향이 없습니다."
    return (
        f'\n<aside class="aff-box" data-compliance="economic-disclosure" '
        f'data-aff-category="{esc(_key(category).lower())}" data-aff-placement="{esc(_key(placement).lower())}" '
        f'data-aff-kind="{link.kind}">\n'
        f'  <p class="aff-title">{esc(link.title)}</p>\n'
        f'  <p class="aff-disclosure">{disclosure}</p>\n'
        f'  <a class="btn btn-secondary aff-link" href="{esc(link.href)}" rel="sponsored nofollow noopener" '
        f'target="_blank">{esc(link.label)}</a>\n'
        f"</aside>\n"
    )


def health_check_links(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Links the LinkGuard should probe: fallbacks + finance CPA only when allowed."""
    links = {f"coupang_fallback_{i + 1}": u for i, u in enumerate(FALLBACK_LINKS)}
    allowed, _ = fin_cpa_allowed(env)
    if allowed:
        links["fin_cpa_money_card"] = MONEY_CARD.url
        links["fin_cpa_auto_rent"] = AUTO_RENT.url
    return links


# Finance CPA candidates. Neutral wording only (no "누구나·조건 없는" claims).
MONEY_CARD = FinCpa(
    url="https://iryan.kr/t8hdd04j25",
    title="머니트리카드 혜택 안내",
    label="머니트리카드 발급 조건 확인하기",
)
AUTO_RENT = FinCpa(
    url="https://iryan.kr/t8hdd04rss",
    title="신차 장기렌트 견적 비교",
    label="장기렌트 견적 조건 확인하기",
)
