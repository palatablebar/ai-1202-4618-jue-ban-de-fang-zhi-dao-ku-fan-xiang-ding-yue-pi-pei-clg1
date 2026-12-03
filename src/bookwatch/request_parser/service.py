import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from bookwatch.request_parser.contracts import GazetteerVolParsedQuery, GazetteerVolTermRule
from bookwatch.request_parser.era_aliases import (
    bkw_build_equivalence_classes,
    bkw_detect_rule_overlaps,
    bkw_merge_dialog_context,
    bkw_rewrite_with_spans,
    bkw_select_best_rules,
)


class GazetteerVolLexiconService:
    def __init__(self, bkw_conn: sqlite3.Connection) -> None:
        self._bkw_conn = bkw_conn

    def current_bkw_lex_gen(self) -> int:
        bkw_row = self._bkw_conn.execute(
            "SELECT bkw_generation FROM bkw_edition_ledger WHERE bkw_domain_slot = ?",
            ("lexicon",),
        ).fetchone()
        return int(bkw_row[0]) if bkw_row else 1

    def list_bkw_rules(self) -> List[GazetteerVolTermRule]:
        bkw_rows = self._bkw_conn.execute(
            "SELECT bkw_rule_id, bkw_alias_src, bkw_canon_dst, bkw_rule_prio, bkw_equiv_grp, bkw_eff_start, bkw_eff_end "
            "FROM bkw_lexicon_rules ORDER BY bkw_rule_prio DESC, bkw_rule_id ASC"
        ).fetchall()
        return [
            GazetteerVolTermRule(
                bkw_rule_id=r[0],
                bkw_alias_src=r[1],
                bkw_canon_dst=r[2],
                bkw_rule_prio=int(r[3]),
                bkw_equiv_grp=r[4],
                bkw_eff_start=r[5],
                bkw_eff_end=r[6],
            )
            for r in bkw_rows
        ]

    def upsert_bkw_rule(self, bkw_payload: Dict[str, Any], bkw_at: str) -> Dict[str, Any]:
        bkw_rid = str(bkw_payload.get("rule_id", "")).strip()
        bkw_src = str(bkw_payload.get("source", bkw_payload.get("source_phrase", ""))).strip()
        bkw_dst = str(bkw_payload.get("canonical", bkw_payload.get("canonical_phrase", ""))).strip()
        if not bkw_rid or not bkw_src or not bkw_dst:
            raise ValueError("BKW_INVALID_LEXICON_RULE")
        bkw_prio = int(bkw_payload.get("priority", 10))
        bkw_grp = str(bkw_payload.get("equiv_group", "")).strip()
        bkw_es = str(bkw_payload.get("eff_start", "2026-01-01T00:00:00Z")).strip()
        bkw_ee = str(bkw_payload.get("eff_end", "2027-01-01T00:00:00Z")).strip()
        if bkw_ee <= bkw_es:
            raise ValueError("BKW_INVALID_EFFECTIVE_WINDOW")
        with self._bkw_conn:
            self._bkw_conn.execute(
                "INSERT INTO bkw_lexicon_rules "
                "(bkw_rule_id, bkw_alias_src, bkw_canon_dst, bkw_rule_prio, bkw_equiv_grp, bkw_eff_start, bkw_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(bkw_rule_id) DO UPDATE SET "
                "bkw_alias_src=excluded.bkw_alias_src, bkw_canon_dst=excluded.bkw_canon_dst, "
                "bkw_rule_prio=excluded.bkw_rule_prio, bkw_equiv_grp=excluded.bkw_equiv_grp, "
                "bkw_eff_start=excluded.bkw_eff_start, bkw_eff_end=excluded.bkw_eff_end",
                (bkw_rid, bkw_src, bkw_dst, bkw_prio, bkw_grp, bkw_es, bkw_ee),
            )
            self._bkw_conn.execute(
                "UPDATE bkw_edition_ledger SET bkw_generation = bkw_generation + 1, bkw_updated_at = ? WHERE bkw_domain_slot = ?",
                (bkw_at, "lexicon"),
            )
        bkw_gen = self.current_bkw_lex_gen()
        bkw_ovs = bkw_detect_rule_overlaps(self.list_bkw_rules())
        return {
            "rule_id": bkw_rid,
            "lexicon_generation": bkw_gen,
            "overlap_count": len(bkw_ovs),
            "overlaps": [o.serialize_bkw_overlap() for o in bkw_ovs],
        }

    def parse_bkw_request(
        self,
        gazetteer_query: str,
        bkw_at: str,
        bkw_history: Optional[Sequence[str]] = None,
    ) -> GazetteerVolParsedQuery:
        bkw_rules = self.list_bkw_rules()
        bkw_amap = bkw_select_best_rules(bkw_rules, bkw_at)
        bkw_ntxt, bkw_rtxt, bkw_sp, bkw_exp = bkw_rewrite_with_spans(gazetteer_query, bkw_amap)
        bkw_carry = bkw_merge_dialog_context(bkw_exp, list(bkw_history or ()))
        for bkw_ct in bkw_carry:
            if bkw_ct not in bkw_exp:
                bkw_exp.append(bkw_ct)
        bkw_eq = bkw_build_equivalence_classes(bkw_rules)
        bkw_ovs = bkw_detect_rule_overlaps(bkw_rules)
        return GazetteerVolParsedQuery(
            gazetteer_query=gazetteer_query,
            bkw_norm_query=bkw_ntxt,
            bkw_rewritten_query=bkw_rtxt,
            bkw_lex_gen=self.current_bkw_lex_gen(),
            bkw_spans=tuple(bkw_sp),
            bkw_terms=tuple(bkw_exp),
            bkw_equiv_map=bkw_eq,
            bkw_overlaps=tuple(bkw_ovs),
            bkw_carryover=bkw_carry,
        )
