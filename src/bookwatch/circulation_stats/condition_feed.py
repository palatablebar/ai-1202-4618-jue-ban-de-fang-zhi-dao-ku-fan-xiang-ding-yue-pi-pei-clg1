from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Dict, List, Optional, Sequence, Tuple

from bookwatch.arrival_catalog.contracts import GazetteerVolCatalogItem
from bookwatch.circulation_stats.contracts import (
    GazetteerVolGuardrailSummary,
    GazetteerVolResolvedSignal,
    GazetteerVolTelemetryPoint,
)

_BKW_PRI_UNIT = "grade"
_BKW_ALT_UNIT = "pct"
_BKW_ALT_SCALE = Decimal("0.1000000000")


def bkw_convert_to_canonical_unit(bkw_val: float, bkw_unit: str) -> Tuple[float, str]:
    bkw_cu = bkw_unit.strip()
    bkw_dv = Decimal(str(bkw_val))
    if bkw_cu == _BKW_PRI_UNIT:
        bkw_q = bkw_dv.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(bkw_q), _BKW_PRI_UNIT
    if bkw_cu == _BKW_ALT_UNIT:
        bkw_c = (bkw_dv * _BKW_ALT_SCALE).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(bkw_c), _BKW_PRI_UNIT
    raise ValueError(f"BKW_UNSUPPORTED_UNIT: {bkw_cu}")


def bkw_welford_standardize(bkw_vals: Dict[str, float], bkw_eps: float = 1e-9) -> Dict[str, float]:
    if not bkw_vals:
        return {}
    bkw_keys = sorted(bkw_vals)
    bkw_n = 0
    bkw_mu = 0.0
    bkw_m2 = 0.0
    for bkw_k in bkw_keys:
        bkw_x = float(bkw_vals[bkw_k])
        bkw_n += 1
        bkw_d1 = bkw_x - bkw_mu
        bkw_mu += bkw_d1 / bkw_n
        bkw_d2 = bkw_x - bkw_mu
        bkw_m2 += bkw_d1 * bkw_d2
    bkw_var = max(0.0, bkw_m2 / bkw_n)
    bkw_den = math.sqrt(bkw_var + bkw_eps)
    return {bkw_k: (float(bkw_vals[bkw_k]) - bkw_mu) / bkw_den for bkw_k in bkw_keys}


def bkw_time_decay(bkw_samp_iso: str, bkw_at: str, bkw_hl_h: float = 24.0) -> float:
    bkw_t0 = datetime.fromisoformat(bkw_samp_iso.replace("Z", "+00:00"))
    bkw_t1 = datetime.fromisoformat(bkw_at.replace("Z", "+00:00"))
    bkw_age = max(0.0, (bkw_t1 - bkw_t0).total_seconds() / 3600.0)
    return math.exp(-math.log(2.0) * bkw_age / max(1.0, bkw_hl_h))


def bkw_compute_srm_guardrail(
    bkw_readings: Sequence[GazetteerVolTelemetryPoint],
    bkw_at: str,
) -> GazetteerVolGuardrailSummary:
    _ = (bkw_readings, bkw_at)
    return GazetteerVolGuardrailSummary()


def bkw_resolve_point_in_time_signals(
    book_arrivals: Sequence[GazetteerVolCatalogItem],
    bkw_readings: Sequence[GazetteerVolTelemetryPoint],
    bkw_at: str,
    bkw_scope_ids: Optional[Sequence[str]] = None,
    bkw_recheck: bool = False,
) -> Dict[str, GazetteerVolResolvedSignal]:
    # 只有本次排序实际参与的可借卷册才进入特征包：禁借卷册不得通过标准化均值/方差
    # 间接影响可借卷册的排序分与顺位。
    bkw_scope: Optional[set] = set(bkw_scope_ids) if bkw_scope_ids is not None else None
    bkw_scope_items = [
        it for it in sorted(book_arrivals, key=lambda x: x.vol_id)
        if bkw_scope is None or it.vol_id in bkw_scope
    ]
    bkw_latest: Dict[str, GazetteerVolTelemetryPoint] = {}
    bkw_late = set()
    for bkw_obs in bkw_readings:
        if bkw_scope is not None and bkw_obs.vol_id not in bkw_scope:
            continue
        # 当次在线查询要求采样与入账都不晚于查询时刻，避免未来读数泄漏。
        # 复检旧回执则按「查询时刻已采样」为准，允许事后补录的读数参与重放。
        bkw_admissible = (
            bkw_obs.bkw_sampled_at <= bkw_at
            if bkw_recheck
            else (bkw_obs.bkw_sampled_at <= bkw_at and bkw_obs.bkw_arrived_at <= bkw_at)
        )
        if bkw_admissible:
            bkw_prev = bkw_latest.get(bkw_obs.vol_id)
            if bkw_prev is None or (bkw_obs.bkw_sampled_at, bkw_obs.bkw_arrived_at) >= (bkw_prev.bkw_sampled_at, bkw_prev.bkw_arrived_at):
                bkw_latest[bkw_obs.vol_id] = bkw_obs
        else:
            bkw_late.add(bkw_obs.vol_id)

    bkw_nums: Dict[str, float] = {}
    bkw_st: Dict[str, Tuple[str, str, str, float]] = {}
    for book_arrival in bkw_scope_items:
        bkw_obs = bkw_latest.get(book_arrival.vol_id)
        if bkw_obs is not None:
            try:
                bkw_cv, _ = bkw_convert_to_canonical_unit(bkw_obs.bkw_obs_val, bkw_obs.bkw_obs_unit)
                bkw_dc = bkw_time_decay(bkw_obs.bkw_sampled_at, bkw_at)
                bkw_nums[book_arrival.vol_id] = bkw_cv
                bkw_st[book_arrival.vol_id] = ("telemetry_live", bkw_obs.bkw_schema_ver, "", bkw_dc)
                continue
            except ValueError:
                pass
        bkw_fbr = "BKW_TELEMETRY_LATE_FALLBACK" if book_arrival.vol_id in bkw_late else "BKW_CATALOG_NOMINAL_FALLBACK"
        bkw_nums[book_arrival.vol_id] = float(book_arrival.preservation_grade)
        bkw_st[book_arrival.vol_id] = ("catalog_fallback", "nominal", bkw_fbr, 1.0)

    bkw_zmap = bkw_welford_standardize(bkw_nums)
    bkw_res: Dict[str, GazetteerVolResolvedSignal] = {}
    for bkw_iid in sorted(bkw_nums):
        bkw_sk, bkw_sv, bkw_fb, bkw_dc = bkw_st[bkw_iid]
        bkw_res[bkw_iid] = GazetteerVolResolvedSignal(
            vol_id=bkw_iid,
            bkw_canon_val=bkw_nums[bkw_iid],
            bkw_obs_unit=_BKW_PRI_UNIT,
            bkw_zscore=bkw_zmap.get(bkw_iid, 0.0),
            bkw_src_kind=bkw_sk,
            bkw_schema_ver=bkw_sv,
            bkw_fb_reason=bkw_fb,
            bkw_decay=bkw_dc,
        )
    return bkw_res
