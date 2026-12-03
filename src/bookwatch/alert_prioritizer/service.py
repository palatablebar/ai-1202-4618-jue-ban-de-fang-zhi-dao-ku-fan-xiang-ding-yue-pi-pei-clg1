import json
import sqlite3
from typing import Any, Dict, Optional, Sequence

from bookwatch.arrival_catalog.contracts import GazetteerVolCatalogItem
from bookwatch.reverse_matcher.contracts import GazetteerVolRecallResult
from bookwatch.circulation_stats.contracts import GazetteerVolSignalBundle
from bookwatch.alert_prioritizer.contracts import GazetteerVolRankingPlan
from bookwatch.alert_prioritizer.notify_rank import bkw_select_entries


class GazetteerVolRankerService:
    def __init__(self, bkw_conn: Optional[sqlite3.Connection] = None) -> None:
        self._bkw_conn = bkw_conn

    def is_bkw_breaker_tripped(self) -> bool:
        if self._bkw_conn is None:
            return False
        bkw_row = self._bkw_conn.execute(
            "SELECT bkw_state_json FROM bkw_runtime_state WHERE bkw_state_key = ?",
            ("bkw_experiment_breaker",),
        ).fetchone()
        return bool(json.loads(bkw_row[0]).get("tripped", False)) if bkw_row else False

    def trip_bkw_breaker(self, bkw_rsn: str, bkw_at: str) -> Dict[str, Any]:
        if self._bkw_conn is None:
            return {"tripped": True, "reason": bkw_rsn}
        bkw_doc = json.dumps({"tripped": True, "reason": bkw_rsn}, ensure_ascii=False)
        with self._bkw_conn:
            self._bkw_conn.execute(
                "INSERT INTO bkw_runtime_state (bkw_state_key, bkw_state_json, bkw_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(bkw_state_key) DO UPDATE SET bkw_state_json=excluded.bkw_state_json, bkw_updated_at=excluded.bkw_updated_at",
                ("bkw_experiment_breaker", bkw_doc, bkw_at),
            )
            self._bkw_conn.execute(
                "UPDATE bkw_edition_ledger SET bkw_generation = bkw_generation + 1, bkw_updated_at = ? WHERE bkw_domain_slot = ?",
                (bkw_at, "restriction"),
            )
        return {"tripped": True, "reason": bkw_rsn}

    def reset_bkw_breaker(self, bkw_at: str) -> Dict[str, Any]:
        if self._bkw_conn is None:
            return {"tripped": False}
        bkw_doc = json.dumps({"tripped": False, "reason": ""}, ensure_ascii=False)
        with self._bkw_conn:
            self._bkw_conn.execute(
                "INSERT INTO bkw_runtime_state (bkw_state_key, bkw_state_json, bkw_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(bkw_state_key) DO UPDATE SET bkw_state_json=excluded.bkw_state_json, bkw_updated_at=excluded.bkw_updated_at",
                ("bkw_experiment_breaker", bkw_doc, bkw_at),
            )
        return {"tripped": False}

    def rank_bkw_candidates(
        self,
        bkw_rec: GazetteerVolRecallResult,
        book_arrivals: Sequence[GazetteerVolCatalogItem],
        bkw_bundle: GazetteerVolSignalBundle,
        bkw_limit: int = 5,
        bkw_subj: str = "",
        bkw_layer: str = "",
        bkw_at: str = "2026-12-02T10:00:00Z",
    ) -> GazetteerVolRankingPlan:
        if not bkw_rec.bkw_hits:
            bkw_ref = "BKW_REFUSED_NO_AUTHORIZED_EVIDENCE" if "subscription" == "dialog_rag" else ""
            return GazetteerVolRankingPlan(bkw_outcome_code=bkw_rec.bkw_status, bkw_entries=(), bkw_answer=bkw_ref)
        bkw_imap = {it.vol_id: it for it in book_arrivals}
        bkw_ents = bkw_select_entries(bkw_rec.bkw_hits, bkw_imap, bkw_bundle.bkw_signals, bkw_limit=bkw_limit)
        return GazetteerVolRankingPlan(bkw_outcome_code=bkw_rec.bkw_status, bkw_entries=tuple(bkw_ents))
