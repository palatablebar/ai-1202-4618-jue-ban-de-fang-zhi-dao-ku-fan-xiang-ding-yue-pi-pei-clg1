import json
from typing import Any, Dict, List, Sequence, Tuple

from bookwatch.arrival_catalog.contracts import GazetteerVolCatalogItem, GazetteerVolRejectedRow

_BKW_EMPTY_SENTINELS = {"", "-", "n/a", "null", "none", "未知"}


def bkw_validate_stage_rows(
    bkw_raw_batch: Sequence[Dict[str, Any]],
) -> Tuple[List[GazetteerVolCatalogItem], List[GazetteerVolRejectedRow]]:
    bkw_ok: List[GazetteerVolCatalogItem] = []
    bkw_bad: List[GazetteerVolRejectedRow] = []
    bkw_seen_keys = set()

    for bkw_idx, bkw_rec in enumerate(bkw_raw_batch):
        if not isinstance(bkw_rec, dict):
            bkw_bad.append(GazetteerVolRejectedRow(bkw_idx, "", "BKW_MALFORMED_ROW", "gazetteer row must be dict"))
            continue
        bkw_iid = str(bkw_rec.get("vol_id", bkw_rec.get("item_id", ""))).strip()
        bkw_ttl = str(bkw_rec.get("title", bkw_rec.get("gazetteer_title", ""))).strip()
        bkw_zn = str(bkw_rec.get("province_era", bkw_rec.get("zone", ""))).strip()
        bkw_cd = str(bkw_rec.get("spec_code", bkw_rec.get("code", ""))).strip()

        if bkw_iid.lower() in _BKW_EMPTY_SENTINELS:
            bkw_bad.append(GazetteerVolRejectedRow(bkw_idx, bkw_iid, "BKW_MISSING_ID", "missing vol_id"))
            continue
        if bkw_iid in bkw_seen_keys:
            bkw_bad.append(GazetteerVolRejectedRow(bkw_idx, bkw_iid, "BKW_DUPLICATE_BATCH_ID", "duplicate vol_id"))
            continue
        if bkw_ttl.lower() in _BKW_EMPTY_SENTINELS or bkw_zn.lower() in _BKW_EMPTY_SENTINELS or bkw_cd.lower() in _BKW_EMPTY_SENTINELS:
            bkw_bad.append(GazetteerVolRejectedRow(bkw_idx, bkw_iid, "BKW_MISSING_REQUIRED_FIELD", "gazetteer title/zone/code missing"))
            continue

        bkw_rtags = bkw_rec.get("tags", [])
        if not isinstance(bkw_rtags, list) or not [t for t in bkw_rtags if str(t).strip()]:
            bkw_bad.append(GazetteerVolRejectedRow(bkw_idx, bkw_iid, "BKW_EMPTY_TAGS", "gazetteer tags empty"))
            continue
        bkw_tags = tuple(str(t).strip() for t in bkw_rtags if str(t).strip())

        try:
            bkw_mv = float(bkw_rec.get("preservation_grade", bkw_rec.get("base_metric", -1.0)))
            bkw_sv = float(bkw_rec.get("bkw_base_score", bkw_rec.get("base_score", -1.0)))
            bkw_ep = max(1, int(bkw_rec.get("exposure_pos", 1)))
        except (TypeError, ValueError):
            bkw_bad.append(GazetteerVolRejectedRow(bkw_idx, bkw_iid, "BKW_INVALID_NUMERIC", "invalid preservation_grade or score"))
            continue

        if bkw_mv < 0.0:
            bkw_bad.append(GazetteerVolRejectedRow(bkw_idx, bkw_iid, "BKW_NEGATIVE_METRIC", f"preservation_grade {bkw_mv} < 0"))
            continue
        if not (0.0 <= bkw_sv <= 1.0):
            bkw_bad.append(GazetteerVolRejectedRow(bkw_idx, bkw_iid, "BKW_SCORE_OUT_OF_RANGE", f"bkw_base_score {bkw_sv} out of range"))
            continue

        bkw_ws = str(bkw_rec.get("window_start", "2026-01-01T00:00:00Z")).strip()
        bkw_we = str(bkw_rec.get("window_end", "2027-06-01T00:00:00Z")).strip()
        if bkw_we <= bkw_ws:
            bkw_bad.append(GazetteerVolRejectedRow(bkw_idx, bkw_iid, "BKW_INVALID_WINDOW", "bkw_win_end <= bkw_win_start"))
            continue

        bkw_std_keys = {
            "vol_id", "item_id", "title", "gazetteer_title", "province_era", "zone",
            "spec_code", "code", "tags", "preservation_grade", "base_metric",
            "bkw_base_score", "base_score", "exposure_pos", "is_new",
            "window_start", "window_end", "extra_meta",
        }
        bkw_meta = dict(bkw_rec.get("extra_meta", {})) if isinstance(bkw_rec.get("extra_meta"), dict) else {}
        for bkw_mk, bkw_mv2 in bkw_rec.items():
            if bkw_mk not in bkw_std_keys:
                bkw_meta[bkw_mk] = bkw_mv2

        bkw_seen_keys.add(bkw_iid)
        bkw_ok.append(
            GazetteerVolCatalogItem(
                vol_id=bkw_iid,
                gazetteer_title=bkw_ttl,
                province_era=bkw_zn,
                gazetteer_code=bkw_cd,
                bkw_tags=bkw_tags,
                preservation_grade=bkw_mv,
                bkw_base_score=bkw_sv,
                gazetteer_exp_pos=bkw_ep,
                gazetteer_is_new=bool(bkw_rec.get("is_new", False)),
                bkw_win_start=bkw_ws,
                bkw_win_end=bkw_we,
                bkw_meta=bkw_meta,
            )
        )
    return bkw_ok, bkw_bad


def bkw_serialize_catalog(book_arrivals: Sequence[GazetteerVolCatalogItem]) -> str:
    bkw_ord = sorted(book_arrivals, key=lambda x: x.vol_id)
    return json.dumps([it.serialize_bkw_item() for it in bkw_ord], ensure_ascii=False, sort_keys=True)


def bkw_deserialize_catalog(bkw_blob: str) -> List[GazetteerVolCatalogItem]:
    bkw_raw = json.loads(bkw_blob)
    bkw_out: List[GazetteerVolCatalogItem] = []
    for bkw_e in bkw_raw:
        bkw_out.append(
            GazetteerVolCatalogItem(
                vol_id=str(bkw_e["vol_id"]),
                gazetteer_title=str(bkw_e["title"]),
                province_era=str(bkw_e["province_era"]),
                gazetteer_code=str(bkw_e["spec_code"]),
                bkw_tags=tuple(bkw_e["tags"]),
                preservation_grade=float(bkw_e["preservation_grade"]),
                bkw_base_score=float(bkw_e["bkw_base_score"]),
                gazetteer_exp_pos=int(bkw_e.get("exposure_pos", 1)),
                gazetteer_is_new=bool(bkw_e.get("is_new", False)),
                bkw_win_start=str(bkw_e["window_start"]),
                bkw_win_end=str(bkw_e["window_end"]),
                bkw_meta=dict(bkw_e.get("extra_meta", {})),
            )
        )
    return bkw_out
