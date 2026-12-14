"""네트워크 일시 오류(RemoteDisconnected 등)가 전체 빌드를 죽이지 않는지 검증.

2026-12-14 장애: http.client.RemoteDisconnected는 URLError가 아니라
ConnectionError 계열이라 기존 except를 빠져나가 배포까지 중단됐다.
"""

from __future__ import annotations

import http.client
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pseo_engine import fetchers, public_hubs

from tests._support import make_cfg


def _disconnect(*_a, **_k):
    raise http.client.RemoteDisconnected("Remote end closed connection without response")


class TestMedicalFallback(unittest.TestCase):
    def test_remote_disconnected_falls_back_to_seed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_cfg(Path(tmp), dry_run=False, keys=True)
            with (
                mock.patch("urllib.request.urlopen", side_effect=_disconnect) as urlopen,
                mock.patch.object(public_hubs.time, "sleep") as sleep,
            ):
                items, source = public_hubs.fetch_medical_items(cfg)
            self.assertEqual(source, "seed_fallback_2026")
            self.assertTrue(items)
            # 최초 시도 + 재시도 2회
            self.assertEqual(urlopen.call_count, 3)
            self.assertEqual(sleep.call_count, 2)

    def test_retry_recovers(self) -> None:
        xml = (
            "<response><body><items><item>"
            "<divCd1Nm>비급여</divCd1Nm><npayKorNm>도수치료</npayKorNm>"
            "<npayCd>C1000</npayCd>"
            "</item></items></body></response>"
        )
        resp = mock.MagicMock()
        resp.read.return_value = xml.encode("utf-8")
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_cfg(Path(tmp), dry_run=False, keys=True)
            with (
                mock.patch(
                    "urllib.request.urlopen",
                    side_effect=[http.client.RemoteDisconnected("x"), resp],
                ),
                mock.patch.object(public_hubs.time, "sleep"),
            ):
                items, source = public_hubs.fetch_medical_items(cfg)
            self.assertEqual(source, "live_hira_medical_api")
            self.assertEqual(items[0].name, "도수치료")


class TestFetchersFallback(unittest.TestCase):
    def test_subsidy_remote_disconnected_falls_back(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_cfg(Path(tmp), dry_run=False, keys=True)
            with (
                mock.patch("urllib.request.urlopen", side_effect=_disconnect),
                mock.patch.object(fetchers.time, "sleep"),
            ):
                items, source = fetchers.fetch_subsidy_programs(cfg)
            self.assertEqual(source, "seed_fallback_2026")
            self.assertTrue(items)


if __name__ == "__main__":
    unittest.main()
