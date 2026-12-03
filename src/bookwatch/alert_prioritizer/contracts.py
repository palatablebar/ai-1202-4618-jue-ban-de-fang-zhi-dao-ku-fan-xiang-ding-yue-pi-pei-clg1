from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class GazetteerVolRankedEntry:
    vol_id: str
    gazetteer_title: str
    province_era: str
    bkw_score: float
    bkw_prob: float
    bkw_sig_val: float
    bkw_sig_src: str
    bkw_fb_reason: str
    bkw_dec_reason: str
    bkw_ood: bool = False
    bkw_exp_arm: str = ""
    bkw_quote: str = ""
    bkw_qstart: int = -1
    bkw_qend: int = -1
    bkw_members: Tuple[str, ...] = field(default_factory=tuple)
    bkw_provisional: bool = False
    bkw_quota_state: str = "final"

    def serialize_bkw_entry(self) -> Dict[str, Any]:
        bkw_out: Dict[str, Any] = {
            "vol_id": self.vol_id,
            "title": self.gazetteer_title,
            "province_era": self.province_era,
            "final_score": round(self.bkw_score, 6),
            "calibrated_prob": round(self.bkw_prob, 6),
            "signal": {
                "value": round(self.bkw_sig_val, 6),
                "unit": "grade",
                "source": self.bkw_sig_src,
                "fallback_reason": self.bkw_fb_reason,
            },
            "decision_reason": self.bkw_dec_reason,
            "ood_rejected": self.bkw_ood,
            "provisional": self.bkw_provisional,
            "quota_state": self.bkw_quota_state,
            "pending_recheck": self.bkw_provisional,
        }
        if self.bkw_exp_arm:
            bkw_out["assigned_arm"] = self.bkw_exp_arm
        if self.bkw_quote:
            bkw_out["citation"] = {
                "quote": self.bkw_quote,
                "start": self.bkw_qstart,
                "end": self.bkw_qend,
            }
        if self.bkw_members:
            bkw_out["cluster_members"] = list(self.bkw_members)
        return bkw_out


@dataclass(frozen=True)
class GazetteerVolRankingPlan:
    bkw_outcome_code: str
    bkw_entries: Tuple[GazetteerVolRankedEntry, ...] = field(default_factory=tuple)
    bkw_quotas: Dict[str, int] = field(default_factory=dict)
    bkw_exp_arm: str = ""
    bkw_tripped: bool = False
    bkw_trip_msg: str = ""
    bkw_answer: str = ""

    def serialize_bkw_plan(self) -> Dict[str, Any]:
        bkw_prov = sum(1 for e in self.bkw_entries if e.bkw_provisional)
        return {
            "outcome_code": self.bkw_outcome_code,
            "matched_alerts": [e.serialize_bkw_entry() for e in self.bkw_entries],
            "quota_allocation": dict(self.bkw_quotas),
            "experiment_arm": self.bkw_exp_arm,
            "breaker_tripped": self.bkw_tripped,
            "breaker_reason": self.bkw_trip_msg,
            "grounded_answer": self.bkw_answer,
            "provisional_count": bkw_prov,
        }
