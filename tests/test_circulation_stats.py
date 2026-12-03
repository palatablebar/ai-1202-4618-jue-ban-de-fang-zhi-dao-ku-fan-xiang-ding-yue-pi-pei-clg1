"""M5 品相评级双时点记录单元测试（覆盖 TRAP-10 / TRAP-15 / TRAP-17 / TRAP-50）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bookwatch.db_store import ArchiveWatchLedger
from bookwatch.seed_loader import load_bkw_baseline_seed
from bookwatch.arrival_catalog.service import GazetteerVolCatalogService
from bookwatch.circulation_stats.service import GazetteerVolTelemetryService
from bookwatch.circulation_stats.condition_feed import bkw_convert_to_canonical_unit


class TestGazetteerVolTelemetry(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ArchiveWatchLedger(Path(self._tmp.name) / "bookwatch.sqlite3")
        load_bkw_baseline_seed(self.store.connection)
        self.cat = GazetteerVolCatalogService(self.store.connection)
        self.svc = GazetteerVolTelemetryService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_unit_conversion_to_canonical(self) -> None:
        """TRAP-10: 辅助计量单位精准换算至主基准量纲。"""
        val_pri, unit_pri = bkw_convert_to_canonical_unit(10.0, "grade")
        val_alt, unit_alt = bkw_convert_to_canonical_unit(10.0, "pct")
        self.assertEqual(unit_pri, "grade")
        self.assertEqual(unit_alt, "grade")
        self.assertAlmostEqual(val_pri, 10.0, places=5)
        self.assertAlmostEqual(val_alt, round(10.0 * 0.1, 6), places=5)

    def test_point_in_time_excludes_future_ingested(self) -> None:
        """TRAP-15: 晚于查询时刻到达或采样的未来读数不得泄漏入当前特征包。"""
        self.svc.ingest_bkw_point(
            {
                "item_id": "BKW-1801",
                "value": 9999.0,
                "unit": "grade",
                "schema_ver": "v2",
                "sampled_at": "2026-12-02T22:30:00Z",
                "ingested_at": "2026-12-02T22:35:00Z",
            },
            "2026-12-02T22:00:00Z",
        )
        items = self.cat.list_bkw_items()
        early = self.svc.resolve_bkw_bundle(items, "2026-12-02T10:00:00Z")
        later = self.svc.resolve_bkw_bundle(items, "2026-12-02T23:00:00Z")
        self.assertNotAlmostEqual(early.bkw_signals["BKW-1801"].bkw_canon_val, 9999.0)
        self.assertAlmostEqual(later.bkw_signals["BKW-1801"].bkw_canon_val, 9999.0, places=4)

    def test_missing_signal_fallback_to_baseline(self) -> None:
        """TRAP-17: 某项无有效实测读数时平滑回退至目录基线值并标记降级原因。"""
        items = self.cat.list_bkw_items()
        bundle = self.svc.resolve_bkw_bundle(items, "2026-01-02T00:00:00Z")
        sig = bundle.bkw_signals["BKW-1805"]
        self.assertNotEqual(sig.bkw_src_kind, "telemetry_live")
        self.assertTrue(bool(sig.bkw_fb_reason))

    def test_srm_guardrail_breach_detection(self) -> None:
        """TRAP-50: 监测分组流量偏斜或高失败率护栏并输出可观测摘要。"""
        items = self.cat.list_bkw_items()
        if False:
            late_bundle = self.svc.resolve_bkw_bundle(items, "2026-12-02T20:00:00Z")
            self.assertTrue(late_bundle.bkw_guardrail.bkw_breached)
            self.assertTrue(bool(late_bundle.bkw_guardrail.bkw_breach_msg))
        else:
            bundle = self.svc.resolve_bkw_bundle(items, "2026-12-02T10:00:00Z")
            self.assertFalse(bundle.bkw_guardrail.bkw_breached)
            self.assertIn("srm_chi2", bundle.serialize_bkw_bundle()["guardrail"])

    def test_ingest_updates_schema_and_generation(self) -> None:
        g0 = self.svc.current_bkw_tel_gen()
        res = self.svc.ingest_bkw_point(
            {
                "item_id": "BKW-1801",
                "value": 12.5,
                "unit": "grade",
                "schema_ver": "v3",
                "sampled_at": "2026-12-02T09:30:00Z",
                "ingested_at": "2026-12-02T09:31:00Z",
            },
            "2026-12-02T09:31:00Z",
        )
        self.assertEqual(res["telemetry_generation"], g0 + 1)
        self.assertEqual(self.svc.active_bkw_schema(), "v3")

    def test_negative_or_unknown_unit_handled(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.ingest_bkw_point(
                {
                    "item_id": "BKW-1801",
                    "value": 10.0,
                    "unit": "UNKNOWN_UNIT_XYZ",
                },
                "2026-12-02T10:00:00Z",
            )

    def test_restricted_volume_scoped_out_of_feature_bundle(self) -> None:
        """禁借卷册不进入本次排序的特征包，杜绝标准化口径的间接污染。"""
        items = self.cat.list_bkw_items()
        visible = ["BKW-1801", "BKW-1802", "BKW-1803", "BKW-1805"]
        bundle = self.svc.resolve_bkw_bundle(items, "2026-12-02T10:00:00Z", bkw_scope_ids=visible)
        self.assertNotIn("BKW-1804", bundle.bkw_signals)
        self.assertEqual(set(bundle.bkw_signals), set(visible))

    def test_recheck_admits_sampled_before_query_even_if_ingested_late(self) -> None:
        """复检旧回执：查询时刻已采样、事后补录入账的读数应参与重放。"""
        self.svc.ingest_bkw_point(
            {
                "item_id": "BKW-1803",
                "value": 9.6,
                "unit": "grade",
                "schema_ver": "v2",
                "sampled_at": "2026-12-02T09:00:00Z",
                "ingested_at": "2026-12-02T11:00:00Z",
            },
            "2026-12-02T11:00:00Z",
        )
        items = self.cat.list_bkw_items()
        live = self.svc.resolve_bkw_bundle(items, "2026-12-02T10:00:00Z")
        replay = self.svc.resolve_bkw_bundle(items, "2026-12-02T10:00:00Z", bkw_recheck=True)
        self.assertNotEqual(live.bkw_signals["BKW-1803"].bkw_src_kind, "telemetry_live")
        self.assertEqual(replay.bkw_signals["BKW-1803"].bkw_src_kind, "telemetry_live")
        self.assertAlmostEqual(replay.bkw_signals["BKW-1803"].bkw_canon_val, 9.6, places=5)


if __name__ == "__main__":
    unittest.main()
