import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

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
from bookwatch.query_runner import run_bkw_query_plan, snapshot_bkw_alerts


class GazetteerVolStaleReceiptError(RuntimeError):
    def __init__(self, bkw_chk: GazetteerVolReceiptCheck) -> None:
        super().__init__(bkw_chk.bkw_block_reason)
        self.bkw_check = bkw_chk


def _bkw_order_signature(bkw_alerts: Sequence[Dict[str, Any]]) -> List[str]:
    """通知名单与顺位签名：只看卷册编号的排列。

    名单成员变化会改变序列，成员内顺位变化也会改变序列；分数漂移、临时占位转正
    等不改变排列的波动不算漂移。旧回执仅当该排列变化时才失效。
    """
    return [str(a.get("vol_id", "")) for a in bkw_alerts]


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
        bkw_query_params: Optional[Dict[str, Any]] = None,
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
        bkw_alerts = snapshot_bkw_alerts(bkw_plan)
        bkw_rparams = dict(bkw_query_params or {})
        bkw_rdig = bkw_compute_result_digest(bkw_plan.bkw_outcome_code, bkw_alerts)
        with self._bkw_conn:
            self._bkw_conn.execute(
                "INSERT OR REPLACE INTO bkw_issued_receipts "
                "(bkw_receipt_id, bkw_issued_at, bkw_query_text, bkw_outcome_code, bkw_editions_json, bkw_edition_digest, bkw_result_ids_json, bkw_feedback_cnt, "
                "bkw_result_digest, bkw_query_at, bkw_query_params_json, bkw_result_alerts_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT bkw_feedback_cnt FROM bkw_issued_receipts WHERE bkw_receipt_id = ?), 0), ?, ?, ?, ?)",
                (
                    bkw_rid,
                    bkw_at,
                    bkw_parsed.gazetteer_query,
                    bkw_plan.bkw_outcome_code,
                    json.dumps(bkw_editions.serialize_bkw_editions(), sort_keys=True),
                    bkw_dig,
                    json.dumps(list(bkw_iids), ensure_ascii=False),
                    bkw_rid,
                    bkw_rdig,
                    bkw_at,
                    json.dumps(bkw_rparams, sort_keys=True, ensure_ascii=False),
                    json.dumps(bkw_alerts, sort_keys=True, ensure_ascii=False),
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
            bkw_result_digest=bkw_rdig,
            bkw_query_at=bkw_at,
            bkw_result_alerts=tuple(bkw_alerts),
        )
        if bkw_export is not None:
            bkw_atomic_write_json(bkw_export, bkw_slip.serialize_bkw_receipt())
        return bkw_slip

    def load_bkw_receipt(self, bkw_receipt_id: str) -> Optional[AlertReceipt]:
        bkw_row = self._bkw_conn.execute(
            "SELECT bkw_receipt_id, bkw_issued_at, bkw_query_text, bkw_outcome_code, bkw_editions_json, bkw_edition_digest, bkw_result_ids_json, bkw_feedback_cnt, "
            "bkw_result_digest, bkw_query_at, bkw_query_params_json, bkw_result_alerts_json "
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
            bkw_result_digest=str(bkw_row[8] or ""),
            bkw_query_at=str(bkw_row[9] or ""),
            bkw_result_alerts=tuple(json.loads(bkw_row[11] or "[]")),
        )

    def load_bkw_query_params(self, bkw_receipt_id: str) -> Dict[str, Any]:
        bkw_row = self._bkw_conn.execute(
            "SELECT bkw_query_params_json FROM bkw_issued_receipts WHERE bkw_receipt_id = ?",
            (bkw_receipt_id,),
        ).fetchone()
        if bkw_row is None:
            return {}
        try:
            bkw_doc = json.loads(bkw_row[0] or "{}")
        except (TypeError, ValueError):
            return {}
        return bkw_doc if isinstance(bkw_doc, dict) else {}

    def recheck_bkw_alerts(self, bkw_slip: AlertReceipt) -> Optional[List[Dict[str, Any]]]:
        """以回执签发时的查询参数与评估时刻重跑同一链路，得到当下的通知名单。

        采样或入账晚于查询时刻的复检读数在重跑时会被时点过滤排除，因此补录数据
        只有在其采样时刻不晚于查询时刻时才可能进入本次排序。
        """
        if not bkw_slip.bkw_query_at:
            return None
        bkw_params = self.load_bkw_query_params(bkw_slip.bkw_receipt_id)
        if "limit" not in bkw_params:
            # 直接调用服务签发、未快照查询参数时无法忠实重放，交由调用方退回世代比对。
            return None
        bkw_at = bkw_slip.bkw_query_at
        try:
            bkw_fresh = run_bkw_query_plan(
                self._bkw_conn,
                bkw_slip.bkw_query_text,
                bkw_at=bkw_at,
                bkw_zone=str(bkw_params.get("zone", "")),
                bkw_limit=int(bkw_params.get("limit", 5)),
                bkw_user_id=bkw_params.get("user_id") or None,
                bkw_subject_id=str(bkw_params.get("subject_id", "")),
                bkw_layer=str(bkw_params.get("layer", "")),
                bkw_history=bkw_params.get("history") or None,
                bkw_recheck=True,
            )
        except (ValueError, KeyError, TypeError):
            return None
        return snapshot_bkw_alerts(bkw_fresh.bkw_plan)

    def verify_bkw_receipt(self, bkw_receipt_id: str) -> GazetteerVolReceiptCheck:
        bkw_slip = self.load_bkw_receipt(bkw_receipt_id)
        if bkw_slip is None:
            return GazetteerVolReceiptCheck(bkw_receipt_id=bkw_receipt_id, bkw_valid=False, bkw_block_reason="BKW_RECEIPT_NOT_FOUND")
        bkw_live = self.read_bkw_editions()

        if not bkw_slip.bkw_result_alerts:
            # 旧版回执没有名单快照，只能沿用四维世代严格比对。
            return bkw_compare_editions(bkw_receipt_id, bkw_slip.bkw_editions, bkw_live)

        bkw_now = self.recheck_bkw_alerts(bkw_slip)
        bkw_bound_ed = bkw_slip.bkw_editions.serialize_bkw_editions()
        bkw_live_ed = bkw_live.serialize_bkw_editions()
        if bkw_now is None:
            # 无法重跑（旧版回执缺查询参数）时保守退回世代比对。
            return bkw_compare_editions(bkw_receipt_id, bkw_slip.bkw_editions, bkw_live)

        # 遥测世代只增不减地记录补录流水，是否影响名单由上面的重跑结果判定；
        # 其余上游（词典/目录/禁售）变更仍按世代立即拦截。
        bkw_diffs = [
            sl for sl in ("lexicon", "catalog", "restriction")
            if bkw_bound_ed[sl] != bkw_live_ed[sl]
        ]
        bkw_order_changed = _bkw_order_signature(bkw_slip.bkw_result_alerts) != _bkw_order_signature(bkw_now)
        if not bkw_order_changed and not bkw_diffs:
            return GazetteerVolReceiptCheck(
                bkw_receipt_id=bkw_receipt_id,
                bkw_valid=True,
                bkw_block_reason="BKW_RECEIPT_VALID",
                bkw_mismatched=(),
                bkw_bound_ed=bkw_bound_ed,
                bkw_live_ed=bkw_live_ed,
                bkw_order_changed=False,
            )
        if bkw_diffs and not bkw_order_changed:
            bkw_reason = "BKW_STALE_EDITION_MISMATCH"
        elif bkw_order_changed:
            bkw_reason = "BKW_STALE_RESULT_ORDER"
        else:
            bkw_reason = "BKW_STALE_RESULT_SET"
        return GazetteerVolReceiptCheck(
            bkw_receipt_id=bkw_receipt_id,
            bkw_valid=False,
            bkw_block_reason=bkw_reason,
            bkw_mismatched=tuple(bkw_diffs),
            bkw_bound_ed=bkw_bound_ed,
            bkw_live_ed=bkw_live_ed,
            bkw_order_changed=bool(bkw_order_changed),
        )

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


def bkw_compute_result_digest(bkw_outcome: str, bkw_alerts: Sequence[Dict[str, Any]]) -> str:
    import hashlib

    bkw_body = json.dumps(
        {"outcome": bkw_outcome, "order": _bkw_order_signature(bkw_alerts), "pkg": "bookwatch"},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(bkw_body.encode("utf-8")).hexdigest()[:24]
