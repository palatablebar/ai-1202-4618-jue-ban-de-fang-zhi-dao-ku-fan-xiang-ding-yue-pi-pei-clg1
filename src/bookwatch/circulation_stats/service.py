import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from bookwatch.arrival_catalog.contracts import GazetteerVolCatalogItem
from bookwatch.circulation_stats.contracts import GazetteerVolSignalBundle, GazetteerVolTelemetryPoint
from bookwatch.circulation_stats.condition_feed import (
    bkw_compute_srm_guardrail,
    bkw_convert_to_canonical_unit,
    bkw_resolve_point_in_time_signals,
)


class GazetteerVolTelemetryService:
    def __init__(self, bkw_conn: sqlite3.Connection) -> None:
        self._bkw_conn = bkw_conn

    def current_bkw_tel_gen(self) -> int:
        bkw_row = self._bkw_conn.execute(
            "SELECT bkw_generation FROM bkw_edition_ledger WHERE bkw_domain_slot = ?",
            ("telemetry",),
        ).fetchone()
        return int(bkw_row[0]) if bkw_row else 1

    def active_bkw_schema(self) -> str:
        bkw_row = self._bkw_conn.execute(
            "SELECT bkw_state_json FROM bkw_runtime_state WHERE bkw_state_key = ?",
            ("bkw_telemetry_schema",),
        ).fetchone()
        return str(bkw_row[0]) if bkw_row else "v2"

    def list_bkw_points(self) -> List[GazetteerVolTelemetryPoint]:
        bkw_rows = self._bkw_conn.execute(
            "SELECT vol_id, bkw_obs_val, bkw_obs_unit, bkw_schema_ver, bkw_sampled_at, bkw_arrived_at, bkw_exp_arm, bkw_arm_impr, bkw_arm_fail "
            "FROM bkw_telemetry_feed ORDER BY bkw_sampled_at ASC, bkw_arrived_at ASC"
        ).fetchall()
        return [
            GazetteerVolTelemetryPoint(
                vol_id=r[0],
                bkw_obs_val=float(r[1]),
                bkw_obs_unit=r[2],
                bkw_schema_ver=r[3],
                bkw_sampled_at=r[4],
                bkw_arrived_at=r[5],
                bkw_exp_arm=r[6],
                bkw_arm_impr=int(r[7]),
                bkw_arm_fail=int(r[8]),
            )
            for r in bkw_rows
        ]

    def ingest_bkw_point(self, bkw_payload: Dict[str, Any], bkw_at: str) -> Dict[str, Any]:
        bkw_tid = str(bkw_payload.get("vol_id", bkw_payload.get("item_id", ""))).strip()
        bkw_u = str(bkw_payload.get("unit", "grade")).strip()
        bkw_sv = str(bkw_payload.get("schema_ver", "v2")).strip()
        bkw_sa = str(bkw_payload.get("sampled_at", bkw_at)).strip()
        bkw_ia = str(bkw_payload.get("ingested_at", bkw_at)).strip()
        bkw_rv = float(bkw_payload.get("value", bkw_payload.get("raw_value", 0.0)))
        bkw_cv, bkw_cu = bkw_convert_to_canonical_unit(bkw_rv, bkw_u)
        bkw_arm = str(bkw_payload.get("arm", "")).strip()
        bkw_exp = int(bkw_payload.get("exposures", 0))
        bkw_fl = int(bkw_payload.get("failures", 0))
        if not bkw_tid:
            raise ValueError("BKW_MISSING_TELEMETRY_ID")
        with self._bkw_conn:
            self._bkw_conn.execute(
                "INSERT INTO bkw_telemetry_feed "
                "(vol_id, bkw_obs_val, bkw_obs_unit, bkw_schema_ver, bkw_sampled_at, bkw_arrived_at, bkw_exp_arm, bkw_arm_impr, bkw_arm_fail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (bkw_tid, bkw_rv, bkw_u, bkw_sv, bkw_sa, bkw_ia, bkw_arm, bkw_exp, bkw_fl),
            )
            self._bkw_conn.execute(
                "INSERT INTO bkw_runtime_state (bkw_state_key, bkw_state_json, bkw_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(bkw_state_key) DO UPDATE SET bkw_state_json=excluded.bkw_state_json, bkw_updated_at=excluded.bkw_updated_at",
                ("bkw_telemetry_schema", bkw_sv, bkw_at),
            )
            self._bkw_conn.execute(
                "UPDATE bkw_edition_ledger SET bkw_generation = bkw_generation + 1, bkw_updated_at = ? WHERE bkw_domain_slot = ?",
                (bkw_at, "telemetry"),
            )
        return {
            "vol_id": bkw_tid,
            "canonical_value": bkw_cv,
            "canonical_unit": bkw_cu,
            "schema_ver": bkw_sv,
            "telemetry_generation": self.current_bkw_tel_gen(),
        }

    def resolve_bkw_bundle(
        self,
        book_arrivals: Sequence[GazetteerVolCatalogItem],
        bkw_at: str,
        bkw_scope_ids: Optional[Sequence[str]] = None,
        bkw_recheck: bool = False,
    ) -> GazetteerVolSignalBundle:
        bkw_readings = self.list_bkw_points()
        bkw_res = bkw_resolve_point_in_time_signals(
            book_arrivals,
            bkw_readings,
            bkw_at,
            bkw_scope_ids=bkw_scope_ids,
            bkw_recheck=bkw_recheck,
        )
        bkw_grd = bkw_compute_srm_guardrail(bkw_readings, bkw_at)
        return GazetteerVolSignalBundle(
            bkw_tel_gen=self.current_bkw_tel_gen(),
            bkw_active_schema=self.active_bkw_schema(),
            bkw_signals=bkw_res,
            bkw_guardrail=bkw_grd,
        )
