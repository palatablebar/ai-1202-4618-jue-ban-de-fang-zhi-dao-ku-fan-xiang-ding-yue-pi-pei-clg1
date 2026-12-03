import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from bookwatch.arrival_catalog.contracts import GazetteerVolCatalogItem
from bookwatch.copyright_gate.contracts import (
    GazetteerVolAccessGrant,
    GazetteerVolRestrictionRule,
    GazetteerVolVisibilitySnapshot,
)
from bookwatch.copyright_gate.embargo_rules import bkw_evaluate_visibility


class GazetteerVolRestrictionService:
    def __init__(self, bkw_conn: sqlite3.Connection) -> None:
        self._bkw_conn = bkw_conn

    def current_bkw_rest_gen(self) -> int:
        bkw_row = self._bkw_conn.execute(
            "SELECT bkw_generation FROM bkw_edition_ledger WHERE bkw_domain_slot = ?",
            ("restriction",),
        ).fetchone()
        return int(bkw_row[0]) if bkw_row else 1

    def list_bkw_restrictions(self) -> List[GazetteerVolRestrictionRule]:
        bkw_rows = self._bkw_conn.execute(
            "SELECT vol_id, bkw_block_reason, bkw_win_start, bkw_win_end, bkw_is_blocked "
            "FROM bkw_restriction_rules ORDER BY vol_id ASC, bkw_win_start ASC"
        ).fetchall()
        return [
            GazetteerVolRestrictionRule(
                vol_id=r[0],
                bkw_block_reason=r[1],
                bkw_win_start=r[2],
                bkw_win_end=r[3],
                bkw_is_blocked=bool(r[4]),
            )
            for r in bkw_rows
        ]

    def set_bkw_restriction(self, bkw_payload: Dict[str, Any], bkw_at: str) -> Dict[str, Any]:
        bkw_tid = str(bkw_payload.get("vol_id", bkw_payload.get("item_id", ""))).strip()
        bkw_rc = str(bkw_payload.get("reason", bkw_payload.get("reason_code", "BKW_MANUAL_HOLD"))).strip()
        bkw_ws = str(bkw_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        bkw_we = str(bkw_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        bkw_sp = bool(bkw_payload.get("suspended", True))
        if not bkw_tid or bkw_we <= bkw_ws:
            raise ValueError("BKW_INVALID_RESTRICTION")
        with self._bkw_conn:
            self._bkw_conn.execute(
                "INSERT INTO bkw_restriction_rules (vol_id, bkw_block_reason, bkw_win_start, bkw_win_end, bkw_is_blocked) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(vol_id, bkw_win_start) DO UPDATE SET "
                "bkw_block_reason=excluded.bkw_block_reason, bkw_win_end=excluded.bkw_win_end, bkw_is_blocked=excluded.bkw_is_blocked",
                (bkw_tid, bkw_rc, bkw_ws, bkw_we, 1 if bkw_sp else 0),
            )
            self._bkw_conn.execute(
                "UPDATE bkw_edition_ledger SET bkw_generation = bkw_generation + 1, bkw_updated_at = ? WHERE bkw_domain_slot = ?",
                (bkw_at, "restriction"),
            )
        return {"vol_id": bkw_tid, "suspended": bkw_sp, "restriction_generation": self.current_bkw_rest_gen()}

    def upsert_bkw_grant(self, bkw_payload: Dict[str, Any], bkw_at: str) -> Dict[str, Any]:
        bkw_uid = str(bkw_payload.get("user_id", "")).strip()
        bkw_ten = str(bkw_payload.get("tenant", "")).strip()
        bkw_rol = str(bkw_payload.get("role", "")).strip()
        bkw_ws = str(bkw_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        bkw_we = str(bkw_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        bkw_rev = bool(bkw_payload.get("revoked", False))
        if not bkw_uid or bkw_we <= bkw_ws:
            raise ValueError("BKW_INVALID_GRANT")
        bkw_k = f"bkw_grant:{bkw_uid}"
        bkw_doc = json.dumps(
            {"user_id": bkw_uid, "tenant": bkw_ten, "role": bkw_rol, "win_start": bkw_ws, "win_end": bkw_we, "revoked": bkw_rev},
            ensure_ascii=False,
        )
        with self._bkw_conn:
            self._bkw_conn.execute(
                "INSERT INTO bkw_runtime_state (bkw_state_key, bkw_state_json, bkw_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(bkw_state_key) DO UPDATE SET bkw_state_json=excluded.bkw_state_json, bkw_updated_at=excluded.bkw_updated_at",
                (bkw_k, bkw_doc, bkw_at),
            )
            self._bkw_conn.execute(
                "UPDATE bkw_edition_ledger SET bkw_generation = bkw_generation + 1, bkw_updated_at = ? WHERE bkw_domain_slot = ?",
                (bkw_at, "restriction"),
            )
        return {"user_id": bkw_uid, "revoked": bkw_rev, "restriction_generation": self.current_bkw_rest_gen()}

    def get_bkw_grant(self, bkw_uid: Optional[str]) -> Optional[GazetteerVolAccessGrant]:
        if not bkw_uid:
            return None
        bkw_row = self._bkw_conn.execute(
            "SELECT bkw_state_json FROM bkw_runtime_state WHERE bkw_state_key = ?",
            (f"bkw_grant:{bkw_uid}",),
        ).fetchone()
        if bkw_row is None:
            return None
        bkw_d = json.loads(bkw_row[0])
        return GazetteerVolAccessGrant(
            bkw_user_id=str(bkw_d["user_id"]),
            bkw_tenant=str(bkw_d["tenant"]),
            bkw_role=str(bkw_d["role"]),
            bkw_win_start=str(bkw_d["win_start"]),
            bkw_win_end=str(bkw_d["win_end"]),
            bkw_revoked=bool(bkw_d["revoked"]),
        )

    def evaluate_bkw_items(
        self,
        book_arrivals: Sequence[GazetteerVolCatalogItem],
        bkw_at: str,
        bkw_uid: Optional[str] = None,
    ) -> GazetteerVolVisibilitySnapshot:
        bkw_gr = self.get_bkw_grant(bkw_uid)
        bkw_vids, bkw_blk, bkw_am, bkw_mr = bkw_evaluate_visibility(
            book_arrivals, self.list_bkw_restrictions(), bkw_at, bkw_grant=bkw_gr
        )
        return GazetteerVolVisibilitySnapshot(
            bkw_rest_gen=self.current_bkw_rest_gen(),
            bkw_visible_ids=tuple(bkw_vids),
            bkw_blocked=tuple(bkw_blk),
            bkw_all_masked=bkw_am,
            bkw_mask_reason=bkw_mr,
        )
