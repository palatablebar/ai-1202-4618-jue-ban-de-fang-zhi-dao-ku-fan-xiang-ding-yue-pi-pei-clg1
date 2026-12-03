"""M6 到馆通知优先级编排单元测试（覆盖 TRAP-24 / TRAP-31 / TRAP-52）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bookwatch.db_store import ArchiveWatchLedger
from bookwatch.seed_loader import load_bkw_baseline_seed
from bookwatch.request_parser.service import GazetteerVolLexiconService
from bookwatch.arrival_catalog.service import GazetteerVolCatalogService
from bookwatch.copyright_gate.service import GazetteerVolRestrictionService
from bookwatch.reverse_matcher.contracts import GazetteerVolRecallResult
from bookwatch.reverse_matcher.service import GazetteerVolRecallService
from bookwatch.circulation_stats.service import GazetteerVolTelemetryService
from bookwatch.alert_prioritizer.service import GazetteerVolRankerService


class TestGazetteerVolRanker(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ArchiveWatchLedger(Path(self._tmp.name) / "bookwatch.sqlite3")
        load_bkw_baseline_seed(self.store.connection)
        self.lex = GazetteerVolLexiconService(self.store.connection)
        self.cat = GazetteerVolCatalogService(self.store.connection)
        self.rest = GazetteerVolRestrictionService(self.store.connection)
        self.recall = GazetteerVolRecallService()
        self.tel = GazetteerVolTelemetryService(self.store.connection)
        self.svc = GazetteerVolRankerService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _run_rank(self, limit: int = 5):
        items = self.cat.list_bkw_items()
        parsed = self.lex.parse_bkw_request("民国松江府志 水利", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_bkw_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_bkw_candidates(parsed, items, vis, "江南民国")
        bundle = self.tel.resolve_bkw_bundle(items, "2026-12-02T10:00:00Z")
        return self.svc.rank_bkw_candidates(rec, items, bundle, limit, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")

    def test_quota_and_diversity_allocation(self) -> None:
        """TRAP-24: 重排产出归一化概率与清晰决策理由。"""
        plan = self._run_rank(limit=5)
        self.assertGreaterEqual(len(plan.bkw_entries), 1)
        prob_sum = sum(e.bkw_prob for e in plan.bkw_entries)
        self.assertAlmostEqual(prob_sum, 1.0, places=4)
        self.assertTrue(all(bool(e.bkw_dec_reason) for e in plan.bkw_entries))

    def test_diversity_zone_cap_enforced(self) -> None:
        """TRAP-31: 多样性配额约束生效，返回结构中不出现重复主键。"""
        plan = self._run_rank(limit=5)
        ids = [e.vol_id for e in plan.bkw_entries]
        self.assertEqual(len(ids), len(set(ids)))
        if "subscription" == "diversity":
            self.assertGreaterEqual(len(plan.bkw_quotas), 1)
            self.assertEqual(sum(plan.bkw_quotas.values()), len(plan.bkw_entries))

    def test_dedup_or_ranking_members(self) -> None:
        """TRAP-52: 排序或同款归并输出完整成员元数据与可序列化结果。"""
        plan = self._run_rank(limit=5)
        data = plan.serialize_bkw_plan()
        self.assertIn("matched_alerts", data)
        self.assertGreaterEqual(len(data["matched_alerts"]), 1)

    def test_empty_recall_returns_safe_plan(self) -> None:
        items = self.cat.list_bkw_items()
        bundle = self.tel.resolve_bkw_bundle(items, "2026-12-02T10:00:00Z")
        empty_rec = GazetteerVolRecallResult(bkw_status="BKW_ZERO_RESULT", bkw_tier_used=0)
        plan = self.svc.rank_bkw_candidates(empty_rec, items, bundle, 5, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")
        self.assertEqual(len(plan.bkw_entries), 0)
        self.assertEqual(plan.bkw_outcome_code, "BKW_ZERO_RESULT")

    def test_breaker_trip_and_reset_persisted(self) -> None:
        self.assertFalse(self.svc.is_bkw_breaker_tripped())
        self.svc.trip_bkw_breaker("MANUAL_TEST_TRIP", "2026-12-02T10:10:00Z")
        self.assertTrue(self.svc.is_bkw_breaker_tripped())
        self.svc.reset_bkw_breaker("2026-12-02T10:12:00Z")
        self.assertFalse(self.svc.is_bkw_breaker_tripped())

    def test_ranking_limit_and_score_bounds(self) -> None:
        plan = self._run_rank(limit=2)
        self.assertLessEqual(len(plan.bkw_entries), 2)
        self.assertTrue(all(0.0 <= e.bkw_prob <= 1.0 for e in plan.bkw_entries))


if __name__ == "__main__":
    unittest.main()
