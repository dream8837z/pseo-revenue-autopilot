#!/usr/bin/env python3
"""P-20: OG images for the calculator home and the 7 category hubs (R-14 og:image, OG JPEG <= 150 KB per 2.3).

Writes static/og/<key>.jpg (1200x630); the build copies static/ into dist and layout.render_page adds og:image
only when the file for the page's category (or the home) exists, so CI needs no CJK font.
Font (build input only, never copied to dist): --font, else $OG_FONT, else the fonts-noto-cjk Bold face.
No font -> FileNotFoundError (no silent fallback to a font without Hangul).
Deterministic: same inputs -> same bytes. No network.
Usage: python3 scripts/build_og.py [--font PATH] [--check]
"""
from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from pseo_engine import taxonomy  # noqa: E402

OUT = ROOT / "static" / "og"
W, H = 1200, 630
INK, SUB, BG, SURF = (20, 23, 28), (74, 82, 96), (255, 255, 255), (232, 239, 255)
BRAND = (26, 79, 224)  # tokens.css --brand (light)
SYSTEM_FONTS = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
)
LAYOUTS = ("left-bar", "top-band", "right-block", "bottom-band", "grid", "circle", "corner", "stripes")


def resolve_font(arg: str | None) -> Path:
    for cand in (arg, os.environ.get("OG_FONT"), *SYSTEM_FONTS):
        if cand and Path(cand).is_file():
            return Path(cand)
    raise FileNotFoundError("build_og: no CJK font (pass --font, set OG_FONT or install fonts-noto-cjk)")


def pages() -> dict[str, tuple[list[str], str]]:
    out = {"home": (["예금 이자, 대출, 연봉", "계산기 모음"], "카테고리별로 찾고 출처·기준일과 함께 계산해요")}
    for c in taxonomy.CATEGORIES:
        out[c["slug"]] = ([f"{c['nav_label']} 계산기"], c["desc"])
    return out


def render(font_path: Path, lines: list[str], sub: str, layout: str) -> Image.Image:
    def font(size: int) -> ImageFont.FreeTypeFont:
        f = ImageFont.truetype(str(font_path), size)
        try:
            f.set_variation_by_axes([700])  # variable fonts default to Thin
        except (OSError, AttributeError):
            pass
        return f

    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    x0, y0 = 96, 230
    if layout == "left-bar":
        d.rectangle([0, 0, 40, H], fill=BRAND)
    elif layout == "top-band":
        d.rectangle([0, 0, W, 120], fill=BRAND)
        y0 = 280
    elif layout == "right-block":
        d.rectangle([W - 300, 0, W, H], fill=BRAND)
    elif layout == "bottom-band":
        d.rectangle([0, H - 150, W, H], fill=BRAND)
        y0 = 190
    elif layout == "grid":
        for i in range(3):
            for j in range(3):
                d.rectangle([W - 330 + j * 100, 150 + i * 100, W - 250 + j * 100, 230 + i * 100],
                            fill=BRAND if (i + j) % 2 == 0 else SURF)
    elif layout == "circle":
        d.ellipse([W - 420, -160, W + 180, 440], fill=BRAND)
        y0 = 300
    elif layout == "corner":
        d.polygon([(W, H), (W - 420, H), (W, H - 420)], fill=BRAND)
    elif layout == "stripes":
        for k in range(6):
            d.rectangle([W - 260 + k * 44, 0, W - 240 + k * 44, H], fill=BRAND if k % 2 == 0 else SURF)
    d.text((x0, y0 - 90), "핀툴랩", font=font(40), fill=INK if layout == "top-band" else BRAND)
    y = y0
    for line in lines:
        d.text((x0, y), line, font=font(68), fill=INK)
        y += 92
    d.text((x0, y + 20), sub, font=font(34), fill=SUB)
    return im


def encode(im: Image.Image) -> bytes:
    data = b""
    for q in range(85, 40, -5):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, optimize=True)
        data = buf.getvalue()
        if len(data) <= 150 * 1024:
            break
    return data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--font")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    font_path = resolve_font(a.font)
    OUT.mkdir(parents=True, exist_ok=True)
    stale = []
    for i, (key, (lines, sub)) in enumerate(pages().items()):
        data = encode(render(font_path, lines, sub, LAYOUTS[i % len(LAYOUTS)]))
        p = OUT / f"{key}.jpg"
        if a.check:
            if not p.exists() or p.read_bytes() != data:
                stale.append(p.name)
            continue
        p.write_bytes(data)
    if a.check:
        print("build_og: stale " + ", ".join(stale) if stale else "build_og: up to date")
        return 1 if stale else 0
    print(f"build_og: wrote {len(pages())} images to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
