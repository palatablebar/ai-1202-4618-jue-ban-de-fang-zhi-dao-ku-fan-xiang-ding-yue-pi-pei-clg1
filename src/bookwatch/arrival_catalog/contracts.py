from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class GazetteerVolCatalogItem:
    vol_id: str
    gazetteer_title: str
    province_era: str
    gazetteer_code: str
    bkw_tags: Tuple[str, ...]
    preservation_grade: float
    bkw_base_score: float
    gazetteer_exp_pos: int
    gazetteer_is_new: bool
    bkw_win_start: str
    bkw_win_end: str
    bkw_meta: Dict[str, Any] = field(default_factory=dict)

    def serialize_bkw_item(self) -> Dict[str, Any]:
        return {
            "vol_id": self.vol_id,
            "title": self.gazetteer_title,
            "province_era": self.province_era,
            "spec_code": self.gazetteer_code,
            "tags": list(self.bkw_tags),
            "preservation_grade": self.preservation_grade,
            "bkw_base_score": self.bkw_base_score,
            "exposure_pos": self.gazetteer_exp_pos,
            "is_new": self.gazetteer_is_new,
            "window_start": self.bkw_win_start,
            "window_end": self.bkw_win_end,
            "extra_meta": dict(self.bkw_meta),
        }


@dataclass(frozen=True)
class GazetteerVolRejectedRow:
    bkw_row_idx: int
    bkw_cand_id: str
    bkw_block_reason: str
    bkw_detail: str

    def serialize_bkw_rejected(self) -> Dict[str, Any]:
        return {
            "row_index": self.bkw_row_idx,
            "candidate_id": self.bkw_cand_id,
            "reason_code": self.bkw_block_reason,
            "detail": self.bkw_detail,
        }


@dataclass(frozen=True)
class GazetteerVolStageSummary:
    bkw_batch_id: str
    bkw_accepted_n: int
    bkw_rejected_rows: Tuple[GazetteerVolRejectedRow, ...]

    def serialize_bkw_stage(self) -> Dict[str, Any]:
        return {
            "batch_id": self.bkw_batch_id,
            "accepted_count": self.bkw_accepted_n,
            "rejected": [r.serialize_bkw_rejected() for r in self.bkw_rejected_rows],
        }


@dataclass(frozen=True)
class GazetteerVolEditionRecord:
    bkw_generation: int
    bkw_item_n: int
    bkw_source_action: str
    bkw_pub_at: str

    def serialize_bkw_edition(self) -> Dict[str, Any]:
        return {
            "generation": self.bkw_generation,
            "item_count": self.bkw_item_n,
            "source_action": self.bkw_source_action,
            "published_at": self.bkw_pub_at,
        }
