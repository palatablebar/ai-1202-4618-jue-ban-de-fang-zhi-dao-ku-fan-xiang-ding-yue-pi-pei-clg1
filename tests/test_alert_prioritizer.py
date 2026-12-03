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

    def _run_rank(self, limit: int = 5, zone: str = "江南民国"):
        items = self.cat.list_bkw_items()
        parsed = self.lex.parse_bkw_request("民国松江府志 水利", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_bkw_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_bkw_candidates(parsed, items, vis, zone)
        bundle = self.tel.resolve_bkw_bundle(items, "2026-12-02T10:00:00Z", bkw_scope_ids=vis.bkw_visible_ids)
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

    def test_measured_signals_reserved_before_catalog_fallback(self) -> None:
        """复检未到时，编目兜底只能填剩余名额，绝不可挤掉已有实测的卷册。"""
        plan = self._run_rank(limit=2)
        self.assertEqual(len(plan.bkw_entries), 2)
        for e in plan.bkw_entries:
            self.assertFalse(e.bkw_provisional)
            self.assertEqual(e.bkw_sig_src, "telemetry_live")
            self.assertEqual(e.bkw_quota_state, "final")

    def test_provisional_entries_fill_remaining_quota(self) -> None:
        plan = self._run_rank(limit=5, zone="")
        self.assertGreaterEqual(len(plan.bkw_entries), 3)
        prov = [e for e in plan.bkw_entries if e.bkw_provisional]
        self.assertGreaterEqual(len(prov), 1)
        # 临时占位永远排在全部实测卷册之后。
        first_prov = next(i for i, e in enumerate(plan.bkw_entries) if e.bkw_provisional)
        for e in plan.bkw_entries[first_prov:]:
            self.assertTrue(e.bkw_provisional)
        data = plan.serialize_bkw_plan()
        self.assertEqual(data["provisional_count"], len(prov))
        self.assertTrue(all(a["pending_recheck"] == a["provisional"] for a in data["matched_alerts"]))

    def test_blocked_volume_signal_change_keeps_visible_order(self) -> None:
        """禁借卷册的品相变化不得影响可借卷册的排序分、概率与顺位。"""
        before = self._run_rank(limit=5)
        self.tel.ingest_bkw_point(
            {
                "vol_id": "BKW-1804",
                "value": 9.9,
                "unit": "grade",
                "schema_ver": "v2",
                "sampled_at": "2026-12-02T09:40:00Z",
                "ingested_at": "2026-12-02T09:45:00Z",
            },
            "2026-12-02T10:30:00Z",
        )
        after = self._run_rank(limit=5)
        before_sig = [(e.vol_id, round(e.bkw_score, 6), round(e.bkw_prob, 6)) for e in before.bkw_entries]
        after_sig = [(e.vol_id, round(e.bkw_score, 6), round(e.bkw_prob, 6)) for e in after.bkw_entries]
        self.assertEqual(before_sig, after_sig)


if __name__ == "__main__":
    unittest.main()
