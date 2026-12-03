import re
import unicodedata
from typing import Dict, List, Sequence, Tuple

from bookwatch.request_parser.contracts import (
    GazetteerVolOverlapWarning,
    GazetteerVolTermRule,
    GazetteerVolTokenSpan,
)

_BKW_TOKEN_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff][0-9a-zA-Z\u4e00-\u9fff._/-]*")


def bkw_project_nfkc_offsets(gazetteer_query: str) -> Tuple[List[Tuple[int, int]], str, List[str]]:
    bkw_spans: List[Tuple[int, int]] = []
    bkw_chars: List[str] = []
    bkw_pos = 0
    bkw_len = len(gazetteer_query)
    while bkw_pos < bkw_len:
        bkw_end = bkw_pos + 1
        while bkw_end < bkw_len and unicodedata.combining(gazetteer_query[bkw_end]):
            bkw_end += 1
        bkw_cluster = gazetteer_query[bkw_pos:bkw_end]
        bkw_nfkc = unicodedata.normalize("NFKC", bkw_cluster)
        bkw_bare = "".join(ch for ch in bkw_nfkc if not unicodedata.combining(ch))
        bkw_low = bkw_bare.lower()
        for bkw_ch in bkw_low:
            bkw_chars.append(bkw_ch)
            bkw_spans.append((bkw_pos, bkw_end))
        bkw_pos = bkw_end
    return bkw_spans, "".join(bkw_chars), bkw_chars


def bkw_detect_rule_overlaps(bkw_rules: Sequence[GazetteerVolTermRule]) -> List[GazetteerVolOverlapWarning]:
    bkw_grouped: Dict[str, List[GazetteerVolTermRule]] = {}
    for bkw_rule in bkw_rules:
        _, bkw_k, _ = bkw_project_nfkc_offsets(bkw_rule.bkw_alias_src)
        bkw_grouped.setdefault(bkw_k.strip(), []).append(bkw_rule)
    bkw_warns: List[GazetteerVolOverlapWarning] = []
    for bkw_src in sorted(bkw_grouped):
        bkw_ord = sorted(bkw_grouped[bkw_src], key=lambda r: (r.bkw_eff_start, r.bkw_eff_end, r.bkw_rule_id))
        for bkw_i in range(len(bkw_ord)):
            bkw_l = bkw_ord[bkw_i]
            for bkw_j in range(bkw_i + 1, len(bkw_ord)):
                bkw_r = bkw_ord[bkw_j]
                if bkw_r.bkw_eff_start < bkw_l.bkw_eff_end and bkw_l.bkw_eff_start < bkw_r.bkw_eff_end:
                    if bkw_l.bkw_canon_dst != bkw_r.bkw_canon_dst:
                        bkw_warns.append(
                            GazetteerVolOverlapWarning(
                                bkw_alias_src=bkw_src,
                                bkw_first_rule=bkw_l.bkw_rule_id,
                                bkw_second_rule=bkw_r.bkw_rule_id,
                                bkw_ov_start=max(bkw_l.bkw_eff_start, bkw_r.bkw_eff_start),
                                bkw_ov_end=min(bkw_l.bkw_eff_end, bkw_r.bkw_eff_end),
                            )
                        )
    return bkw_warns


def bkw_build_equivalence_classes(bkw_rules: Sequence[GazetteerVolTermRule]) -> Dict[str, Tuple[str, ...]]:
    bkw_parent: Dict[str, str] = {}

    def bkw_find(bkw_node: str) -> str:
        while bkw_parent[bkw_node] != bkw_node:
            bkw_parent[bkw_node] = bkw_parent[bkw_parent[bkw_node]]
            bkw_node = bkw_parent[bkw_node]
        return bkw_node

    def bkw_unite(bkw_a: str, bkw_b: str) -> None:
        bkw_parent.setdefault(bkw_a, bkw_a)
        bkw_parent.setdefault(bkw_b, bkw_b)
        bkw_ra, bkw_rb = bkw_find(bkw_a), bkw_find(bkw_b)
        if bkw_ra != bkw_rb:
            if bkw_ra < bkw_rb:
                bkw_parent[bkw_rb] = bkw_ra
            else:
                bkw_parent[bkw_ra] = bkw_rb

    for bkw_rule in sorted(bkw_rules, key=lambda r: r.bkw_rule_id):
        _, bkw_sn, _ = bkw_project_nfkc_offsets(bkw_rule.bkw_alias_src)
        _, bkw_cn, _ = bkw_project_nfkc_offsets(bkw_rule.bkw_canon_dst)
        bkw_sc, bkw_cc = bkw_sn.strip(), bkw_cn.strip()
        if bkw_sc and bkw_cc:
            bkw_unite(bkw_sc, bkw_cc)
            if bkw_rule.bkw_equiv_grp:
                bkw_unite(bkw_rule.bkw_equiv_grp.lower(), bkw_cc)

    bkw_buckets: Dict[str, List[str]] = {}
    for bkw_node in sorted(bkw_parent):
        bkw_buckets.setdefault(bkw_find(bkw_node), []).append(bkw_node)
    bkw_classes: Dict[str, Tuple[str, ...]] = {}
    for bkw_members in bkw_buckets.values():
        bkw_sorted_m = tuple(sorted(set(bkw_members)))
        bkw_classes[bkw_sorted_m[0]] = bkw_sorted_m
    return bkw_classes


