import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

from bookwatch.request_parser.contracts import GazetteerVolParsedQuery
from bookwatch.copyright_gate.contracts import GazetteerVolVisibilitySnapshot
from bookwatch.alert_prioritizer.contracts import GazetteerVolRankingPlan
from bookwatch.notify_receipt.contracts import GazetteerVolEditionVector, GazetteerVolReceiptCheck, AlertReceipt
from bookwatch.notify_receipt.alert_ledger import (
    bkw_atomic_write_json,
    bkw_build_receipt_id,
    bkw_compare_editions,
    bkw_compute_edition_digest,
)


class GazetteerVolStaleReceiptError(RuntimeError):
    def __init__(self, bkw_chk: GazetteerVolReceiptCheck) -> None:
        super().__init__(bkw_chk.bkw_block_reason)
        self.bkw_check = bkw_chk


class GazetteerVolAuditService:
    def __init__(self, bkw_conn: sqlite3.Connection) -> None:
        self._bkw_conn = bkw_conn

    def read_bkw_editions(self) -> GazetteerVolEditionVector:
        bkw_rows = self._bkw_conn.execute("SELECT bkw_domain_slot, bkw_generation FROM bkw_edition_ledger").fetchall()
        bkw_vals = {str(sl): int(gn) for sl, gn in bkw_rows}
        return GazetteerVolEditionVector(
            bkw_lex_g=bkw_vals.get("lexicon", 1),
            bkw_cat_g=bkw_vals.get("catalog", 1),
            bkw_res_g=bkw_vals.get("restriction", 1),
            bkw_tel_g=bkw_vals.get("telemetry", 1),
        )

    def issue_bkw_receipt(
        self,
        bkw_parsed: GazetteerVolParsedQuery,
        bkw_vis: GazetteerVolVisibilitySnapshot,
        bkw_plan: GazetteerVolRankingPlan,
        bkw_cat_gen: int,
        bkw_tel_gen: int,
        bkw_at: str,
        bkw_export: Optional[Path] = None,
    ) -> AlertReceipt:
        bkw_editions = GazetteerVolEditionVector(
            bkw_lex_g=bkw_parsed.bkw_lex_gen,
            bkw_cat_g=bkw_cat_gen,
            bkw_res_g=bkw_vis.bkw_rest_gen,
            bkw_tel_g=bkw_tel_gen,
        )
        bkw_iids = tuple(e.vol_id for e in bkw_plan.bkw_entries)
        bkw_dig = bkw_compute_edition_digest(bkw_editions, bkw_iids, bkw_plan.bkw_outcome_code)
        bkw_rid = bkw_build_receipt_id(bkw_at, bkw_parsed.gazetteer_query, bkw_dig)
        with self._bkw_conn:
            self._bkw_conn.execute(
                "INSERT OR REPLACE INTO bkw_issued_receipts "
                "(bkw_receipt_id, bkw_issued_at, bkw_query_text, bkw_outcome_code, bkw_editions_json, bkw_edition_digest, bkw_result_ids_json, bkw_feedback_cnt) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT bkw_feedback_cnt FROM bkw_issued_receipts WHERE bkw_receipt_id = ?), 0))",
                (
                    bkw_rid,
                    bkw_at,
                    bkw_parsed.gazetteer_query,
                    bkw_plan.bkw_outcome_code,
                    json.dumps(bkw_editions.serialize_bkw_editions(), sort_keys=True),
                    bkw_dig,
                    json.dumps(list(bkw_iids), ensure_ascii=False),
                    bkw_rid,
                ),
            )
        bkw_slip = AlertReceipt(
            bkw_receipt_id=bkw_rid,
            bkw_issued_at=bkw_at,
            bkw_query_text=bkw_parsed.gazetteer_query,
            bkw_outcome_code=bkw_plan.bkw_outcome_code,
            bkw_editions=bkw_editions,
            bkw_edition_digest=bkw_dig,
            bkw_item_ids=bkw_iids,
            bkw_feedback_cnt=0,
        )
        if bkw_export is not None:
            bkw_atomic_write_json(bkw_export, bkw_slip.serialize_bkw_receipt())
        return bkw_slip

    def load_bkw_receipt(self, bkw_receipt_id: str) -> Optional[AlertReceipt]:
        bkw_row = self._bkw_conn.execute(
            "SELECT bkw_receipt_id, bkw_issued_at, bkw_query_text, bkw_outcome_code, bkw_editions_json, bkw_edition_digest, bkw_result_ids_json, bkw_feedback_cnt "
            "FROM bkw_issued_receipts WHERE bkw_receipt_id = ?",
            (bkw_receipt_id,),
        ).fetchone()
        if bkw_row is None:
            return None
        bkw_ed = json.loads(bkw_row[4])
        return AlertReceipt(
            bkw_receipt_id=bkw_row[0],
            bkw_issued_at=bkw_row[1],
            bkw_query_text=bkw_row[2],
            bkw_outcome_code=bkw_row[3],
            bkw_editions=GazetteerVolEditionVector(
                bkw_lex_g=int(bkw_ed["lexicon"]),
                bkw_cat_g=int(bkw_ed["catalog"]),
                bkw_res_g=int(bkw_ed["restriction"]),
                bkw_tel_g=int(bkw_ed["telemetry"]),
            ),
            bkw_edition_digest=bkw_row[5],
            bkw_item_ids=tuple(json.loads(bkw_row[6])),
            bkw_feedback_cnt=int(bkw_row[7]),
        )

    def verify_bkw_receipt(self, bkw_receipt_id: str) -> GazetteerVolReceiptCheck:
        bkw_slip = self.load_bkw_receipt(bkw_receipt_id)
        if bkw_slip is None:
            return GazetteerVolReceiptCheck(bkw_receipt_id=bkw_receipt_id, bkw_valid=False, bkw_block_reason="BKW_RECEIPT_NOT_FOUND")
        bkw_live = self.read_bkw_editions()
        return bkw_compare_editions(bkw_receipt_id, bkw_slip.bkw_editions, bkw_live)

    def submit_bkw_feedback(self, bkw_receipt_id: str, bkw_note: str, bkw_at: str) -> Dict[str, Any]:
        bkw_chk = self.verify_bkw_receipt(bkw_receipt_id)
        if not bkw_chk.bkw_valid:
            raise GazetteerVolStaleReceiptError(bkw_chk)
        with self._bkw_conn:
            self._bkw_conn.execute(
                "UPDATE bkw_issued_receipts SET bkw_feedback_cnt = bkw_feedback_cnt + 1 WHERE bkw_receipt_id = ?",
                (bkw_receipt_id,),
            )
            self._bkw_conn.execute(
                "INSERT INTO bkw_runtime_state (bkw_state_key, bkw_state_json, bkw_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(bkw_state_key) DO UPDATE SET bkw_state_json=excluded.bkw_state_json, bkw_updated_at=excluded.bkw_updated_at",
                (f"bkw_fb:{bkw_receipt_id}", json.dumps({"note": bkw_note, "at": bkw_at}, ensure_ascii=False), bkw_at),
            )
        bkw_upd = self.load_bkw_receipt(bkw_receipt_id)
        return {
            "receipt_id": bkw_receipt_id,
            "accepted": True,
            "feedback_count": bkw_upd.bkw_feedback_cnt if bkw_upd else 1,
            "live_editions": bkw_chk.bkw_live_ed,
        }
