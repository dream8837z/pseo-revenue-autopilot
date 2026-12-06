"""Page template layer (P-07, P-08, P-13): DS shell, header/footer, breadcrumb, calculator fields.

Every generator module renders through ``render_page``; the page bodies they pass in still use the
old markup, so this layer normalises them once:
- header (.ygg-header, 7 nav_label links), skip link, theme toggle, footer (.ygg-footer)
- .ygg-breadcrumb from the page's category (taxonomy), replacing the old ``nav.breadcrumb``
- calculator first: the intro ``p.lead`` moves below the first calculator, followed by the
  .source-note / .review-note and the single ad position (.ad-slot only when a unit id exists)
- .calc fields: ``label for``, ``type=text`` + inputmode + enterkeyhint + autocomplete=off, hints
- tables wrapped in ``.table-wrap`` regions, panels renamed from ``.card`` to ``.panel``
- inline margin/padding/colour styles, emoji and em dashes removed from the body
- SERP title/description lengths (L-10, R-15)
"""

from __future__ import annotations

import html
import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pseo_engine import serp, taxonomy

BRAND = "핀툴랩"
# P-21: ?v= per shipped asset = first 10 hex of that file's own sha256 (set by generator._write_assets)
ASSET_VERSIONS: dict[str, str] = {}


# Stage 3: (bundle file under assets/, data-widget names it handles), filled by generator._write_assets
WIDGET_BUNDLES: list[tuple[str, frozenset[str]]] = []
_WIDGET_ATTR = re.compile(r'data-widget="([^"]+)"')


def asset_v(name: str) -> str:
    return ASSET_VERSIONS.get(name, "0")


def og_image_meta(cfg: Any, key: str) -> str:
    """P-20: og:image / twitter:image for Korean pages when static/og/<key>.jpg was built (scripts/build_og.py)."""
    if not key or not (cfg.dist_dir.parent / "static" / "og" / f"{key}.jpg").exists():
        return ""
    url = f"{cfg.site_url.rstrip('/')}/og/{key}.jpg"
    return (f'<meta property="og:image" content="{_esc(url)}"><meta property="og:image:width" content="1200">'
            f'<meta property="og:image:height" content="630"><meta name="twitter:image" content="{_esc(url)}">')


def widget_scripts(body: str, asset_prefix: str) -> str:
    """Deferred <script> tags for the widget bundles this page needs (after app.js, original order)."""
    present = set(_WIDGET_ATTR.findall(body))
    if not present:
        return ""
    return "".join(
        f'<script src="{_esc(asset_prefix)}assets/{name}?v={asset_v(name)}" defer></script>\n'
        for name, names in WIDGET_BUNDLES
        if names & present
    )


BRAND_EN = "FinToolLab"
TITLE_MAX_KO = 30
TITLE_MAX_EN = 60
DESC_MAX_KO = 80
DESC_MAX_EN = 155

_esc = lambda s: html.escape(str(s), quote=True)  # noqa: E731

EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿\U0001F000-\U0001F2FF️]")
_OLD_CRUMB_RE = re.compile(r'<nav class="breadcrumb">(.*?)</nav>\s*', re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_LEAD_RE = re.compile(r'<p class="lead">.*?</p>\s*', re.S)
_H1_RE = re.compile(r"<h1>(.*?)</h1>", re.S)
_FIELD_RE = re.compile(
    r'<div class="field">\s*<label>(?P<label>.*?)</label>\s*<(?P<tag>input|select|textarea)\b(?P<attrs>[^>]*)>',
    re.S,
)
_STYLE_RE = re.compile(r'\sstyle="([^"]*)"')
_SECTION_TAG_RE = re.compile(r"<(/?)section\b", re.I)

# Quick-select chips (plan 3.3 .chip): widget -> input name -> [(label, value)]
CHIPS: dict[tuple[str, str], list[tuple[str, Any]]] = {
    ("deposit-calc", "principal"): [("1천만", 10_000_000), ("5천만", 50_000_000), ("1억", 100_000_000)],
    ("saving-calc", "monthly"): [("30만", 300_000), ("50만", 500_000), ("100만", 1_000_000)],
    ("loan-calc", "principal"): [("1억", 100_000_000), ("3억", 300_000_000), ("5억", 500_000_000)],
    # F-01: the term field is in months; year chips set 120/240/360 so '30년' is never read as 30 months
    ("loan-calc", "months"): [("10년", 120), ("20년", 240), ("30년", 360)],
    ("salary-calc", "salary"): [("3천만", 30_000_000), ("5천만", 50_000_000), ("7천만", 70_000_000)],
    ("severance-calc", "monthly"): [("250만", 2_500_000), ("350만", 3_500_000), ("500만", 5_000_000)],
    ("severance-calc", "years"): [("3년", 3), ("5년", 5), ("10년", 10)],
    ("gift-tax-calc", "amount"): [("1억", 100_000_000), ("3억", 300_000_000), ("5억", 500_000_000)],
    ("freelance-tax-calc", "revenue"): [("3천만", 30_000_000), ("5천만", 50_000_000), ("8천만", 80_000_000)],
    ("capgains-calc", "gain"): [("5천만", 50_000_000), ("1억", 100_000_000), ("3억", 300_000_000)],
    ("realestate-calc", "price"): [("5억", 500_000_000), ("9억", 900_000_000), ("12억", 1_200_000_000)],
    ("kr-dca-calc", "monthly"): [("30만", 300_000), ("100만", 1_000_000), ("200만", 2_000_000)],
    ("stock-avg-calc", "p2"): [("1만", 10_000), ("2만", 20_000), ("5만", 50_000)],
    ("pension-calc", "monthly"): [("250만", 2_500_000), ("350만", 3_500_000), ("500만", 5_000_000)],
    ("customs-calc", "usd"): [("$150", 150), ("$200", 200), ("$500", 500)],
    ("jeonse-wolse-calc", "deposit_diff"): [("5천만", 50_000_000), ("1억", 100_000_000), ("2억", 200_000_000)],
    ("auto-calc", "price"): [("2천만", 20_000_000), ("3천만", 30_000_000), ("5천만", 50_000_000)],
    ("pyeong-conv-calc", "m2"): [("59㎡", 59), ("84㎡", 84), ("114㎡", 114)],
    ("bmi-tdee-calc", "cm"): [("165cm", 165), ("172cm", 172), ("178cm", 178)],
    ("silson-calc", "noncovered"): [("10만", 100_000), ("30만", 300_000), ("60만", 600_000)],
}

_SUCCESSOR_DEFAULT = {
    "en": ("WealthStack", "/passive-income-microsaas-autopilot/", "Savings and dividend calculators"),
    "en-pro": ("WealthStack", "/passive-income-microsaas-autopilot/", "Savings and dividend calculators"),
    "en-tools": ("ToolForge", "/devtool-ai-utility-autopilot/", "Format and decode developer data"),
}
SUCCESSOR_MAP_PATH = Path(__file__).resolve().parents[1] / "data" / "en_successor_map.json"


def load_successor_map(path: Path = SUCCESSOR_MAP_PATH) -> dict[str, tuple[str, str, str]]:
    """P-16: data/en_successor_map.json (dir -> successor card); falls back to the built-in map."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        out = {
            k: (v["name"], v["href"], v["line"])
            for k, v in raw.items()
            if not k.startswith("_") and isinstance(v, dict)
        }
        return out or dict(_SUCCESSOR_DEFAULT)
    except (OSError, ValueError, KeyError, TypeError):
        return dict(_SUCCESSOR_DEFAULT)


SUCCESSOR = load_successor_map()

ICON_MOON = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" '
    'aria-hidden="true"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>'
)

HEAD_THEME_JS = (
    "<script>(function(){try{var o=localStorage.getItem('mpl-theme');"
    "if(o&&!localStorage.getItem('ygg-theme'))localStorage.setItem('ygg-theme',o);"
    "var s=localStorage.getItem('ygg-theme');if(s)document.documentElement.setAttribute('data-theme',s);}catch(e){}})();</script>"
)


# ---------------------------------------------------------------- text helpers


def base_path(site_url: str) -> str:
    return urlsplit(site_url).path.rstrip("/")


def rel_from_url(url: str, site_url: str) -> str:
    base = site_url.rstrip("/") + "/"
    return url[len(base):] if url.startswith(base) else url.rsplit("/", 1)[-1]


def lang_for_rel(rel: str) -> str:
    return "en" if rel.split("/", 1)[0] in taxonomy.EN_DIRS else "ko"


def _cut_words(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ·,:-&|")


def serp_title(title: str, lang: str = "ko") -> str:
    """L-10: KO <= 30, EN <= 60; no '& YYYY ... 비교' suffix, no em dash, parentheses <= 1."""
    t = html.unescape(title).replace("—", "·").strip()
    t = EMOJI_RE.sub("", t)
    t = re.sub(r"\s+&\s+(?:\d{4}\s+)?[^|]*?(비교|총정리|정리)\b.*$", "", t)
    limit = TITLE_MAX_EN if lang == "en" else TITLE_MAX_KO
    if len(t) > limit:
        t = re.split(r"\s+(?:&|\||—|-|:)\s+", t)[0]
    if len(t) > limit or t.count("(") > 1:
        t = re.sub(r"\s*\([^)]*\)", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    return _cut_words(t, limit)


def serp_description(desc: str, lang: str = "ko") -> str:
    d = re.sub(r"\s+", " ", html.unescape(desc).replace("—", ",")).strip()
    d = EMOJI_RE.sub("", d)
    limit = DESC_MAX_EN if lang == "en" else DESC_MAX_KO
    if len(d) <= limit:
        return d
    out = ""
    for sent in re.split(r"(?<=[.!?])\s+", d):
        if len(out) + len(sent) + (1 if out else 0) > limit:
            break
        out = f"{out} {sent}".strip()
    return out or _cut_words(d, limit - 1)


def heading_text(text: str) -> str:
    t = re.sub(r"\s+&amp;\s+(?:\d{4}\s+)?[^<]*?(비교|총정리|정리)\b.*$", "", text)
    t = re.sub(r"\s+&\s+(?:\d{4}\s+)?[^<]*?(비교|총정리|정리)\b.*$", "", t)
    return t.replace("—", "·")


def _crumb_label(inner: str) -> str:
    parts = re.split(r"›|&rsaquo;", inner)
    return html.unescape(_TAG_RE.sub("", parts[-1])).strip()


# ---------------------------------------------------------------- body transforms


def _section_end(body: str, start: int) -> int:
    depth = 0
    for m in _SECTION_TAG_RE.finditer(body, start):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            close = body.find(">", m.end())
            return close + 1
    return len(body)


def _field_kind(label: str, attrs: str) -> str:
    low = label.lower() + " " + attrs.lower()
    name = re.search(r'name="([^"]+)"', attrs)
    nm = name.group(1).lower() if name else ""
    step = re.search(r'step="([0-9.]+)"', attrs)
    if "%" in label or nm in {"rate", "apr", "churn", "quality", "duty_pct", "ltv"} or (step and "." in step.group(1)):
        return "rate"
    if "원" in label or "usd" in low or "$" in label or nm in {"principal", "monthly", "salary", "price"}:
        return "money"
    if any(k in label for k in ("개월", "년", "Month", "Year")):
        return "period"
    return "count"


def _unit_hint(label: str) -> tuple[str, str]:
    m = re.search(r"\s*\(([^)]*)\)\s*$", label)
    if not m:
        return label, ""
    return label[: m.start()].strip(), m.group(1).strip()


# F-11: money fields where 0 is a real answer (no deduction, no down payment, nothing paid yet). Every other
# amount must be greater than 0, otherwise calc.js shows the field error and the widget result reads '—'.
ZERO_OK: set = {"nontax", "deduction", "down", "initial", "covered", "noncovered", "deposit_diff",
                ("usd-compound-calc", "monthly")}
# fields a widget reads only for part of its result (the pyeong conversion needs no price)
OPTIONAL: set = {("apt-pyeong-calc", "price_eok")}


class _FieldRewriter:
    def __init__(self, prefix: str, lang: str):
        self.n = 0
        self.prefix = prefix
        self.lang = lang
        self.widget = ""

    def __call__(self, m: re.Match) -> str:
        self.n += 1
        fid = f"{self.prefix}{self.n}"
        label_html, tag, attrs = m.group("label"), m.group("tag"), m.group("attrs")
        label_txt = html.unescape(_TAG_RE.sub("", label_html))
        attrs = re.sub(r'\sid="[^"]*"', "", attrs)
        hint = ""
        if tag == "input" and re.search(r'type="number"', attrs):
            kind = _field_kind(label_txt, attrs)
            mode = "decimal" if kind == "rate" else "numeric"
            period = ""
            if kind == "period":
                # F-01: calc.js reads '30년' / '18개월' against the field's own unit and checks its range
                unit = "month" if any(k in label_txt for k in ("개월", "Month")) else "year"
                period = f' data-unit="{unit}"'
                for bound in ("min", "max"):
                    bm = re.search(rf'\s{bound}="([0-9.]+)"', attrs)
                    if bm:
                        period += f' data-{bound}="{bm.group(1)}"'
            nm = re.search(r'name="([^"]+)"', attrs)
            if kind == "money" and nm and (nm.group(1) in ZERO_OK or (self.widget, nm.group(1)) in ZERO_OK):
                period += " data-zero-ok"  # F-11: an optional amount (deduction, down payment) may be 0
            if nm and (self.widget, nm.group(1)) in OPTIONAL:
                period += " data-optional"  # F-11: may stay empty; the widget shows what it can without it
            attrs = re.sub(r'\s(type|step|min|max)="[^"]*"', "", attrs)
            attrs = (
                f' type="text" inputmode="{mode}" enterkeyhint="done" autocomplete="off" data-kind="{kind}"{period}'
                + attrs
            )
            main, unit = _unit_hint(label_txt)
            if unit:
                label_html = _esc(main)
                hint = f"단위: {unit}" if self.lang == "ko" else f"Unit: {unit}"
                if self.lang == "ko" and kind == "period" and 'data-unit="month"' in period:
                    hint = "개월 수 또는 30년처럼 입력"  # N-02: a bare '30' is 30 months; say how to type years
            attrs += f' aria-describedby="{fid}-hint"' if hint else ""
        out = f'<div class="field"><label for="{fid}">{label_html}</label><{tag} id="{fid}"{attrs}>'
        if hint:
            out = out.replace(f'<{tag} id="{fid}"', f'<{tag} id="{fid}"', 1)
            out += f'<p class="hint" id="{fid}-hint">{_esc(hint)}</p>'
        return out


def _move_hint_after_control(body: str) -> str:
    """The rewriter appends the hint right after the opening <input> (void) - fine for inputs.
    For select/textarea there is no unit hint, so nothing to move."""
    return body


def _chips_html(widget: str, name: str, fid: str) -> str:
    vals = CHIPS.get((widget, name))
    if not vals:
        return ""
    btns = "".join(
        f'<button type="button" class="chip" data-chip-for="{fid}" data-value="{v}">{_esc(lbl)}</button>' for lbl, v in vals
    )
    return f'<div class="chips" role="group" aria-label="빠른 선택">{btns}</div>'


def _rewrite_fields(body: str, lang: str) -> str:
    rw = _FieldRewriter("f", lang)
    out = []
    pos = 0
    for wm in re.finditer(r'<section class="[^"]*" data-widget="([^"]+)"', body):
        pass
    # chips need the widget name: walk widget sections in order
    def sub_in(segment: str, widget: str) -> str:
        rw.widget = widget

        def repl(m: re.Match) -> str:
            res = rw(m)
            name = re.search(r'name="([^"]+)"', m.group("attrs"))
            if name:
                chips = _chips_html(widget, name.group(1), f"f{rw.n}")
                if chips:
                    res += chips
            return res

        res = _FIELD_RE.sub(repl, segment)
        rw.widget = ""
        return res

    for wm in re.finditer(r'<section\b[^>]*data-widget="([^"]+)"[^>]*>', body):
        if wm.start() < pos:
            continue
        out.append(_FIELD_RE.sub(rw, body[pos : wm.start()]))
        end = _section_end(body, wm.start())
        out.append(sub_in(body[wm.start() : end], wm.group(1)))
        pos = end
    out.append(_FIELD_RE.sub(rw, body[pos:]))
    return "".join(out)


def _clean_style(m: re.Match) -> str:
    """B1: authored body markup never keeps an inline style (not even part of one). Colours come from
    pseo.css token classes only, so light and dark themes keep their contrast; scripts set runtime state."""
    return ""


def _wrap_tables(body: str, lang: str) -> str:
    label = "표" if lang == "ko" else "Table"

    def repl(m: re.Match) -> str:
        table = m.group(0)
        head = re.search(r"<tr>(.*?)</tr>", table, re.S)
        cols = len(re.findall(r"<t[hd]\b", head.group(1))) if head else 0
        cls = "table-wrap" + (" table-wrap--wide" if cols >= 4 else "")
        return f'<div class="{cls}" tabindex="0" role="region" aria-label="{label}">{table}</div>'

    return re.sub(r"<table\b.*?</table>", repl, body, flags=re.S)


def transform_body(body: str, *, lang: str) -> str:
    body = re.sub(r'class="card"(?=[\s>])', 'class="panel"', body)
    body = re.sub(r'class="card ', 'class="panel ', body)
    body = body.replace('class="btn-cta"', 'class="btn btn-secondary"').replace(
        "class='btn-cta'", "class='btn btn-secondary'"
    )
    body = _STYLE_RE.sub(_clean_style, body)
    body = _rewrite_fields(body, lang)
    body = _wrap_tables(body, lang)
    body = EMOJI_RE.sub("", body)
    body = body.replace(" — ", ", ").replace("—", "·")
    body = _H1_RE.sub(lambda m: f"<h1>{heading_text(m.group(1))}</h1>", body, count=1)
    body = re.sub(r"<(h[23])>(.*?)</\1>", lambda m: f"<{m.group(1)}>{m.group(2).replace('—', '·')}</{m.group(1)}>", body)
    return body


# ---------------------------------------------------------------- shell pieces


def header_html(bp: str, current_slug: str | None, lang: str) -> str:
    if lang == "en":
        return (
            '<a class="skip-link" href="#main">Skip to content</a>\n<header class="ygg-header">\n'
            f'  <a class="ygg-logo" href="{bp}/">{BRAND_EN}</a>\n'
            '  <nav class="ygg-nav" aria-label="Main"><ul role="list">'
            '<li><a href="/passive-income-microsaas-autopilot/">Calculators</a></li>'
            '<li><a href="/devtool-ai-utility-autopilot/">Developer tools</a></li>'
            '<li><a href="/" hreflang="ko-KR">한국어(핀툴랩)</a></li></ul></nav>\n'
            f'  <button type="button" class="theme-toggle" aria-label="Dark mode" aria-pressed="false">{ICON_MOON}</button>\n'
            "</header>"
        )
    items = []
    for c in taxonomy.CATEGORIES:
        cur = ""
        if c["slug"] == current_slug:
            cur = ' aria-current="page"' if current_slug and _is_hub_page else ' aria-current="true"'
        items.append(f'<li><a href="{bp}/category/{c["slug"]}/"{cur}>{_esc(c["nav_label"])}</a></li>')
    label = "다크 모드" if lang == "ko" else "Dark mode"
    return (
        '<a class="skip-link" href="#main">' + ("본문 바로가기" if lang == "ko" else "Skip to content") + "</a>\n"
        '<header class="ygg-header">\n'
        f'  <a class="ygg-logo" href="/">{BRAND}</a>\n'
        '  <nav class="ygg-nav" aria-label="주요 카테고리"><ul role="list">' + "".join(items) + "</ul></nav>\n"
        f'  <button type="button" class="theme-toggle" aria-label="{label}" aria-pressed="false">{ICON_MOON}</button>\n'
        "</header>"
    )


_is_hub_page = False  # set per render (category hub pages mark their own link as "page")


def _bc_hub() -> str:
    """F-13: below 768px the header is not sticky (plan 3.3), so the one-line mobile crumb starts at the hub:
    '핀툴랩 › {parent}'. Both links keep the 44px hit area (data-hit); the separator is decorative."""
    return f'<a class="bc-mobile" href="/" data-hit>{BRAND}</a><span class="bc-mobile bc-sep" aria-hidden="true">&rsaquo;</span>'


def breadcrumb_html(bp: str, cat: dict | None, current: str, lang: str, rel: str = "") -> str:
    home = f"{bp}/"
    if rel.startswith("guides/"):
        ghref = f"{bp}/guides/index.html"
        if rel == "guides/index.html":
            return (
                '<nav class="ygg-breadcrumb" aria-label="현재 위치">'
                f'<ol><li><a href="/" data-hit>{BRAND}</a></li><li><a href="{home}" data-hit>계산기 홈</a></li>'
                f'<li aria-current="page">{_esc(current)}</li></ol>'
                f'{_bc_hub()}<a class="bc-mobile" href="{home}" data-hit>계산기 홈</a></nav>'
            )
        return (
            '<nav class="ygg-breadcrumb" aria-label="현재 위치">'
            f'<ol><li><a href="/" data-hit>{BRAND}</a></li><li><a href="{home}" data-hit>계산기 홈</a></li>'
            f'<li><a href="{ghref}" data-hit>심층 가이드</a></li><li aria-current="page">{_esc(current)}</li></ol>'
            f'{_bc_hub()}<a class="bc-mobile" href="{ghref}" data-hit>심층 가이드</a></nav>'
        )
    if cat is None:
        if lang == "en":
            return (
                '<nav class="ygg-breadcrumb" aria-label="Breadcrumb">'
                f'<ol><li><a href="{home}" data-hit>{BRAND_EN}</a></li><li aria-current="page">{_esc(current)}</li></ol>'
                f'<a class="bc-mobile" href="{home}" data-hit>&lsaquo; {BRAND_EN}</a></nav>'
            )
        return (
            '<nav class="ygg-breadcrumb" aria-label="현재 위치">'
            f'<ol><li><a href="/" data-hit>{BRAND}</a></li><li><a href="{home}" data-hit>계산기 홈</a></li>'
            f'<li aria-current="page">{_esc(current)}</li></ol>'
            f'{_bc_hub()}<a class="bc-mobile" href="{home}" data-hit>계산기 홈</a></nav>'
        )
    chref = f"{bp}/category/{cat['slug']}/"
    return (
        '<nav class="ygg-breadcrumb" aria-label="현재 위치">'
        f'<ol><li><a href="/" data-hit>{BRAND}</a></li><li><a href="{home}" data-hit>계산기 홈</a></li>'
        f'<li><a href="{chref}" data-hit>{_esc(cat["nav_label"])}</a></li><li aria-current="page">{_esc(current)}</li></ol>'
        f'{_bc_hub()}<a class="bc-mobile" href="{chref}" data-hit>{_esc(cat["nav_label"])}</a></nav>'
    )


def footer_html(bp: str, lang: str, as_of: str) -> str:
    if lang == "en":
        # P-16: English layout, single-brand FinToolLab, zero lang="ko"
        return (
            '<footer class="ygg-footer">\n'
            '  <nav aria-labelledby="ft-svc"><h2 id="ft-svc">Calculators</h2><ul>'
            f'<li><a href="{bp}/">{BRAND_EN} Calculators</a></li>'
            f'<li><a href="{bp}/guides/index.html">{BRAND_EN} Guides</a></li></ul></nav>\n'
            '  <nav class="ft-info" aria-labelledby="ft-info"><h2 id="ft-info">Site info</h2><ul>'
            '<li><a href="/about.html">About</a></li><li><a href="/contact.html">Contact</a></li>'
            '<li><a href="/privacy.html">Privacy</a></li></ul></nav>\n'
            '  <p>Some links are affiliate links and we may earn a commission.</p>\n'
            f'  <p class="ymyl-disclaimer">Estimates only, not financial advice. Reviewed {_esc(as_of)}</p>\n'
            "</footer>"
        )
    svc = "".join(
        f'<li><a href="{bp}/category/{c["slug"]}/">{_esc(c["nav_label"])}</a></li>' for c in taxonomy.CATEGORIES
    )
    svc += f'<li><a href="{bp}/guides/index.html">심층 가이드</a></li>'
    info = (
        '<li><a href="/about.html">소개</a></li><li><a href="/contact.html">문의</a></li>'
        '<li><a href="/privacy.html">개인정보처리방침</a></li><li><a href="/about.html#disclaimer">면책</a></li>'
    )
    return (
        '<footer class="ygg-footer" lang="ko">\n'
        f'  <nav aria-labelledby="ft-svc"><h2 id="ft-svc">서비스</h2><ul>{svc}</ul></nav>\n'
        f'  <nav class="ft-info" aria-labelledby="ft-info"><h2 id="ft-info">사이트 정보</h2><ul>{info}</ul></nav>\n'
        '  <p>일부 링크는 제휴 링크이며 수수료를 받을 수 있습니다. <a class="inline" href="/about.html#affiliate">자세히 보기</a></p>\n'
        f"  <p class=\"ymyl-disclaimer\">출처: 금융감독원, 국세청 · 기준일 {_esc(as_of)}</p>\n"
        "</footer>"
    )


def _review_log(data_dir: Path) -> dict[str, str]:
    try:
        data = json.loads((data_dir / "review_log.json").read_text(encoding="utf-8"))
        return {k: str(v) for k, v in data.items() if isinstance(v, str)}
    except (OSError, json.JSONDecodeError):
        return {}


def notes_html(cat: dict | None, as_of: str, reviewed: str, has_method: bool, rel: str = "") -> str:
    src = taxonomy.source_for_rel(rel, cat)
    if not src:
        return ""
    name, url = src
    method = ' · <a class="inline" href="#method">계산 방법 보기</a>' if has_method else ""
    return (
        f'<p class="source-note">기준일: {_esc(as_of)} · 출처: <a class="inline" href="{_esc(url)}" '
        f'rel="noopener" target="_blank">{_esc(name)}<span class="sr-only">(새 창)</span></a></p>'
        f'<p class="review-note">검토: {BRAND} 편집팀 · 최종 검토일 {_esc(reviewed)}{method}</p>'
    )


def share_bar_html(lang: str = "ko", *, include_result: bool = True) -> str:
    url_lbl = "조건 링크 복사" if lang == "ko" else "Copy link"
    res_lbl = "결과 요약 복사" if lang == "ko" else "Copy result"
    res_btn = (
        f'<button type="button" class="btn btn-secondary" data-share-copy="result">{res_lbl}</button>'
        if include_result
        else ""
    )
    return (
        '<div class="share-bar" data-share-bar>'
        f'<button type="button" class="btn btn-secondary" data-share-copy="url">{url_lbl}</button>'
        f"{res_btn}"
        '<span class="share-bar__status" role="status" aria-live="polite"></span>'
        "</div>"
    )


def ad_unit_html() -> str:
    """R-09: one network per page, nothing without a unit id."""
    provider = os.environ.get("AD_PROVIDER", "adsense").strip().lower()
    if provider == "adfit":
        unit = os.environ.get("ADFIT_UNIT_CALC", "").strip()
        if unit:
            return (
                f'<ins class="kakao_ad_area" style="display:none" data-ad-unit="{_esc(unit)}" '
                'data-ad-width="320" data-ad-height="100"></ins>'
                '<script async src="https://t1.daumcdn.net/kas/static/ba.min.js"></script>'
            )
        return ""
    client = os.environ.get("ADSENSE_CLIENT_ID", "").strip()
    slot = os.environ.get("ADSENSE_SLOT_CALC", "").strip()
    if client and slot:
        return (
            f'<ins class="adsbygoogle" style="display:block" data-ad-client="{_esc(client)}" '
            f'data-ad-slot="{_esc(slot)}" data-ad-format="auto" data-full-width-responsive="true"></ins>'
            "<script>(adsbygoogle=window.adsbygoogle||[]).push({});</script>"
        )
    return ""


def related_list(bp: str, related: list[tuple[str, str]], lang: str) -> str:
    if not related:
        return ""
    label = "관련 계산기" if lang == "ko" else "Related tools"
    items = "".join(f'<li><a href="{_esc(u)}">{_esc(t)}</a></li>' for t, u in related[:3])
    return f'<ul class="related" aria-label="{label}">{items}</ul>'


def ad_slot_html(bp: str, related: list[tuple[str, str]], lang: str) -> str:
    unit = ad_unit_html()
    rel = related_list(bp, related, lang)
    if unit:
        return f'<div class="ad-slot" data-ad-status="pending"><p class="ad-label">광고</p>{rel}{unit}</div>'
    if rel:
        title = "다음에 계산해 볼 것" if lang == "ko" else "Try next"
        return f'<section class="next-calc" aria-labelledby="next-t"><h2 id="next-t">{title}</h2>{rel}</section>'
    return ""


# ---------------------------------------------------------------- page


_DEP = ("예금 이자 계산기", "deposit/deposit-5000man-12m.html")
_SAV = ("적금 만기 수령액 계산기", "saving/saving-100man-12m.html")
_SAL = ("연봉 실수령액 계산기", "salary/salary-5000man.html")
_LOAN = ("대출 상환액 계산기", "loan/mortgage-3eok-30y.html")
_SEV = ("퇴직금 계산기", "severance/sev-350man-5y.html")
# R-18 '다음에 계산해 볼 것': cross-category, 3 links (paths relative to the site base)
NEXT_CALC: dict[str, list[tuple[str, str]]] = {
    "savings": [_SAV, _SAL, _LOAN, _DEP],
    "loan": [_DEP, _SAL, ("부동산·청약 계산기", "category/realestate/"), _LOAN],
    "salary-tax": [_SEV, _DEP, _LOAN, _SAL],
    "realestate": [_LOAN, ("정부지원 계산기", "category/gov-support/"), _SAL],
    "gov-support": [_SAL, _SAV, ("생활·의료 계산기", "category/life/")],
    "life": [_SAL, _DEP, _LOAN],
    "convert-tools": [("부동산·청약 계산기", "category/realestate/"), ("생활·의료 계산기", "category/life/"), _DEP],
}


# P-10 (R-18, L-16): English calculator families. Plan 5.1 keeps them off the KO header and calculator home
# (F-12); each entry page links all of its siblings, so every English index page is <= 2 clicks from its
# family entry, and English pages get 3 cross-family '다음에 계산해 볼 것' links in place of the Korean list.
EN_FAMILIES: list[tuple[str, str, str]] = [
    ("en/mortgage", "Mortgage payment calculator", "en/mortgage-1000k-15y.html"),
    ("en/compound", "Compound interest calculator", "en/compound-100k-1000m-15y.html"),
    ("en-pro/us-auto", "Car loan payment calculator", "en-pro/us-auto-25k-36m.html"),
    ("en-pro/hourly", "Hourly pay to salary calculator", "en-pro/hourly-100-salary.html"),
    ("en-pro/saas-ltv", "SaaS LTV to CAC calculator", "en-pro/saas-ltv-19-cac-150.html"),
    ("convert/margin-cost", "Profit margin calculator", "convert/margin-cost-10-sell-149.html"),
    ("convert/bmi-en", "BMI and calorie calculator", "convert/bmi-en-158cm-52kg.html"),
    ("en-tools/", "JSON, Base64 and UTM web tools", "en-tools/json-formatter.html"),
]


def en_next(rel: str, n: int = 3) -> list[tuple[str, str]]:
    """n entry pages of other English families, starting after the page's own family (spreads inbound links)."""
    own = next((i for i, (pre, _l, _p) in enumerate(EN_FAMILIES) if rel.startswith(pre)), None)
    start = 0 if own is None else own + 1
    picks = []
    for k in range(len(EN_FAMILIES)):
        i = (start + k) % len(EN_FAMILIES)
        if i == own:
            continue
        picks.append((EN_FAMILIES[i][1], EN_FAMILIES[i][2]))
        if len(picks) == n:
            break
    return picks


SITE_VERIFICATION_ENV: tuple[tuple[str, str], ...] = (
    ("NAVER_SITE_VERIFICATION", "naver-site-verification"),
    ("DAUM_SITE_VERIFICATION", "daum-site-verification"),
)


def site_verification_meta(environ: Any = None) -> str:
    """R-17: Naver/Daum ownership metas only when their env value is set (blank -> nothing)."""
    env = os.environ if environ is None else environ
    out = ""
    for env_name, meta in SITE_VERIFICATION_ENV:
        val = str(env.get(env_name, "") or "").strip()
        if val:
            out += f'<meta name="{meta}" content="{_esc(val)}">'
    return out


def render_page(
    cfg: Any,
    *,
    title: str,
    description: str,
    canonical_url: str,
    body_html: str,
    json_ld_objects: list[dict[str, Any]],
    asset_prefix: str = "",
    is_sample_data: bool = False,
    hub_slug: str | None = None,
    category_slug: str | None = None,
    extra_head: str = "",
    extra_scripts: str = "",
    raw_body: bool = False,
    as_of: str = "",
) -> str:
    global _is_hub_page
    bp = base_path(cfg.site_url)
    rel = rel_from_url(canonical_url, cfg.site_url)
    lang = lang_for_rel(rel)
    if lang == "ko" and not re.search(r"[가-힣]", title):
        lang = "en"
    cat = taxonomy.BY_SLUG.get(hub_slug or category_slug or "") or taxonomy.category_for_rel(rel)
    _is_hub_page = hub_slug is not None
    reviews = _review_log(cfg.data_dir)
    reviewed = reviews.get(cat["slug"] if cat else "default", reviews.get("default", "2026-12-03"))
    as_of = as_of or reviews.get("as_of", reviewed)

    if lang == "ko" and hub_slug is None and not rel.startswith("guides/"):
        # R-15: KO tool pages take the SERP template (core expression in the first 15 chars)
        title, description, _rule = serp.apply(rel, title, description, as_of)
    page_title = serp_title(title, lang)
    page_desc = serp_description(description, lang)
    body = body_html
    if not raw_body:
        crumb_m = _OLD_CRUMB_RE.search(body)
        current = _crumb_label(crumb_m.group(1)) if crumb_m else page_title
        body = _OLD_CRUMB_RE.sub("", body, count=1)
        body = transform_body(body, lang=lang)
        crumb = breadcrumb_html(bp, cat if lang == "ko" else None, current, lang, rel=rel)
        wm = re.search(r'<section\b[^>]*data-widget="[^"]+"[^>]*>', body)
        lead_m = _LEAD_RE.search(body)
        notes = notes_html(cat if lang == "ko" else None, as_of, reviewed, 'id="method"' in body, rel=rel)
        next_src = en_next(rel) if lang == "en" else NEXT_CALC.get(cat["slug"] if cat else "", [])
        related = [(t, f"{bp}/{p}") for t, p in next_src if p != rel][:3]
        after_calc = share_bar_html(lang, include_result=True) + "\n" + notes + ad_slot_html(bp, related, lang)
        if wm:
            lead = ""
            if lead_m and lead_m.start() < wm.start():
                lead = lead_m.group(0)
                body = body[: lead_m.start()] + body[lead_m.end():]
                wm = re.search(r'<section\b[^>]*data-widget="[^"]+"[^>]*>', body)
            end = _section_end(body, wm.start())
            body = body[:end] + "\n" + after_calc + "\n" + lead + body[end:]
        else:
            h1_end = body.find("</h1>")
            if notes and h1_end >= 0:
                body = body[: h1_end + 5] + notes + body[h1_end + 5:]
        successor = ""
        if lang == "en":
            name, href, line = SUCCESSOR.get(rel.split("/", 1)[0], SUCCESSOR["en"])
            successor = (
                f'<aside class="successor"><p class="aff-title">{_esc(name)}</p><p>{_esc(line)}.</p>'
                f'<a class="btn btn-secondary" href="{href}">Open {_esc(name)}</a></aside>'
            )
        body = crumb + successor + body

    ld_scripts = "\n".join(
        f'<script type="application/ld+json">{json.dumps(obj, ensure_ascii=False)}</script>' for obj in json_ld_objects
    )
    sample_banner = ""
    if is_sample_data and getattr(cfg, "dry_run", False):
        sample_banner = (
            '<p class="sample-banner" data-mode="sample">Developer preview: built with sample data instead of the public APIs (DRY_RUN).</p>'
            if lang == "en"
            else '<p class="sample-banner" data-mode="sample">개발용 미리보기: 공공 API 대신 예시 데이터로 빌드했어요(DRY_RUN).</p>'
        )
    adsense_head = ""
    if getattr(cfg, "adsense_client_id", "") and os.environ.get("AD_PROVIDER", "adsense").lower() != "adfit":
        adsense_head = (
            '<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js'
            f'?client={_esc(cfg.adsense_client_id)}" crossorigin="anonymous"></script>'
        )
    ga4_head = ""
    if getattr(cfg, "ga4_measurement_id", ""):
        gid = _esc(cfg.ga4_measurement_id)
        ga4_head = (
            "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
            "gtag('consent','default',{ad_storage:'denied',analytics_storage:'denied',ad_user_data:'denied',"
            "ad_personalization:'denied',region:['EEA','GB','CH']});"
            f"gtag('js',new Date());gtag('config','{gid}');</script>"
            f'<script async src="https://www.googletagmanager.com/gtag/js?id={gid}"></script>'
        )
    site_verif = site_verification_meta()
    is_article = any(isinstance(o, dict) and o.get("@type") == "Article" for o in json_ld_objects)
    og_type = "article" if is_article else "website"
    page_type = "guide" if rel.startswith("guides/") else ("hub" if hub_slug else ("home" if rel in ("index.html", "") else "tool"))
    widget_js = widget_scripts(body, asset_prefix)
    og_image = og_image_meta(cfg, cat["slug"] if (cat and lang == "ko") else ("home" if lang == "ko" else ""))
    # the site's own favicon (static/ is copied into dist) instead of a 404 on the host root
    icon_link = (f'<link rel="icon" href="{_esc(bp)}/favicon.ico" sizes="any">'
                 if (cfg.dist_dir.parent / "static" / "favicon.ico").exists() else "")
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_esc(page_title)}</title>
  <meta name="description" content="{_esc(page_desc)}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{_esc(canonical_url)}">
  <meta property="og:type" content="{og_type}">
  <meta property="og:title" content="{_esc(page_title)}">
  <meta property="og:description" content="{_esc(page_desc)}">
  <meta property="og:url" content="{_esc(canonical_url)}">
  <meta property="og:site_name" content="{BRAND if lang == 'ko' else BRAND_EN}">
  <meta name="twitter:card" content="summary_large_image">
  {og_image}
  {site_verif}
  {HEAD_THEME_JS}
  {icon_link}
  <link rel="stylesheet" href="{_esc(asset_prefix)}assets/style.css?v={asset_v("style.css")}">
  {extra_head}
  {adsense_head}
  {ld_scripts}
  {ga4_head}
</head>
<body data-page-type="{page_type}" data-category="{_esc(cat['slug'] if cat else '')}">
{header_html(bp, cat['slug'] if cat else None, lang)}
<main id="main" class="wrap main-content">
{sample_banner}
{body}
</main>
{footer_html(bp, lang, as_of)}
<script src="{_esc(asset_prefix)}assets/app.js?v={asset_v("app.js")}" defer></script>
{widget_js}{extra_scripts}
</body>
</html>
"""
