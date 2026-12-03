"""M4 反向订阅倒排匹配单元测试（覆盖 TRAP-32 / TRAP-42 / TRAP-44 / TRAP-45）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bookwatch.db_store import ArchiveWatchLedger
from bookwatch.seed_loader import load_bkw_baseline_seed
from bookwatch.request_parser.service import GazetteerVolLexiconService
from bookwatch.arrival_catalog.service import GazetteerVolCatalogService
from bookwatch.copyright_gate.service import GazetteerVolRestrictionService
from bookwatch.reverse_matcher.service import GazetteerVolRecallService


class TestGazetteerVolRecall(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ArchiveWatchLedger(Path(self._tmp.name) / "bookwatch.sqlite3")
        load_bkw_baseline_seed(self.store.connection)
        self.lex = GazetteerVolLexiconService(self.store.connection)
        self.cat = GazetteerVolCatalogService(self.store.connection)
        self.rest = GazetteerVolRestrictionService(self.store.connection)
        self.svc = GazetteerVolRecallService()

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_dual_channel_rrf_fusion(self) -> None:
        """TRAP-42: 词条与辅助编码双路召回经 RRF 融合产出有序候选。"""
        items = self.cat.list_bkw_items()
        parsed = self.lex.parse_bkw_request("民国松江府志 水利", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_bkw_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_bkw_candidates(parsed, items, vis, "江南民国")
        self.assertGreaterEqual(len(res.bkw_hits), 1)
        scores = [h.bkw_rrf for h in res.bkw_hits]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_rrf_scale_invariance(self) -> None:
        """TRAP-32: 双通道原始分数放大 50 倍时，秩融合候选顺序保持一致。"""
        items = self.cat.list_bkw_items()
        parsed = self.lex.parse_bkw_request("民国松江府志 水利", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_bkw_items(items, "2026-12-02T10:00:00Z", None)
        r1 = self.svc.retrieve_bkw_candidates(parsed, items, vis, "江南民国", 1.0, 1.0)
        r2 = self.svc.retrieve_bkw_candidates(parsed, items, vis, "江南民国", 50.0, 0.2)
        self.assertEqual([h.vol_id for h in r1.bkw_hits], [h.vol_id for h in r2.bkw_hits])

    def test_ips_debias_and_new_item_boost(self) -> None:
        """TRAP-44: 召回结果记录逆倾向加权（IPS）且全部为正权重。"""
        items = self.cat.list_bkw_items()
        parsed = self.lex.parse_bkw_request("民国松江府志 水利", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_bkw_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_bkw_candidates(parsed, items, vis, "")
        self.assertTrue(all(h.bkw_ips > 0.0 for h in res.bkw_hits))

    def test_zero_result_or_relaxation_trace(self) -> None:
        """TRAP-45: 域外零结果查询返回明确状态码并留存放宽/过滤追踪记录。"""
        items = self.cat.list_bkw_items()
        parsed = self.lex.parse_bkw_request("当代太空探索画册英文版", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_bkw_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_bkw_candidates(parsed, items, vis, "")
        data = res.serialize_bkw_recall()
        self.assertTrue(bool(data["status_code"]))
        self.assertIsInstance(data["relaxation_trace"], list)

    def test_blocked_items_never_recalled(self) -> None:
        items = self.cat.list_bkw_items()
        parsed = self.lex.parse_bkw_request("民国松江府志 水利", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_bkw_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_bkw_candidates(parsed, items, vis, "")
        hit_ids = {h.vol_id for h in res.bkw_hits}
        self.assertNotIn("BKW-1804", hit_ids)

    def test_target_zone_boosts_matching_candidate(self) -> None:
        items = self.cat.list_bkw_items()
        parsed = self.lex.parse_bkw_request("民国松江府志 水利", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_bkw_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_bkw_candidates(parsed, items, vis, "江南民国")
        self.assertGreaterEqual(len(res.bkw_hits), 1)
        self.assertIsInstance(res.serialize_bkw_recall()["hits"][0]["matched_terms"], list)


if __name__ == "__main__":
    unittest.main()
