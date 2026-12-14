"""Zero-inline-style responsive SVG chart helpers (V2)."""

from __future__ import annotations

import html
from typing import Iterable

_esc = lambda s: html.escape(str(s), quote=True)  # noqa: E731


def bar_chart_svg(
    title: str,
    rows: Iterable[tuple[str, float, str, str]],
    *,
    caption: str = "",
) -> str:
    """Render an accessible horizontal bar chart inside ``figure.ygg-chart``.

    ``rows``: iterable of ``(label, numeric_value, formatted_value, bar_css_class)``.
    Uses CSS classes and SVG attributes only (no inline ``style=``).
    """
    items = list(rows)
    if not items:
        return ""
    max_val = max((max(0.0, float(v)) for _, v, _, _ in items), default=1.0) or 1.0
    label_x = 128
    bar_x = 138
    bar_max_w = 320
    row_h = 34
    pad_top = 12
    pad_bot = 14
    vb_h = pad_top + row_h * len(items) + pad_bot
    vb_w = 600

    parts = [
        f'<line class="ygg-chart__axis" x1="{bar_x}" y1="{pad_top}" x2="{bar_x}" y2="{vb_h - pad_bot}"/>'
    ]
    for frac in (0.5, 1.0):
        gx = round(bar_x + bar_max_w * frac, 1)
        parts.append(
            f'<line class="ygg-chart__grid" x1="{gx}" y1="{pad_top}" x2="{gx}" y2="{vb_h - pad_bot}"/>'
        )
    for idx, (label, val, fmt_val, bar_cls) in enumerate(items):
        y = pad_top + idx * row_h + 6
        w = max(4.0, round((max(0.0, float(val)) / max_val) * bar_max_w, 1))
        cls = bar_cls or "ygg-bar"
        cy = y + 14
        parts.append(
            f'<text class="ygg-chart__label" x="{label_x}" y="{cy}" text-anchor="end">{_esc(label)}</text>'
            f'<rect class="{_esc(cls)}" x="{bar_x}" y="{y}" width="{w}" height="18" rx="4"/>'
            f'<text class="ygg-chart__value" x="{round(bar_x + w + 8, 1)}" y="{cy}">{_esc(fmt_val)}</text>'
        )
    cap_html = f'<figcaption class="ygg-chart__caption">{_esc(caption)}</figcaption>' if caption else ""
    return (
        '<figure class="ygg-chart">'
        f'<p class="ygg-chart__title">{_esc(title)}</p>'
        f'<svg role="img" aria-label="{_esc(title)}" viewBox="0 0 {vb_w} {vb_h}" width="{vb_w}" height="{vb_h}">'
        + "".join(parts)
        + f"</svg>{cap_html}</figure>"
    )


def column_chart_svg(
    title: str,
    cols: Iterable[tuple[str, float, str, str]],
    *,
    caption: str = "",
) -> str:
    """Render an accessible vertical column chart (3~7 bars) inside ``figure.ygg-chart``."""
    items = list(cols)
    if not items:
        return ""
    n = len(items)
    max_val = max((max(0.0, float(v)) for _, v, _, _ in items), default=1.0) or 1.0
    vb_w = 600
    vb_h = 220
    pad_x = 40
    top_y = 28
    base_y = 178
    chart_h = base_y - top_y
    slot_w = (vb_w - pad_x * 2) / n
    bar_w = min(56.0, round(slot_w * 0.54, 1))

    parts = []
    for frac in (0.5, 1.0):
        gy = round(base_y - chart_h * frac, 1)
        parts.append(
            f'<line class="ygg-chart__grid" x1="{pad_x}" y1="{gy}" x2="{vb_w - pad_x}" y2="{gy}"/>'
        )
    parts.append(
        f'<line class="ygg-chart__axis" x1="{pad_x}" y1="{base_y}" x2="{vb_w - pad_x}" y2="{base_y}"/>'
    )
    for idx, (label, val, fmt_val, bar_cls) in enumerate(items):
        cx = pad_x + slot_w * (idx + 0.5)
        h = max(6.0, round((max(0.0, float(val)) / max_val) * chart_h, 1))
        bx = round(cx - bar_w / 2, 1)
        by = round(base_y - h, 1)
        cls = bar_cls or "ygg-bar"
        parts.append(
            f'<rect class="{_esc(cls)}" x="{bx}" y="{by}" width="{bar_w}" height="{h}" rx="4"/>'
            f'<text class="ygg-chart__value" x="{round(cx, 1)}" y="{by - 6}" text-anchor="middle">{_esc(fmt_val)}</text>'
            f'<text class="ygg-chart__label" x="{round(cx, 1)}" y="{base_y + 18}" text-anchor="middle">{_esc(label)}</text>'
        )
    cap_html = f'<figcaption class="ygg-chart__caption">{_esc(caption)}</figcaption>' if caption else ""
    return (
        '<figure class="ygg-chart">'
        f'<p class="ygg-chart__title">{_esc(title)}</p>'
        f'<svg role="img" aria-label="{_esc(title)}" viewBox="0 0 {vb_w} {vb_h}" width="{vb_w}" height="{vb_h}">'
        + "".join(parts)
        + f"</svg>{cap_html}</figure>"
    )
