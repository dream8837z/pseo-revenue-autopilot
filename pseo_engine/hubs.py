"""Calculator home, category hubs and search index (P-09, plan 5.1-5.3, 3.5).

Built after the first index-policy pass so the lists know which pages are index targets:
- calculator home: 7 category cards + top 4 tools per category + search; no full list, no ads
- category hub (``category/{slug}/``): intro, in-hub search, up to 6 representative cards, every
  index tool grouped by sub-group heading, noindex/canonical variants folded into '프리셋' details
- ``search-index.json`` (``{t,u,c,site,lang}``, index URLs only) + one per category
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from pathlib import Path

from pseo_engine import guides, layout, taxonomy
from pseo_engine.aff_policy import render_box

_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
_LANG_RE = re.compile(r'<html lang="([a-zA-Z-]+)"')
_ROBOTS_RE = re.compile(r'<meta name="robots" content="([^"]*)">')
_CANON_RE = re.compile(r'<link rel="canonical" href="([^"]*)">')
esc = lambda s: html.escape(str(s), quote=True)  # noqa: E731

GROUP_ALL_MAX = 12
# F-08: directories whose pages are distinct tools, not parameter presets. A page there that R-01 folds into
# the directory representative (foreign canonical, still robots index) stays findable in search.
SEARCH_DISTINCT_DIRS = {"tools"}
REP_CARDS_MAX = 6

INTROS: dict[str, str] = {
    "savings": (
        "목돈을 예금에 넣을지, 매달 적금으로 나눠 부을지, 적립식으로 투자할지 고민될 때 같은 금액으로 결과를 나란히 비교해 보세요. "
        "목돈이 이미 있으면 예금, 매달 모을 돈이면 적금 결과가 실제 상황에 가까워요. "
        "예적금 금리는 금융감독원 금융상품통합비교공시 값을 쓰고 이자소득세 15.4%를 뺀 세후 금액을 보여 드려요. "
        "우대금리 조건과 투자 수익률 변동은 계산에 넣지 않았으니 가입 전에 상품 설명서를 확인해 주세요."
    ),
    "loan": (
        "집을 사거나 전세를 구하면서 대출 금액과 기간을 정할 때 월 상환액부터 확인해 보세요. "
        "매달 같은 금액을 내고 싶다면 원리금균등, 총이자를 줄이고 싶다면 원금균등 결과를 비교하면 돼요. "
        "금리 예시는 금융감독원 금융상품통합비교공시의 주택담보대출·전세자금대출 공시값을 기준으로 해요. "
        "중도상환수수료와 DSR 한도는 은행마다 달라 계산에 넣지 않았어요."
    ),
    "salary-tax": (
        "연봉 협상이나 이직을 앞두고 실제로 통장에 들어올 금액이 궁금할 때 쓰는 계산기를 모았어요. "
        "월급은 실수령액, 퇴사 시점에는 퇴직금, 증여나 양도를 앞두고는 세금 계산기를 골라 쓰면 돼요. "
        "4대보험 요율과 세율은 국세청·국민연금공단 고시를 연도별 요율 파일로 관리하고, 확인되지 않은 값은 '확인 필요'로 표시해요. "
        "비과세 수당과 개인별 공제 항목은 단순화했으니 정확한 금액은 회사 급여 담당자나 세무사에게 확인해 주세요."
    ),
    "realestate": (
        "집을 사기 전 시세와 부대비용을 가늠할 때 실거래가, 취득세, 중개보수, 청약 가점을 한곳에서 확인해 보세요. "
        "매수를 검토 중이면 실거래가와 취득세, 청약을 준비 중이면 가점 계산기부터 보면 돼요. "
        "실거래가는 국토교통부 실거래가 공개시스템, 청약 일정은 한국부동산원 청약홈 자료를 기준으로 해요. "
        "지역별 조정대상지역 여부와 다주택 중과는 바뀔 수 있으니 계약 전에 관할 구청과 확인해 주세요."
    ),
    "gov-support": (
        "청년·신혼부부·소상공인이 받을 수 있는 지원금을 거주 지역과 대상별로 찾아볼 수 있어요. "
        "현금 지원이 필요하면 지역·대상별 지원금, 사업을 시작하려면 창업 지원사업 목록부터 보면 돼요. "
        "지원금 정보는 행정안전부 보조금24, 창업 공고는 창업진흥원 K-Startup 자료를 기준으로 정리했어요. "
        "소득 기준과 신청 기간은 공고마다 다르니 신청 전에 공식 공고문을 꼭 확인해 주세요."
    ),
    "life": (
        "노후 연금, 해외직구 세금, 병원비, 자동차 구입 비용처럼 생활 속 지출을 미리 계산해 보세요. "
        "수령 시점을 고민하면 국민연금, 직구 금액이 크면 관부가세, 차를 바꿀 때는 할부·취등록세 계산기가 맞아요. "
        "연금은 국민연금공단, 관세는 관세청, 비급여 진료비는 건강보험심사평가원 공개 자료를 기준으로 해요. "
        "개인별 가입 이력과 보험 약관에 따라 실제 금액은 달라질 수 있어요."
    ),
    "convert-tools": (
        "아파트 평수를 제곱미터로 바꾸거나 판매가 마진을 따질 때, 또는 간단한 웹 작업이 필요할 때 쓰는 도구예요. "
        "단위 변환은 면적, 판매가 계산은 마진율, 건강 관리는 BMI·칼로리 계산기를 고르면 돼요. "
        "면적은 1평 = 3.3058㎡ 기준이고, 웹 도구는 입력값을 서버로 보내지 않고 브라우저에서만 처리해요. "
        "BMI는 대한비만학회 기준을 참고한 일반 정보이며 진단을 대신하지 않아요."
    ),
}


@dataclass
class Tool:
    rel: str
    url: str
    path: str  # root-absolute path
    title: str
    status: str  # index | variant
    slug: str
    group: str
    lang: str = "ko"
    noindex: bool = False


def scan_tools(dist: Path, site_url: str) -> list[Tool]:
    bp = layout.base_path(site_url)
    base = site_url.rstrip("/")
    tools: list[Tool] = []
    for p in sorted(dist.rglob("*.html")):
        rel = str(p.relative_to(dist))
        if rel.startswith("category/"):
            continue
        cat = taxonomy.category_for_rel(rel)
        if cat is None:
            continue
        text = p.read_text(encoding="utf-8")
        tm = _TITLE_RE.search(text)
        title = html.unescape(tm.group(1)).strip() if tm else rel
        robots = (_ROBOTS_RE.search(text) or [None, ""])[1]
        canon = (_CANON_RE.search(text) or [None, ""])[1]
        url = f"{base}/{rel}"
        status = "index" if "noindex" not in robots and html.unescape(canon) == url else "variant"
        lang = ((_LANG_RE.search(text) or [None, "ko"])[1] or "ko").lower()
        tools.append(Tool(rel, url, f"{bp}/{rel}", title, status, cat["slug"], taxonomy.subgroup_for_rel(rel), lang,
                          "noindex" in robots))
    return tools


def _ordered(tools: list[Tool]) -> list[Tool]:
    from pseo_engine.rep_blocks import REPRESENTATIVES

    reps = set(REPRESENTATIVES.values())
    return sorted(tools, key=lambda t: (t.rel not in reps, t.status != "index", t.rel))


def _group_order(label: str) -> int:
    for i, (_, _, lab) in enumerate(taxonomy.SUBGROUPS):
        if lab == label:
            return i
    return len(taxonomy.SUBGROUPS)


# N-03: the hub's service index (숏폼랩 and the sibling sites, '다른 서비스' group). Root-relative: the hub serves it
# on the same origin; search.js treats a failed fetch as an empty list, so a local build without the hub still works.
HUB_SEARCH_INDEX = "/assets/ds/hub-search-index.json"


def _search_box(bp: str, index_url: str, sid: str) -> str:
    return (
        f'<div class="home-search"><div class="ygg-search" data-ygg-search data-index="{esc(index_url)}" '
        f'data-hub-index="{HUB_SEARCH_INDEX}" '
        f'data-home="{bp}/" data-synonyms="{bp}/assets/ds/search_synonyms.json">'
        f'<label for="{sid}">계산기 검색</label>'
        f'<input id="{sid}" class="ygg-search__input" type="text" placeholder="예: 연봉 실수령액, 전세대출"></div></div>'
    )


def _short(title: str, limit: int, strict: bool = False) -> str:
    t = title.replace(" | 핀툴랩", "")
    if not strict and not re.search(r"[가-힣]", t):
        limit = max(limit, 60)
    return layout._cut_words(t, limit)


_PHRASE_SEP_RE = re.compile(r"\s*(?:·|\||:|\()\s*")


def _phrase(title: str, limit: int) -> str:
    """Card description: whole phrases only, never cut mid-phrase (D9)."""
    t = title.replace(" | 핀툴랩", "").strip()
    if len(t) <= limit:
        return t
    best = ""
    for m in _PHRASE_SEP_RE.finditer(t):
        head = t[: m.start()].rstrip()
        if head and len(head) <= limit:
            best = head
    return best or t


def build_home(cfg, dist: Path, tools: list[Tool], is_sample_data: bool = False) -> str:
    bp = layout.base_path(cfg.site_url)
    cards = []
    sections = []
    for c in taxonomy.CATEGORIES:
        slug = c["slug"]
        href = f"{bp}/category/{slug}/"
        cards.append(
            # accessible name = visible content (title + desc), WCAG 2.5.3 label-in-name
            f'<a class="card card--tool" href="{href}" data-card="{slug}">'
            f'<span class="card__title">{esc(c["nav_label"])}</span>'
            f'<span class="card__desc">{esc(c["desc"])}</span></a>'
        )
        top = [t for t in _ordered([t for t in tools if t.slug == slug and t.lang == "ko"]) if t.status == "index"]
        top = sorted(top, key=lambda t: not re.search(r"[가-힣]", t.title))[:4]
        links = "".join(f'<li><a href="{esc(t.path)}">{esc(_short(t.title, 30))}</a></li>' for t in top)
        sections.append(
            f'<section class="cat-section" aria-labelledby="h-{slug}"><h2 id="h-{slug}">{esc(c["nav_label"])}</h2>'
            f'<ul class="tool-list">{links}</ul>'
            f'<a class="more-link" href="{href}">{esc(c["nav_label"])} 전체 보기</a></section>'
        )
    guide_cards = []
    for idx, gslug in enumerate(guides.HUB_FEATURED_SLUGS):
        g = guides.GUIDES_BY_SLUG[gslug]
        tid, did = f"hg-t-{idx}", f"hg-d-{idx}"
        guide_cards.append(
            f'<a class="card card--guide" href="{bp}/{esc(g.rel)}" '
            f'aria-labelledby="{tid}" aria-describedby="{did}" data-cat="{esc(g.category)}">'
            f'<span class="tag">{esc(g.tag)}</span>'
            f'<h3 class="card__title" id="{tid}">{esc(g.card_title)}</h3>'
            f'<p class="card__desc" id="{did}">{esc(g.card_desc)}</p>'
            '<span class="card__cta">가이드 보기 &rarr;</span></a>'
        )
    guides_home_sec = (
        '<section class="cat-section" id="guides-home" aria-labelledby="guides-home-h">'
        '<h2 id="guides-home-h">금융·절세 심층 가이드</h2>'
        f'<div class="guides-grid">{"".join(guide_cards)}</div>'
        f'<a class="more-link" href="{bp}/guides/index.html">심층 가이드 전체 보기</a>'
        "</section>"
    )
    body = (
        '<nav class="ygg-breadcrumb" aria-label="현재 위치"><ol><li><a href="/" data-hit>핀툴랩</a></li>'
        '<li aria-current="page">계산기 홈</li></ol><a class="bc-mobile" href="/" data-hit>&lsaquo; 핀툴랩</a></nav>'
        "<h1>카테고리별로 계산기를 찾아요</h1>"
        '<p class="intro">찾는 계산기의 카테고리를 고르거나 이름으로 검색해 보세요. 각 카테고리의 자주 쓰는 계산기 4개를 아래에 모았어요.</p>'
        + _search_box(bp, f"{bp}/search-index.json", "home-q")
        + '<div class="card-grid card-grid--compact card-list home-cats">' + "".join(cards) + "</div>"
        + "".join(sections)
        + guides_home_sec
        # F-12 / plan 5.1: English pages are not linked from the KO home (their URLs stay)
    )
    ld = [
        {"@context": "https://schema.org", "@type": "CollectionPage", "name": "카테고리별 계산기", "url": f"{cfg.site_url}/"},
    ]
    return layout.render_page(
        cfg,
        title="카테고리별 계산기 | 핀툴랩",
        description="예적금, 대출, 연봉·세금, 부동산, 정부지원, 생활, 변환 도구 계산기를 카테고리별로 찾아요.",
        canonical_url=f"{cfg.site_url}/",
        body_html=body,
        json_ld_objects=ld,
        asset_prefix="",
        raw_body=True,
        is_sample_data=is_sample_data,
        extra_scripts=f'<script src="assets/ds/search.js?v={layout.asset_v("ds/search.js")}" defer></script>',
    )


def build_category(cfg, dist: Path, cat: dict, tools: list[Tool], as_of: str) -> str:
    bp = layout.base_path(cfg.site_url)
    slug = cat["slug"]
    # KO hub groups list Korean pages only (English pages live under their EN successor sites)
    mine = _ordered([t for t in tools if t.slug == slug and t.lang == "ko"])
    groups: dict[str, list[Tool]] = {}
    for t in mine:
        groups.setdefault(t.group or cat["h1"], []).append(t)
    # representative cards: first index tool of each group (max 6)
    cards = []
    for label in sorted(groups, key=_group_order):
        idx = [t for t in groups[label] if t.status == "index"]
        if not idx or len(cards) >= REP_CARDS_MAX:
            continue
        t = idx[0]
        cards.append(
            # accessible name = visible content (title + desc), WCAG 2.5.3 label-in-name
            f'<a class="card card--tool" href="{esc(t.path)}" data-card="{esc(t.rel)}">'
            f'<span class="card__title">{esc(_short(label, 14))}</span>'
            f'<span class="card__desc">{esc(_phrase(t.title, 40))}</span></a>'
        )
    group_html = []
    for gi, label in enumerate(sorted(groups, key=_group_order)):
        items = groups[label]
        idx = [t for t in items if t.status == "index"]
        var = [t for t in items if t.status != "index"]
        li = lambda ts: "".join(f'<li><a href="{esc(t.path)}">{esc(_short(t.title, 30))}</a></li>' for t in ts)  # noqa: E731
        if len(idx) <= GROUP_ALL_MAX:
            shown, rest = idx, []
        else:
            shown, rest = idx[:4], idx[4:]
        block = f'<section class="group" aria-labelledby="g{gi}"><h2 id="g{gi}">{esc(label)}</h2>'
        if shown:
            block += f'<ul class="tool-list">{li(shown)}</ul>'
        if rest:
            block += f'<details><summary>{esc(label)} 더 보기 ({len(rest)}개)</summary><ul class="tool-list tool-list--long">{li(rest)}</ul></details>'
        if var:
            block += (
                f'<details class="presets"><summary>프리셋 {len(var)}개</summary>'
                f'<ul class="tool-list tool-list--long">{li(var)}</ul></details>'
            )
        block += "</section>"
        group_html.append(block)
    extra_guide_slugs = {
        "gov-support": ("year-end-tax-refund-guide", "freelance-tax-guide"),
        "convert-tools": ("auto-medical-customs-guide", "deposit-vs-saving-guide"),
    }
    cat_guides = [g for g in guides.GUIDES if g.category == slug]
    if not cat_guides and slug in extra_guide_slugs:
        cat_guides = [guides.GUIDES_BY_SLUG[s] for s in extra_guide_slugs[slug] if s in guides.GUIDES_BY_SLUG]
    cat_guides_html = ""
    if cat_guides:
        glinks = "".join(f'<li><a href="{bp}/{esc(g.rel)}">{esc(g.h1)}</a></li>' for g in cat_guides)
        cat_guides_html = (
            '<section class="group" aria-labelledby="cat-guides-h">'
            f'<h2 id="cat-guides-h">관련 심층 가이드</h2><ul class="tool-list">{glinks}</ul></section>'
        )
    crumb = (
        '<nav class="ygg-breadcrumb" aria-label="현재 위치"><ol><li><a href="/" data-hit>핀툴랩</a></li>'
        f'<li><a href="{bp}/" data-hit>계산기 홈</a></li><li aria-current="page">{esc(cat["nav_label"])}</li></ol>'
        f'{layout._bc_hub()}<a class="bc-mobile" href="{bp}/" data-hit>계산기 홈</a></nav>'
    )
    notes = layout.notes_html(cat, as_of, as_of, False) if slug in taxonomy.SOURCES else ""
    body = (
        crumb
        + f"<h1>{esc(cat['h1'])} 계산기</h1>"
        + f'<p class="intro" data-guide-intro>{esc(INTROS[slug])}</p>'
        + notes
        + _search_box(bp, f"{bp}/category/{slug}/search-index.json", "cat-q")
        + (f'<div class="card-grid card-list rep-cards">{"".join(cards)}</div>' if cards else "")
        + "".join(group_html)
        + cat_guides_html
        + render_box(slug, "hub")
    )
    ld = [
        {
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            "name": f"{cat['h1']} 계산기",
            "url": f"{cfg.site_url}/category/{slug}/",
        },
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "핀툴랩", "item": cfg.site_url.split("/", 3)[0] + "//" + cfg.site_url.split("/", 3)[2] + "/"},
                {"@type": "ListItem", "position": 2, "name": "계산기 홈", "item": f"{cfg.site_url}/"},
                {"@type": "ListItem", "position": 3, "name": cat["nav_label"]},
            ],
        },
    ]
    first_sentence = INTROS[slug].split(". ")[0]
    return layout.render_page(
        cfg,
        title=f"{cat['h1']} 계산기 | 핀툴랩",
        description=layout.serp_description(f"{cat['h1']} 계산기를 한곳에 모았어요. {first_sentence}."),
        canonical_url=f"{cfg.site_url}/category/{slug}/",
        body_html=body,
        json_ld_objects=ld,
        asset_prefix="../../",
        raw_body=True,
        hub_slug=slug,
        extra_scripts=f'<script src="../../assets/ds/search.js?v={layout.asset_v("ds/search.js")}" defer></script>',
        as_of=as_of,
    )


def search_rows(tools: list[Tool], bp: str) -> list[dict]:
    rows = []
    for c in taxonomy.CATEGORIES:
        rows.append({"t": f"{c['h1']} 계산기", "u": f"{bp}/category/{c['slug']}/", "c": c["nav_label"], "site": "pseo", "lang": "ko"})
    for t in _ordered(tools):
        distinct = t.rel.split("/", 1)[0] in SEARCH_DISTINCT_DIRS and not t.noindex
        if t.status != "index" and not distinct:
            continue
        rows.append(
            {"t": _short(t.title, 30), "u": t.path, "c": taxonomy.BY_SLUG[t.slug]["nav_label"], "site": "pseo", "lang": t.lang}
        )
    for g in guides.GUIDES:
        rows.append(
            {
                "t": _short(g.card_title, 30),
                "u": f"{bp}/{g.rel}",
                "c": taxonomy.BY_SLUG[g.category]["nav_label"],
                "site": "pseo",
                "lang": "ko",
            }
        )
    return rows


def _dump(rows: list[dict]) -> str:
    return "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]\n"


def build_all(cfg, dist: Path, as_of: str, is_sample_data: bool = False) -> list[str]:
    """Write home, 7 category hubs and search indexes. Returns written rel paths."""
    bp = layout.base_path(cfg.site_url)
    tools = scan_tools(dist, cfg.site_url)
    written = []
    (dist / "index.html").write_text(build_home(cfg, dist, tools, is_sample_data), encoding="utf-8")
    written.append("index.html")
    rows = search_rows(tools, bp)
    (dist / "search-index.json").write_text(_dump(rows), encoding="utf-8")
    for c in taxonomy.CATEGORIES:
        d = dist / "category" / c["slug"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(build_category(cfg, dist, c, tools, as_of), encoding="utf-8")
        (d / "search-index.json").write_text(
            _dump([r for r in rows if r["c"] == c["nav_label"] and r["lang"] == "ko"]), encoding="utf-8"
        )
        written.append(f"category/{c['slug']}/index.html")
    return written
