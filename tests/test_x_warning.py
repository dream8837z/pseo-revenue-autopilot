"""P-22: X API 402 becomes a ::warning:: annotation, never a failure; no network."""

from __future__ import annotations

import unittest

from pseo_engine.cli import x_result_annotation


class TestXWarning(unittest.TestCase):
    def test_402_is_warning(self) -> None:
        note = x_result_annotation({"posted": False, "mode": "error", "status": 402})
        self.assertTrue(note and note.startswith("::warning"))

    def test_other_results_no_annotation(self) -> None:
        self.assertIsNone(x_result_annotation({"posted": True, "mode": "live", "status": 201}))
        self.assertIsNone(x_result_annotation({"posted": False, "mode": "dry_run"}))


if __name__ == "__main__":
    unittest.main()
