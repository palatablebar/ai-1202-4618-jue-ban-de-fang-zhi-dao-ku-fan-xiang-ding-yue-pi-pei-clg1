from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class GazetteerVolRecallHit:
    vol_id: str
    bkw_bm25: float
    bkw_sec_raw: float
    bkw_rrf: float
    bkw_ips: float
    bkw_matched: Tuple[str, ...]
    bkw_ch_note: str
    bkw_tier: int = 0

    def serialize_bkw_hit(self) -> Dict[str, Any]:
        return {
            "vol_id": self.vol_id,
            "bm25_raw": round(self.bkw_bm25, 6),
            "secondary_raw": round(self.bkw_sec_raw, 6),
            "rrf_score": round(self.bkw_rrf, 6),
            "ips_weight": round(self.bkw_ips, 6),
            "matched_terms": list(self.bkw_matched),
            "channel_note": self.bkw_ch_note,
            "relaxation_tier": self.bkw_tier,
        }


@dataclass(frozen=True)
class GazetteerVolRecallResult:
    bkw_status: str
    bkw_tier_used: int
    bkw_trace: Tuple[str, ...] = field(default_factory=tuple)
    bkw_hits: Tuple[GazetteerVolRecallHit, ...] = field(default_factory=tuple)

    def serialize_bkw_recall(self) -> Dict[str, Any]:
        return {
            "status_code": self.bkw_status,
            "relaxation_tier": self.bkw_tier_used,
            "relaxation_trace": list(self.bkw_trace),
            "hits": [h.serialize_bkw_hit() for h in self.bkw_hits],
        }