def bkw_select_best_rules(bkw_rules: Sequence[GazetteerVolTermRule], bkw_at: str) -> Dict[str, GazetteerVolTermRule]:
    bkw_active: Dict[str, List[GazetteerVolTermRule]] = {}
    for bkw_rule in bkw_rules:
        if bkw_rule.bkw_eff_start <= bkw_at < bkw_rule.bkw_eff_end:
            _, bkw_ns, _ = bkw_project_nfkc_offsets(bkw_rule.bkw_alias_src)
            bkw_key = bkw_ns.strip()
            if bkw_key:
                bkw_active.setdefault(bkw_key, []).append(bkw_rule)
    bkw_chosen: Dict[str, GazetteerVolTermRule] = {}
    for bkw_key, bkw_cands in bkw_active.items():
        bkw_ranked = sorted(bkw_cands, key=lambda r: (-r.bkw_rule_prio, r.bkw_rule_id))
        bkw_chosen[bkw_key] = bkw_ranked[0]
    return bkw_chosen


def bkw_rewrite_with_spans(
    gazetteer_query: str,
    bkw_active_map: Dict[str, GazetteerVolTermRule],
) -> Tuple[str, str, List[GazetteerVolTokenSpan], List[str]]:
    bkw_cspans, bkw_norm_txt, _ = bkw_project_nfkc_offsets(gazetteer_query)
    bkw_tok_spans: List[GazetteerVolTokenSpan] = []
    bkw_parts: List[str] = []
    bkw_exp: List[str] = []
    bkw_seen = set()

    for bkw_m in _BKW_TOKEN_RE.finditer(bkw_norm_txt):
        bkw_ns, bkw_ne = bkw_m.start(), bkw_m.end()
        if bkw_ns >= len(bkw_cspans) or bkw_ne - 1 >= len(bkw_cspans):
            continue
        bkw_os = bkw_cspans[bkw_ns][0]
        bkw_oe = bkw_cspans[bkw_ne - 1][1]
        bkw_surf = gazetteer_query[bkw_os:bkw_oe]
        bkw_tn = bkw_m.group(0)
        bkw_hit_rule = bkw_active_map.get(bkw_tn)
        if bkw_hit_rule is None:
            for bkw_sk in sorted(bkw_active_map, key=lambda k: (-len(k), k)):
                if bkw_sk in bkw_tn:
                    bkw_hit_rule = bkw_active_map[bkw_sk]
                    break
        if bkw_hit_rule is not None:
            _, bkw_cn, _ = bkw_project_nfkc_offsets(bkw_hit_rule.bkw_canon_dst)
            bkw_rw = bkw_cn.strip()
            bkw_rid = bkw_hit_rule.bkw_rule_id
        else:
            bkw_rw = bkw_tn
            bkw_rid = ""
        bkw_tok_spans.append(
            GazetteerVolTokenSpan(
                bkw_surface=bkw_surf,
                bkw_normalized=bkw_tn,
                bkw_orig_start=bkw_os,
                bkw_orig_end=bkw_oe,
                bkw_rewritten=bkw_rw,
                bkw_rule_id=bkw_rid,
            )
        )
        bkw_parts.append(bkw_rw)
        for bkw_w in bkw_rw.split():
            if bkw_w and bkw_w not in bkw_seen:
                bkw_seen.add(bkw_w)
                bkw_exp.append(bkw_w)
        if bkw_tn and bkw_tn not in bkw_seen:
            bkw_seen.add(bkw_tn)
            bkw_exp.append(bkw_tn)

    return bkw_norm_txt, " ".join(bkw_parts), bkw_tok_spans, bkw_exp


def bkw_merge_dialog_context(bkw_cur_terms: List[str], bkw_history: List[str]) -> Tuple[str, ...]:
    bkw_extra: List[str] = []
    for bkw_hint in bkw_history[:2]:
        bkw_clean = bkw_hint.strip()
        if bkw_clean and bkw_clean not in bkw_cur_terms:
            bkw_extra.append(bkw_clean)
    return tuple(bkw_extra)

