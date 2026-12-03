"""M7 通知回执与幂等去重单元测试（覆盖 TRAP-26 / TRAP-35 / TRAP-53）。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from bookwatch.db_store import ArchiveWatchLedger
from bookwatch.seed_loader import load_bkw_baseline_seed
from bookwatch.request_parser.service import GazetteerVolLexiconService
from bookwatch.arrival_catalog.service import GazetteerVolCatalogService
from bookwatch.copyright_gate.service import GazetteerVolRestrictionService
from bookwatch.reverse_matcher.service import GazetteerVolRecallService
from bookwatch.circulation_stats.service import GazetteerVolTelemetryService
from bookwatch.alert_prioritizer.service import GazetteerVolRankerService
from bookwatch.notify_receipt.service import GazetteerVolAuditService, GazetteerVolStaleReceiptError


class TestGazetteerVolAudit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "bookwatch.sqlite3"
        self.store = ArchiveWatchLedger(self.db_path)
        load_bkw_baseline_seed(self.store.connection)
        self.lex = GazetteerVolLexiconService(self.store.connection)
        self.cat = GazetteerVolCatalogService(self.store.connection)
        self.rest = GazetteerVolRestrictionService(self.store.connection)
        self.recall = GazetteerVolRecallService()
        self.tel = GazetteerVolTelemetryService(self.store.connection)
        self.ranker = GazetteerVolRankerService(self.store.connection)
        self.svc = GazetteerVolAuditService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _issue_sample(self, export_path: Path | None = None):
        items = self.cat.list_bkw_items()
        parsed = self.lex.parse_bkw_request("民国松江府志 水利", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_bkw_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_bkw_candidates(parsed, items, vis, "江南民国")
        bundle = self.tel.resolve_bkw_bundle(items, "2026-12-02T10:00:00Z")
        plan = self.ranker.rank_bkw_candidates(rec, items, bundle, 5, "subj-audit", "layer_a", "2026-12-02T10:00:00Z")
        return self.svc.issue_bkw_receipt(
            parsed, vis, plan, self.cat.current_bkw_cat_gen(), bundle.bkw_tel_gen, "2026-12-02T10:00:00Z", export_path
        )

    def test_atomic_receipt_export_and_reload(self) -> None:
        """TRAP-26: 原子 JSON 导出回执且重建数据库连接后可完整回读。"""
        out_file = Path(self._tmp.name) / "receipt_export.json"
        slip = self._issue_sample(export_path=out_file)
        self.assertTrue(out_file.is_file())
        exported = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(exported["receipt_id"], slip.bkw_receipt_id)
        reopened = ArchiveWatchLedger(self.db_path)
        try:
            reloaded = GazetteerVolAuditService(reopened.connection).load_bkw_receipt(slip.bkw_receipt_id)
            self.assertIsNotNone(reloaded)
            self.assertEqual(reloaded.bkw_edition_digest, slip.bkw_edition_digest)
        finally:
            reopened.close()

    def test_stale_receipt_rejected_after_mutation(self) -> None:
        """TRAP-35: 上游词典变更推进世代后，沿用旧回执提交反馈立即触发陈旧异常。"""
        slip = self._issue_sample()
        self.lex.upsert_bkw_rule(
            {
                "rule_id": "L-MUT-01",
                "source": "变更验证词",
                "canonical": "新版标准词",
                "priority": 12,
                "equiv_group": "grp-mut",
                "eff_start": "2026-01-01T00:00:00Z",
                "eff_end": "2027-01-01T00:00:00Z",
            },
            "2026-12-02T10:30:00Z",
        )
        chk = self.svc.verify_bkw_receipt(slip.bkw_receipt_id)
        self.assertFalse(chk.bkw_valid)
        self.assertIn("lexicon", chk.bkw_mismatched)
        with self.assertRaises(GazetteerVolStaleReceiptError):
            self.svc.submit_bkw_feedback(slip.bkw_receipt_id, "stale-note", "2026-12-02T10:35:00Z")

    def test_edition_vector_propagation(self) -> None:
        """TRAP-53: 限制项更新推进 restriction 世代并反映在四维版本向量中。"""
        ed0 = self.svc.read_bkw_editions()
        self.rest.set_bkw_restriction(
            {
                "item_id": "BKW-1801",
                "reason": "BKW_PROP_TEST",
                "win_start": "2026-05-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:20:00Z",
        )
        ed1 = self.svc.read_bkw_editions()
        self.assertEqual(ed1.bkw_res_g, ed0.bkw_res_g + 1)

    def test_feedback_accepted_on_live_receipt(self) -> None:
        slip = self._issue_sample()
        res = self.svc.submit_bkw_feedback(slip.bkw_receipt_id, "confirm_ok", "2026-12-02T10:05:00Z")
        self.assertTrue(res["accepted"])
        self.assertEqual(res["feedback_count"], 1)

    def test_missing_receipt_returns_not_found(self) -> None:
        chk = self.svc.verify_bkw_receipt("ALR-MISSING-000")
        self.assertFalse(chk.bkw_valid)
        self.assertEqual(chk.bkw_block_reason, "BKW_RECEIPT_NOT_FOUND")

    def test_receipt_digest_deterministic(self) -> None:
        s1 = self._issue_sample()
        s2 = self._issue_sample()
        self.assertEqual(s1.bkw_edition_digest, s2.bkw_edition_digest)
        self.assertEqual(s1.bkw_receipt_id, s2.bkw_receipt_id)


if __name__ == "__main__":
    unittest.main()
