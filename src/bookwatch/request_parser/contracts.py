from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class GazetteerVolTermRule:
    bkw_rule_id: str
    bkw_alias_src: str
    bkw_canon_dst: str
    bkw_rule_prio: int
    bkw_equiv_grp: str
    bkw_eff_start: str
    bkw_eff_end: str

    def serialize_bkw_rule(self) -> Dict[str, Any]:
        return {
            "rule_id": self.bkw_rule_id,
            "source_phrase": self.bkw_alias_src,
            "canonical_phrase": self.bkw_canon_dst,
            "priority": self.bkw_rule_prio,
            "equiv_group": self.bkw_equiv_grp,
            "eff_start": self.bkw_eff_start,
            "eff_end": self.bkw_eff_end,
        }


@dataclass(frozen=True)
class GazetteerVolTokenSpan:
    bkw_surface: str
    bkw_normalized: str
    bkw_orig_start: int
    bkw_orig_end: int
    bkw_rewritten: str
    bkw_rule_id: str = ""

    def serialize_bkw_span(self) -> Dict[str, Any]:
        return {
            "surface": self.bkw_surface,
            "normalized": self.bkw_normalized,
            "orig_start": self.bkw_orig_start,
            "orig_end": self.bkw_orig_end,
            "rewritten": self.bkw_rewritten,
            "rule_id": self.bkw_rule_id,
        }


@dataclass(frozen=True)
class GazetteerVolOverlapWarning:
    bkw_alias_src: str
    bkw_first_rule: str
    bkw_second_rule: str
    bkw_ov_start: str
    bkw_ov_end: str

    def serialize_bkw_overlap(self) -> Dict[str, Any]:
        return {
            "source_phrase": self.bkw_alias_src,
            "first_rule_id": self.bkw_first_rule,
            "second_rule_id": self.bkw_second_rule,
            "overlap_start": self.bkw_ov_start,
            "overlap_end": self.bkw_ov_end,
        }


@dataclass(frozen=True)
class GazetteerVolParsedQuery:
    gazetteer_query: str
    bkw_norm_query: str
    bkw_rewritten_query: str
    bkw_lex_gen: int
    bkw_spans: Tuple[GazetteerVolTokenSpan, ...] = field(default_factory=tuple)
    bkw_terms: Tuple[str, ...] = field(default_factory=tuple)
    bkw_equiv_map: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    bkw_overlaps: Tuple[GazetteerVolOverlapWarning, ...] = field(default_factory=tuple)
    bkw_carryover: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_bkw_query(self) -> Dict[str, Any]:
        return {
            "raw_text": self.gazetteer_query,
            "normalized_text": self.bkw_norm_query,
            "rewritten_text": self.bkw_rewritten_query,
            "lexicon_generation": self.bkw_lex_gen,
            "spans": [sp.serialize_bkw_span() for sp in self.bkw_spans],
            "expanded_terms": list(self.bkw_terms),
            "equivalence_classes": {k: list(v) for k, v in self.bkw_equiv_map.items()},
            "overlaps": [ow.serialize_bkw_overlap() for ow in self.bkw_overlaps],
            "context_carryover": list(self.bkw_carryover),
        }
