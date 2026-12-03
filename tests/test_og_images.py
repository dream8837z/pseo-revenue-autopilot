"""P-20 (R-14, V8, 2.3): prebuilt OG images, no-font error, og:image only on Korean pages with a built image."""

from __future__ import annotations

import importlib.util
import itertools
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from tests._support import build_live_site

ROOT = Path(__file__).resolve().parents[1]
OG = ROOT / "static" / "og"
_spec = importlib.util.spec_from_file_location("build_og", ROOT / "scripts" / "build_og.py")
build_og = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_og)

N = 32
DCT = np.array([[np.cos(np.pi * (2 * j + 1) * i / (2 * N)) for j in range(N)] for i in range(N)])


def phash(p: Path) -> np.ndarray:
    im = Image.open(p).convert("L")
    im = im.resize((360, round(360 * im.height / im.width)), Image.LANCZOS).resize((N, N), Image.LANCZOS)
    c = (DCT @ np.asarray(im, dtype=float) @ DCT.T)[:8, :8].flatten()
    return c > np.median(c[1:])


class TestOgImages(unittest.TestCase):
    def test_no_font_raises(self) -> None:
        with mock.patch.dict(os.environ, {"OG_FONT": ""}), mock.patch.object(build_og, "SYSTEM_FONTS", ("/nonexistent.ttc",)):
            with self.assertRaises(FileNotFoundError):
                build_og.resolve_font(None)
            with self.assertRaises(FileNotFoundError):
                build_og.main([])

    def test_images_exist_small_and_distinct(self) -> None:
        keys = set(build_og.pages())
        files = sorted(OG.glob("*.jpg"))
        self.assertEqual({f.stem for f in files}, keys)
        for f in files:
            self.assertLessEqual(f.stat().st_size, 150 * 1024, f.name)
            with Image.open(f) as im:
                self.assertEqual((im.format, im.size), ("JPEG", (1200, 630)), f.name)
        hashes = {f.name: phash(f) for f in files}
        for a, b in itertools.combinations(hashes, 2):
            self.assertGreaterEqual(int((hashes[a] != hashes[b]).sum()), 10, (a, b))

    def test_pages_reference_built_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "static" / "og").mkdir(parents=True)
            for f in OG.glob("*.jpg"):
                (root / "static" / "og" / f.name).write_bytes(f.read_bytes())
            cfg = build_live_site(root)
            dist = cfg.dist_dir
            seen = 0
            for page in dist.rglob("*.html"):
                html = page.read_text(encoding="utf-8")
                if "<head>" not in html:
                    continue
                m = re.search(r'<meta property="og:image" content="([^"]+)">', html)
                if '<html lang="en"' in html:
                    self.assertIsNone(m, page)
                    continue
                self.assertIsNotNone(m, page)
                rel = m.group(1)[len(cfg.site_url.rstrip("/")) + 1:]
                self.assertTrue((dist / rel).is_file(), (page, rel))
                seen += 1
            self.assertGreater(seen, 300)
            self.assertIn("/og/home.jpg", (dist / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
