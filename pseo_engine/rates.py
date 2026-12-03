"""Year resolution (R-19) and year-scoped rate files (P-05, P-06).

- ``resolve_year``: ``effective_year`` from data when present, else the build date year in KST.
- ``load_rates``: ``data/rates_{year}.json`` (source + effective_from per value). When the file for
  the year is missing, the latest earlier file is used and every value is marked '확인 필요'.
"""

from __future__ import annotations

import copy
import json
import os
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

REPO_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
KST = timezone(timedelta(hours=9))
UNCONFIRMED = "확인 필요"


def today_kst(now: datetime | None = None) -> date:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(KST).date()


def _data_effective_year(data_dir: Path) -> int | None:
    path = data_dir / "effective_year.json"
    if not path.exists():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("effective_year")
        return int(value) if value else None
    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def resolve_year(
    *,
    now: datetime | None = None,
    effective_year: int | None = None,
    data_dir: Path | None = None,
) -> int:
    if effective_year:
        return int(effective_year)
    env_year = os.environ.get("PSEO_EFFECTIVE_YEAR", "").strip()
    if env_year.isdigit():
        return int(env_year)
    data_year = _data_effective_year(data_dir or REPO_DATA_DIR)
    if data_year:
        return data_year
    return today_kst(now).year


def site_year() -> int:
    return resolve_year()


def settlement_year(now: datetime | None = None) -> int:
    """귀속 연도: 7~12월은 올해 귀속 미리보기, 1~6월은 전년 귀속(1~2월 연말정산 기간)."""
    year = resolve_year(now=now)
    return year if today_kst(now).month >= 7 else year - 1


@lru_cache(maxsize=8)
def _load_rates_cached(year: int, data_dir: str) -> dict[str, Any]:
    base = Path(data_dir)
    path = base / f"rates_{year}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    candidates = sorted(
        (int(p.stem.split("_")[1]), p)
        for p in base.glob("rates_*.json")
        if p.stem.split("_")[1].isdigit() and int(p.stem.split("_")[1]) < year
    )
    if not candidates:
        candidates = sorted(
            (int(p.stem.split("_")[1]), p) for p in base.glob("rates_*.json") if p.stem.split("_")[1].isdigit()
        )[:1]
    if not candidates:
        raise FileNotFoundError(f"no rates file in {base}")
    payload = copy.deepcopy(json.loads(candidates[-1][1].read_text(encoding="utf-8")))
    payload["effective_year"] = year
    for item in payload["rates"].values():
        item["status"] = UNCONFIRMED
    payload["fallback_from"] = candidates[-1][0]
    return payload


def load_rates(year: int | None = None, data_dir: Path | None = None) -> dict[str, Any]:
    return _load_rates_cached(year or site_year(), str(data_dir or REPO_DATA_DIR))


def rate(name: str, year: int | None = None, data_dir: Path | None = None) -> Any:
    return load_rates(year, data_dir)["rates"][name]["value"]
