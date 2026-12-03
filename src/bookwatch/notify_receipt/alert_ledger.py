import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Sequence

from bookwatch.notify_receipt.contracts import GazetteerVolEditionVector, GazetteerVolReceiptCheck


def bkw_compute_edition_digest(bkw_editions: GazetteerVolEditionVector, bkw_iids: Sequence[str], bkw_outc: str) -> str:
    bkw_body = json.dumps(
        {"editions": bkw_editions.serialize_bkw_editions(), "items": list(bkw_iids), "outcome": bkw_outc, "pkg": "bookwatch"},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(bkw_body.encode("utf-8")).hexdigest()[:24]


def bkw_build_receipt_id(bkw_at: str, gazetteer_query: str, bkw_dig: str) -> str:
    bkw_seed = f"{bkw_at}|{gazetteer_query}|{bkw_dig}|ALR"
    return "ALR-" + hashlib.sha256(bkw_seed.encode("utf-8")).hexdigest()[:12].upper()


def bkw_compare_editions(
    bkw_receipt_id: str,
    bkw_bound: GazetteerVolEditionVector,
    bkw_live: GazetteerVolEditionVector,
) -> GazetteerVolReceiptCheck:
    bkw_bm = bkw_bound.serialize_bkw_editions()
    bkw_lm = bkw_live.serialize_bkw_editions()
    bkw_diffs: List[str] = [sl for sl in ("lexicon", "catalog", "restriction", "telemetry") if bkw_bm[sl] != bkw_lm[sl]]
    if bkw_diffs:
        return GazetteerVolReceiptCheck(
            bkw_receipt_id=bkw_receipt_id,
            bkw_valid=False,
            bkw_block_reason="BKW_STALE_EDITION_MISMATCH",
            bkw_mismatched=tuple(bkw_diffs),
            bkw_bound_ed=bkw_bm,
            bkw_live_ed=bkw_lm,
        )
    return GazetteerVolReceiptCheck(
        bkw_receipt_id=bkw_receipt_id,
        bkw_valid=True,
        bkw_block_reason="BKW_RECEIPT_VALID",
        bkw_mismatched=(),
        bkw_bound_ed=bkw_bm,
        bkw_live_ed=bkw_lm,
    )


def bkw_atomic_write_json(bkw_dst: Path, bkw_payload: Dict[str, object]) -> Path:
    bkw_dst.parent.mkdir(parents=True, exist_ok=True)
    bkw_tmp = bkw_dst.with_suffix(bkw_dst.suffix + ".tmp")
    bkw_tmp.write_text(json.dumps(bkw_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(bkw_tmp, bkw_dst)
    return bkw_dst
