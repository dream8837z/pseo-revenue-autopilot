"""Build once, serve with scripts/serve_gzip.py, run node Playwright snippets (no network)."""

from __future__ import annotations

import atexit
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_STATE: dict = {}


def node_playwright_ok() -> bool:
    if shutil.which("node") is None:
        return False
    r = subprocess.run(["node", "-e", "require('playwright')"], capture_output=True, cwd=str(ROOT))
    return r.returncode == 0


def built_site() -> tuple[Path, str]:
    """(dist, base_url). One DRY_RUN build + one server per test process."""
    if "dist" in _STATE:
        return _STATE["dist"], _STATE["base"]
    from pseo_engine.fetchers import fetch_financial_products, fetch_subsidy_programs
    from pseo_engine.generator import generate_site

    from tests._support import make_cfg

    tmp = tempfile.mkdtemp(prefix="pseo-ui-")
    cfg = make_cfg(Path(tmp))
    products, _ = fetch_financial_products(cfg)
    subsidies, _ = fetch_subsidy_programs(cfg)
    generate_site(cfg, products, subsidies, is_sample_data=False)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "scripts" / "serve_gzip.py"), str(cfg.dist_dir), str(port),
         "--mount", f"/pseo-revenue-autopilot/={cfg.dist_dir}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)
    atexit.register(lambda: (proc.terminate(), proc.wait(), shutil.rmtree(tmp, ignore_errors=True)))
    _STATE.update(dist=cfg.dist_dir, base=base)
    return cfg.dist_dir, base


def run_node(script: str, payload: dict) -> dict:
    """script: body of an async function(page, cfg, browser) that returns a JSON-able value."""
    src = (
        "const { chromium } = require('playwright');\n"
        "const cfg = JSON.parse(process.argv[2]);\n"
        "(async () => { const browser = await chromium.launch();\n"
        "  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });\n"
        "  const page = await ctx.newPage();\n"
        "  try { const out = await (async (page, cfg, browser) => {" + script + "})(page, cfg, browser);\n"
        "    console.log(JSON.stringify(out)); } finally { await browser.close(); } })()\n"
        "  .catch(e => { console.error(e); process.exit(1); });\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, dir=str(ROOT)) as fh:
        fh.write(src)
        path = fh.name
    try:
        r = subprocess.run(["node", path, json.dumps(payload)], capture_output=True, text=True, cwd=str(ROOT),
                           timeout=120, env=os.environ.copy())
    finally:
        os.unlink(path)
    if r.returncode != 0:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout.strip().splitlines()[-1])
