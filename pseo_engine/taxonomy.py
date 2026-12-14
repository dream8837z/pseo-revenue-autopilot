"""Single source of the KO category taxonomy (plan 5.1).

CATEGORIES drives the header links, breadcrumbs, footer service links, calculator-home category
cards, category hub H1/title, search-index groups and og icons. The hub reads only the exported
copy ``assets/ds/nav_links_ko.json`` (see ``export_nav_links``).
"""

from __future__ import annotations

import json
from pathlib import Path

CATEGORIES: list[dict] = [
    {"slug": "savings", "nav_label": "예적금·투자", "h1": "예적금·투자", "icon": "piggy-bank",
     "includes": ["deposit", "saving", "invest"], "desc": "예금·적금 이자와 적립식 투자"},
    {"slug": "loan", "nav_label": "대출", "h1": "대출", "icon": "landmark",
     "includes": ["loan"], "desc": "주담대·전세대출 상환액"},
    {"slug": "salary-tax", "nav_label": "연봉·세금", "h1": "연봉·세금·퇴직금", "icon": "receipt",
     "includes": ["salary", "tax", "severance"], "desc": "실수령액·퇴직금·세금"},
    {"slug": "realestate", "nav_label": "부동산·청약", "h1": "부동산·청약", "icon": "home",
     "includes": ["apt", "realestate", "cheongyak"], "desc": "실거래가·취득세·청약 가점"},
    {"slug": "gov-support", "nav_label": "정부지원", "h1": "정부지원·창업", "icon": "hand-coins",
     "includes": ["subsidy", "startup"], "desc": "지원금 자격·창업 지원사업"},
    {"slug": "life", "nav_label": "생활·의료", "h1": "생활·의료·자동차", "icon": "heart-pulse",
     "includes": ["life", "medical", "auto"], "desc": "연금·관부가세·자동차 비용"},
    {"slug": "convert-tools", "nav_label": "변환 도구", "h1": "변환·웹도구", "icon": "repeat",
     "includes": ["convert", "tools"], "desc": "평수 변환·BMI·웹 도구"},
]

BY_SLUG = {c["slug"]: c for c in CATEGORIES}
DIR_TO_SLUG = {d: c["slug"] for c in CATEGORIES for d in c["includes"]}
EN_DIRS = ("en", "en-pro", "en-tools")

# Sub-groups inside a category hub: (directory, filename prefix) -> heading.
# Prefix "" matches the whole directory. Order = display order.
SUBGROUPS: list[tuple[str, str, str]] = [
    ("deposit", "", "정기예금"),
    ("saving", "", "적금"),
    ("invest", "dca", "적립식 투자"),
    ("invest", "avg", "주식 평단가"),
    ("loan", "mortgage", "주택담보대출"),
    ("loan", "jeonse", "전세자금대출"),
    ("salary", "", "연봉 실수령액"),
    ("severance", "", "퇴직금"),
    ("tax", "gift", "증여세"),
    ("tax", "freelance", "프리랜서 종합소득세"),
    ("tax", "capgains", "양도소득세"),
    ("apt", "", "아파트 실거래가"),
    ("realestate", "", "취득세·중개보수"),
    ("cheongyak", "", "청약 일정·가점"),
    ("subsidy", "", "지역·대상별 지원금"),
    ("startup", "", "창업 지원사업"),
    ("life", "pension", "국민연금"),
    ("life", "customs", "해외직구 관부가세"),
    ("life", "jw", "전월세 전환"),
    ("medical", "", "비급여 진료비"),
    ("auto", "", "자동차 할부·취등록세"),
    ("convert", "area", "면적(평·㎡)"),
    ("convert", "bmi", "BMI·칼로리"),
    ("convert", "margin", "마진율"),
    ("tools", "", "웹 도구"),
]

# 기준일·출처 for the .source-note under each calculator (plan 3.3).
SOURCES: dict[str, tuple[str, str]] = {
    "savings": ("금융감독원 금융상품통합비교공시", "https://finlife.fss.or.kr/"),
    "loan": ("금융감독원 금융상품통합비교공시", "https://finlife.fss.or.kr/"),
    "salary-tax": ("국세청", "https://www.nts.go.kr/"),
    "realestate": ("국토교통부 실거래가 공개시스템", "https://rt.molit.go.kr/"),
    "gov-support": ("행정안전부 보조금24", "https://www.gov.kr/portal/rcvfvrSvc/main"),
    "life": ("국민연금공단·관세청", "https://www.nps.or.kr/"),
}

PREFIX_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("auto/", "행정안전부 지방세법·여신금융협회", "https://www.wetax.go.kr/"),
    ("medical/", "건강보험심사평가원 비급여 진료비 정보", "https://www.hira.or.kr/"),
    ("life/customs-", "관세청", "https://www.customs.go.kr/"),
    ("life/jw-", "한국은행·법무부 주택임대차보호법", "https://www.bok.or.kr/"),
    ("life/pension-", "국민연금공단", "https://www.nps.or.kr/"),
    ("realestate/", "행정안전부 지방세법·국토교통부", "https://www.wetax.go.kr/"),
    ("cheongyak/", "한국부동산원 청약홈", "https://www.applyhome.co.kr/"),
    ("startup/", "창업진흥원 K-Startup", "https://www.k-startup.go.kr/"),
    ("severance/", "고용노동부", "https://www.moel.go.kr/"),
)


def source_for_rel(rel: str, cat: dict | None = None) -> tuple[str, str] | None:
    """Resolve exact YMYL official source (name, url) by page path/prefix, falling back to category."""
    clean = rel.lstrip("/")
    for prefix, name, url in PREFIX_SOURCES:
        if clean.startswith(prefix):
            return name, url
    if cat is not None:
        return SOURCES.get(cat["slug"])
    return None


def category_for_rel(rel: str) -> dict | None:
    """Category of a dist-relative path (``deposit/x.html`` or ``category/loan/index.html``)."""
    parts = rel.strip("/").split("/")
    if len(parts) >= 2 and parts[0] == "category":
        return BY_SLUG.get(parts[1])
    if len(parts) >= 2:
        slug = DIR_TO_SLUG.get(parts[0])
        return BY_SLUG.get(slug) if slug else None
    return None


def subgroup_for_rel(rel: str) -> str:
    parts = rel.strip("/").split("/")
    if len(parts) < 2:
        return ""
    directory, name = parts[0], parts[-1]
    for d, prefix, label in SUBGROUPS:
        if d == directory and name.startswith(prefix):
            return label
    return ""


def category_href(base_path: str, slug: str) -> str:
    return f"{base_path}/category/{slug}/"


def export_nav_links(base_path: str) -> list[dict]:
    return [
        {"slug": c["slug"], "nav_label": c["nav_label"], "h1": c["h1"], "icon": c["icon"],
         "href": category_href(base_path, c["slug"])}
        for c in CATEGORIES
    ]


def write_nav_links(path: Path, base_path: str) -> None:
    rows = export_nav_links(base_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "[\n" + ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n",
        encoding="utf-8",
    )
