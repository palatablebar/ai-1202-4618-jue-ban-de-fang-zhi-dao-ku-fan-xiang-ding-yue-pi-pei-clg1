from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class GazetteerVolEditionVector:
    bkw_lex_g: int
    bkw_cat_g: int
    bkw_res_g: int
    bkw_tel_g: int

    def serialize_bkw_editions(self) -> Dict[str, int]:
        return {
            "lexicon": self.bkw_lex_g,
            "catalog": self.bkw_cat_g,
            "restriction": self.bkw_res_g,
            "telemetry": self.bkw_tel_g,
        }


@dataclass(frozen=True)
class AlertReceipt:
    bkw_receipt_id: str
    bkw_issued_at: str
    bkw_query_text: str
    bkw_outcome_code: str
    bkw_editions: GazetteerVolEditionVector
    bkw_edition_digest: str
    bkw_item_ids: Tuple[str, ...] = field(default_factory=tuple)
    bkw_feedback_cnt: int = 0
    bkw_result_digest: str = ""
    bkw_query_at: str = ""
    bkw_result_alerts: Tuple[Dict[str, Any], ...] = field(default_factory=tuple)

    def serialize_bkw_receipt(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.bkw_receipt_id,
            "issued_at": self.bkw_issued_at,
            "query_text": self.bkw_query_text,
            "query_at": self.bkw_query_at,
            "outcome_code": self.bkw_outcome_code,
            "editions": self.bkw_editions.serialize_bkw_editions(),
            "edition_digest": self.bkw_edition_digest,
            "result_digest": self.bkw_result_digest,
            "item_ids": list(self.bkw_item_ids),
            "feedback_count": self.bkw_feedback_cnt,
        }


@dataclass(frozen=True)
class GazetteerVolReceiptCheck:
    bkw_receipt_id: str
    bkw_valid: bool
    bkw_block_reason: str
    bkw_mismatched: Tuple[str, ...] = field(default_factory=tuple)
    bkw_bound_ed: Dict[str, int] = field(default_factory=dict)
    bkw_live_ed: Dict[str, int] = field(default_factory=dict)
    bkw_order_changed: bool = False

    def serialize_bkw_check(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.bkw_receipt_id,
            "valid": self.bkw_valid,
            "reason_code": self.bkw_block_reason,
            "mismatched_slots": list(self.bkw_mismatched),
            "bound_editions": dict(self.bkw_bound_ed),
            "live_editions": dict(self.bkw_live_ed),
            "order_changed": self.bkw_order_changed,
        }
