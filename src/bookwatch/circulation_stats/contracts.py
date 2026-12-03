from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass(frozen=True)
class GazetteerVolTelemetryPoint:
    vol_id: str
    bkw_obs_val: float
    bkw_obs_unit: str
    bkw_schema_ver: str
    bkw_sampled_at: str
    bkw_arrived_at: str
    bkw_exp_arm: str = ""
    bkw_arm_impr: int = 0
    bkw_arm_fail: int = 0

    def serialize_bkw_point(self) -> Dict[str, Any]:
        return {
            "vol_id": self.vol_id,
            "raw_value": self.bkw_obs_val,
            "unit": self.bkw_obs_unit,
            "schema_ver": self.bkw_schema_ver,
            "sampled_at": self.bkw_sampled_at,
            "ingested_at": self.bkw_arrived_at,
            "arm": self.bkw_exp_arm,
            "exposures": self.bkw_arm_impr,
            "failures": self.bkw_arm_fail,
        }


@dataclass(frozen=True)
class GazetteerVolResolvedSignal:
    vol_id: str
    bkw_canon_val: float
    bkw_obs_unit: str
    bkw_zscore: float
    bkw_src_kind: str
    bkw_schema_ver: str
    bkw_fb_reason: str = ""
    bkw_decay: float = 1.0

    def serialize_bkw_signal(self) -> Dict[str, Any]:
        return {
            "vol_id": self.vol_id,
            "canonical_value": round(self.bkw_canon_val, 6),
            "unit": self.bkw_obs_unit,
            "z_score": round(self.bkw_zscore, 6),
            "source_kind": self.bkw_src_kind,
            "schema_ver": self.bkw_schema_ver,
            "fallback_reason": self.bkw_fb_reason,
            "decay_factor": round(self.bkw_decay, 6),
        }


@dataclass(frozen=True)
class GazetteerVolGuardrailSummary:
    bkw_ctrl_n: int = 0
    bkw_trt_n: int = 0
    bkw_trt_fail: int = 0
    bkw_chi2: float = 0.0
    bkw_fail_rate: float = 0.0
    bkw_breached: bool = False
    bkw_breach_msg: str = ""

    def serialize_bkw_guardrail(self) -> Dict[str, Any]:
        return {
            "control_exposures": self.bkw_ctrl_n,
            "treatment_exposures": self.bkw_trt_n,
            "treatment_failures": self.bkw_trt_fail,
            "srm_chi2": round(self.bkw_chi2, 6),
            "failure_rate": round(self.bkw_fail_rate, 6),
            "breached": self.bkw_breached,
            "breach_reason": self.bkw_breach_msg,
        }


@dataclass(frozen=True)
class GazetteerVolSignalBundle:
    bkw_tel_gen: int
    bkw_active_schema: str
    bkw_signals: Dict[str, GazetteerVolResolvedSignal] = field(default_factory=dict)
    bkw_guardrail: GazetteerVolGuardrailSummary = field(default_factory=GazetteerVolGuardrailSummary)

    def serialize_bkw_bundle(self) -> Dict[str, Any]:
        return {
            "telemetry_generation": self.bkw_tel_gen,
            "active_schema": self.bkw_active_schema,
            "signals": {k: v.serialize_bkw_signal() for k, v in sorted(self.bkw_signals.items())},
            "guardrail": self.bkw_guardrail.serialize_bkw_guardrail(),
        }
