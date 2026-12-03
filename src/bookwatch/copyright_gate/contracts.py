from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class GazetteerVolRestrictionRule:
    vol_id: str
    bkw_block_reason: str
    bkw_win_start: str
    bkw_win_end: str
    bkw_is_blocked: bool

    def serialize_bkw_restriction(self) -> Dict[str, Any]:
        return {
            "vol_id": self.vol_id,
            "reason_code": self.bkw_block_reason,
            "win_start": self.bkw_win_start,
            "win_end": self.bkw_win_end,
            "suspended": self.bkw_is_blocked,
        }


@dataclass(frozen=True)
class GazetteerVolAccessGrant:
    bkw_user_id: str
    bkw_tenant: str
    bkw_role: str
    bkw_win_start: str
    bkw_win_end: str
    bkw_revoked: bool

    def serialize_bkw_grant(self) -> Dict[str, Any]:
        return {
            "user_id": self.bkw_user_id,
            "tenant": self.bkw_tenant,
            "role": self.bkw_role,
            "win_start": self.bkw_win_start,
            "win_end": self.bkw_win_end,
            "revoked": self.bkw_revoked,
        }


@dataclass(frozen=True)
class GazetteerVolGateDecision:
    vol_id: str
    bkw_allowed: bool
    bkw_block_reason: str

    def serialize_bkw_decision(self) -> Dict[str, Any]:
        return {
            "vol_id": self.vol_id,
            "allowed": self.bkw_allowed,
            "reason_code": self.bkw_block_reason,
        }


@dataclass(frozen=True)
class GazetteerVolVisibilitySnapshot:
    bkw_rest_gen: int
    bkw_visible_ids: Tuple[str, ...] = field(default_factory=tuple)
    bkw_blocked: Tuple[GazetteerVolGateDecision, ...] = field(default_factory=tuple)
    bkw_all_masked: bool = False
    bkw_mask_reason: str = ""

    def serialize_bkw_visibility(self) -> Dict[str, Any]:
        return {
            "restriction_generation": self.bkw_rest_gen,
            "visible_ids": list(self.bkw_visible_ids),
            "blocked": [b.serialize_bkw_decision() for b in self.bkw_blocked],
            "all_masked": self.bkw_all_masked,
            "mask_reason": self.bkw_mask_reason,
        }
