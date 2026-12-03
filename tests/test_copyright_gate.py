"""M3 修复禁借与版权解禁单元测试（覆盖 TRAP-19 / TRAP-43）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bookwatch.db_store import ArchiveWatchLedger
from bookwatch.seed_loader import load_bkw_baseline_seed
from bookwatch.arrival_catalog.service import GazetteerVolCatalogService
from bookwatch.copyright_gate.service import GazetteerVolRestrictionService


class TestGazetteerVolRestriction(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ArchiveWatchLedger(Path(self._tmp.name) / "bookwatch.sqlite3")
        load_bkw_baseline_seed(self.store.connection)
        self.cat = GazetteerVolCatalogService(self.store.connection)
        self.svc = GazetteerVolRestrictionService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_half_open_window_boundary(self) -> None:
        """TRAP-19: 左闭右开有效窗 [start, end) 在起点生效、终点精确释放。"""
        self.svc.set_bkw_restriction(
            {
                "item_id": "BKW-1801",
                "reason": "BKW_WINDOW_TEST",
                "win_start": "2026-12-02T11:00:00Z",
                "win_end": "2026-12-02T12:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:50:00Z",
        )
        items = self.cat.list_bkw_items()
        vis_start = self.svc.evaluate_bkw_items(items, "2026-12-02T11:00:00Z", None)
        vis_end = self.svc.evaluate_bkw_items(items, "2026-12-02T12:00:00Z", None)
        self.assertNotIn("BKW-1801", vis_start.bkw_visible_ids)
        self.assertIn("BKW-1801", vis_end.bkw_visible_ids)

    def test_restriction_survives_catalog_restore(self) -> None:
        """TRAP-43: 独立禁售约束不随目录回滚至旧世代而复活已禁售项。"""
        valid_rows = [{'item_id': 'BKW-1806', 'title': '民国重修松江府续志影印本 补遗勘误附册', 'zone': '江南民国', 'code': 'GAZ-SJ-ERR', 'tags': ['民国重修松江府续志影印本', '松江', '勘误', '水利'], 'base_metric': 9.0, 'base_score': 0.91, 'exposure_pos': 2, 'is_new': True, 'subscribers': ['reader-wu', 'reader-lin'], 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.cat.stage_bkw_batch("b-r1", valid_rows, "2026-12-02T11:00:00Z")
        self.cat.publish_bkw_batch("b-r1", 1, "2026-12-02T11:05:00Z")
        self.svc.set_bkw_restriction(
            {
                "item_id": "BKW-1801",
                "reason": "BKW_PERSISTENT_HOLD",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:06:00Z",
        )
        self.cat.restore_bkw_generation(1, 2, "2026-12-02T11:07:00Z")
        vis = self.svc.evaluate_bkw_items(self.cat.list_bkw_items(), "2026-12-02T11:08:00Z", None)
        self.assertNotIn("BKW-1801", vis.bkw_visible_ids)
        self.assertNotIn("BKW-1804", vis.bkw_visible_ids)

    def test_set_restriction_increments_generation(self) -> None:
        g0 = self.svc.current_bkw_rest_gen()
        res = self.svc.set_bkw_restriction(
            {
                "item_id": "BKW-1801",
                "reason": "BKW_TEMP_BLOCK",
                "win_start": "2026-02-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:00:00Z",
        )
        self.assertEqual(res["restriction_generation"], g0 + 1)

    def test_release_restriction_restores_visibility(self) -> None:
        self.svc.set_bkw_restriction(
            {
                "item_id": "BKW-1804",
                "reason": "BKW_RELEASED",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": False,
            },
            "2026-12-02T10:00:00Z",
        )
        vis = self.svc.evaluate_bkw_items(self.cat.list_bkw_items(), "2026-12-02T10:10:00Z", None)
        self.assertIn("BKW-1804", vis.bkw_visible_ids)

    def test_grant_expiry_and_revocation(self) -> None:
        self.svc.upsert_bkw_grant(
            {
                "user_id": "auditor-temp",
                "tenant": "default",
                "role": "reviewer",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "revoked": True,
            },
            "2026-12-02T10:00:00Z",
        )
        grant = self.svc.get_bkw_grant("auditor-temp")
        self.assertIsNotNone(grant)
        vis = self.svc.evaluate_bkw_items(self.cat.list_bkw_items(), "2026-12-02T10:05:00Z", "auditor-temp")
        self.assertTrue(vis.bkw_all_masked)
        self.assertEqual(len(vis.bkw_visible_ids), 0)

    def test_invalid_restriction_window_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.set_bkw_restriction(
                {
                    "item_id": "BKW-1801",
                    "win_start": "2026-12-10T00:00:00Z",
                    "win_end": "2026-12-01T00:00:00Z",
                },
                "2026-12-02T10:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
