"""IndexNow notifier (R-16): changed URLs only, api.indexnow.org + Naver IndexNow.

Requests are sent only when ``ENABLE_INDEXNOW=true``, ``INDEXNOW_KEY`` is set and DRY_RUN is
off. An empty URL list (no content change, or a page-hash cache miss) sends nothing.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Sequence

from pseo_engine.config import SiteConfig

ENDPOINTS: dict[str, str] = {
    "indexnow": "https://api.indexnow.org/indexnow",
    "naver": "https://searchadvisor.naver.com/indexnow",
}


def _post(endpoint: str, payload: dict[str, object]) -> int:
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return int(resp.status)


def submit_indexnow(
    cfg: SiteConfig,
    urls: Sequence[str],
    *,
    poster: Callable[[str, dict[str, object]], int] = _post,
) -> dict[str, object]:
    """Submit changed URLs to IndexNow and Naver IndexNow."""
    url_list = list(urls)
    if not cfg.enable_indexnow or not cfg.indexnow_key:
        return {"submitted": False, "mode": "disabled", "count": 0,
                "message": "IndexNow 꺼짐(ENABLE_INDEXNOW=true와 INDEXNOW_KEY가 있을 때만 전송)"}
    if not url_list:
        return {"submitted": False, "mode": "no_changes", "count": 0,
                "message": "IndexNow: 바뀐 URL 0개(또는 해시 캐시 미스)라 전송하지 않음"}
    if cfg.dry_run:
        return {"submitted": False, "mode": "dry_run", "count": len(url_list),
                "message": f"DRY_RUN: 바뀐 URL {len(url_list)}개 전송 생략"}

    host = urllib.parse.urlparse(cfg.site_url).netloc
    payload: dict[str, object] = {
        "host": host,
        "key": cfg.indexnow_key,
        "keyLocation": f"{cfg.site_url}/{cfg.indexnow_key}.txt",
        "urlList": url_list[:10000],
    }
    results: dict[str, object] = {}
    for name, endpoint in ENDPOINTS.items():
        try:
            results[name] = poster(endpoint, payload)
        except (urllib.error.URLError, OSError) as exc:
            results[name] = f"error: {exc.__class__.__name__}"
    ok = any(isinstance(v, int) and 200 <= v < 300 for v in results.values())
    return {"submitted": ok, "mode": "live", "count": len(url_list), "results": results,
            "message": f"IndexNow 바뀐 URL {len(url_list)}개 전송: {results}"}
