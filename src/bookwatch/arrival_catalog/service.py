import json
import sqlite3
from typing import Any, Dict, List, Sequence

from bookwatch.arrival_catalog.contracts import GazetteerVolCatalogItem, GazetteerVolEditionRecord, GazetteerVolStageSummary
from bookwatch.arrival_catalog.accession_delta import (
    bkw_deserialize_catalog,
    bkw_serialize_catalog,
    bkw_validate_stage_rows,
)


class GazetteerVolCatalogConflictError(RuntimeError):
    pass


class GazetteerVolCatalogService:
    def __init__(self, bkw_conn: sqlite3.Connection) -> None:
        self._bkw_conn = bkw_conn

    def current_bkw_cat_gen(self) -> int:
        bkw_row = self._bkw_conn.execute(
            "SELECT bkw_generation FROM bkw_edition_ledger WHERE bkw_domain_slot = ?",
            ("catalog",),
        ).fetchone()
        return int(bkw_row[0]) if bkw_row else 1

    def list_bkw_items(self) -> List[GazetteerVolCatalogItem]:
        bkw_rows = self._bkw_conn.execute(
            "SELECT vol_id, gazetteer_title, province_era, gazetteer_code, gazetteer_tags_json, preservation_grade, "
            "bkw_base_score, gazetteer_exp_pos, gazetteer_is_new, bkw_win_start, bkw_win_end, gazetteer_meta_json "
            "FROM bkw_active_gazetteers ORDER BY vol_id ASC"
        ).fetchall()
        return [
            GazetteerVolCatalogItem(
                vol_id=r[0],
                gazetteer_title=r[1],
                province_era=r[2],
                gazetteer_code=r[3],
                bkw_tags=tuple(json.loads(r[4])),
                preservation_grade=float(r[5]),
                bkw_base_score=float(r[6]),
                gazetteer_exp_pos=int(r[7]),
                gazetteer_is_new=bool(r[8]),
                bkw_win_start=r[9],
                bkw_win_end=r[10],
                bkw_meta=json.loads(r[11]),
            )
            for r in bkw_rows
        ]

    def stage_bkw_batch(self, bkw_batch_id: str, bkw_rows: Sequence[Dict[str, Any]], bkw_at: str) -> GazetteerVolStageSummary:
        bkw_bid = bkw_batch_id.strip()
        if not bkw_bid:
            raise ValueError("BKW_EMPTY_BATCH_ID")
        bkw_ok, bkw_bad = bkw_validate_stage_rows(bkw_rows)
        with self._bkw_conn:
            self._bkw_conn.execute("DELETE FROM bkw_staged_gazetteers WHERE bkw_batch_id = ?", (bkw_bid,))
            for book_arrival in bkw_ok:
                self._bkw_conn.execute(
                    "INSERT INTO bkw_staged_gazetteers (bkw_batch_id, vol_id, bkw_snapshot_json, bkw_updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (bkw_bid, book_arrival.vol_id, json.dumps(book_arrival.serialize_bkw_item(), ensure_ascii=False), bkw_at),
                )
        return GazetteerVolStageSummary(bkw_batch_id=bkw_bid, bkw_accepted_n=len(bkw_ok), bkw_rejected_rows=tuple(bkw_bad))

    def _save_bkw_snapshot(self, bkw_gen: int, bkw_act: str, bkw_at: str) -> GazetteerVolEditionRecord:
        bkw_cur = self.list_bkw_items()
        bkw_blob = bkw_serialize_catalog(bkw_cur)
        self._bkw_conn.execute(
            "INSERT OR REPLACE INTO bkw_catalog_snapshots (bkw_generation, bkw_source_action, bkw_updated_at, bkw_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (bkw_gen, bkw_act, bkw_at, bkw_blob),
        )
        return GazetteerVolEditionRecord(bkw_generation=bkw_gen, bkw_item_n=len(bkw_cur), bkw_source_action=bkw_act, bkw_pub_at=bkw_at)

    def _upsert_bkw_row(self, book_arrival: GazetteerVolCatalogItem) -> None:
        self._bkw_conn.execute(
            "INSERT INTO bkw_active_gazetteers "
            "(vol_id, gazetteer_title, province_era, gazetteer_code, gazetteer_tags_json, preservation_grade, "
            "bkw_base_score, gazetteer_exp_pos, gazetteer_is_new, bkw_win_start, bkw_win_end, gazetteer_meta_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(vol_id) DO UPDATE SET "
            "gazetteer_title=excluded.gazetteer_title, province_era=excluded.province_era, gazetteer_code=excluded.gazetteer_code, "
            "gazetteer_tags_json=excluded.gazetteer_tags_json, preservation_grade=excluded.preservation_grade, "
            "bkw_base_score=excluded.bkw_base_score, gazetteer_exp_pos=excluded.gazetteer_exp_pos, "
            "gazetteer_is_new=excluded.gazetteer_is_new, bkw_win_start=excluded.bkw_win_start, "
            "bkw_win_end=excluded.bkw_win_end, gazetteer_meta_json=excluded.gazetteer_meta_json",
            (
                book_arrival.vol_id,
                book_arrival.gazetteer_title,
                book_arrival.province_era,
                book_arrival.gazetteer_code,
                json.dumps(list(book_arrival.bkw_tags), ensure_ascii=False),
                book_arrival.preservation_grade,
                book_arrival.bkw_base_score,
                book_arrival.gazetteer_exp_pos,
                1 if book_arrival.gazetteer_is_new else 0,
                book_arrival.bkw_win_start,
                book_arrival.bkw_win_end,
                json.dumps(book_arrival.bkw_meta, ensure_ascii=False),
            ),
        )

    def publish_bkw_batch(self, bkw_batch_id: str, bkw_exp_gen: int, bkw_at: str) -> GazetteerVolEditionRecord:
        bkw_live = self.current_bkw_cat_gen()
        if int(bkw_exp_gen) != bkw_live:
            raise GazetteerVolCatalogConflictError(f"BKW_STALE_GENERATION: expected={bkw_exp_gen} live={bkw_live}")
        bkw_staged = self._bkw_conn.execute(
            "SELECT bkw_snapshot_json FROM bkw_staged_gazetteers WHERE bkw_batch_id = ? ORDER BY vol_id ASC",
            (bkw_batch_id,),
        ).fetchall()
        if not bkw_staged:
            raise ValueError(f"BKW_EMPTY_STAGE_BATCH: {bkw_batch_id}")
        with self._bkw_conn:
            bkw_has = self._bkw_conn.execute("SELECT 1 FROM bkw_catalog_snapshots WHERE bkw_generation = ?", (bkw_live,)).fetchone()
            if bkw_has is None:
                self._save_bkw_snapshot(bkw_live, "baseline", bkw_at)
            for (bkw_pstr,) in bkw_staged:
                book_arrival = bkw_deserialize_catalog("[" + bkw_pstr + "]")[0]
                self._upsert_bkw_row(book_arrival)
            self._bkw_conn.execute("DELETE FROM bkw_staged_gazetteers WHERE bkw_batch_id = ?", (bkw_batch_id,))
            bkw_next = bkw_live + 1
            self._bkw_conn.execute(
                "UPDATE bkw_edition_ledger SET bkw_generation = ?, bkw_updated_at = ? WHERE bkw_domain_slot = ?",
                (bkw_next, bkw_at, "catalog"),
            )
            return self._save_bkw_snapshot(bkw_next, f"publish:{bkw_batch_id}", bkw_at)

    def restore_bkw_generation(self, bkw_target_gen: int, bkw_exp_gen: int, bkw_at: str) -> GazetteerVolEditionRecord:
        bkw_live = self.current_bkw_cat_gen()
        if int(bkw_exp_gen) != bkw_live:
            raise GazetteerVolCatalogConflictError(f"BKW_STALE_GENERATION: expected={bkw_exp_gen} live={bkw_live}")
        bkw_snap = self._bkw_conn.execute(
            "SELECT bkw_snapshot_json FROM bkw_catalog_snapshots WHERE bkw_generation = ?",
            (int(bkw_target_gen),),
        ).fetchone()
        if bkw_snap is None:
            raise ValueError(f"BKW_UNKNOWN_SNAPSHOT: {bkw_target_gen}")
        book_arrivals = bkw_deserialize_catalog(bkw_snap[0])
        with self._bkw_conn:
            self._bkw_conn.execute("DELETE FROM bkw_active_gazetteers")
            for book_arrival in book_arrivals:
                self._upsert_bkw_row(book_arrival)
            bkw_next = bkw_live + 1
            self._bkw_conn.execute(
                "UPDATE bkw_edition_ledger SET bkw_generation = ?, bkw_updated_at = ? WHERE bkw_domain_slot = ?",
                (bkw_next, bkw_at, "catalog"),
            )
            return self._save_bkw_snapshot(bkw_next, f"restore:{bkw_target_gen}", bkw_at)
