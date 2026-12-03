import math
import re
from typing import Dict, List, Sequence, Tuple

from bookwatch.arrival_catalog.contracts import GazetteerVolCatalogItem
from bookwatch.reverse_matcher.contracts import GazetteerVolRecallHit, GazetteerVolRecallResult

_BKW_DOC_TOK_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff]+")


def bkw_doc_tokens(book_arrival: GazetteerVolCatalogItem) -> List[str]:
    bkw_pass = str(book_arrival.bkw_meta.get("passage", ""))
    bkw_comb = f"{book_arrival.gazetteer_title} {book_arrival.gazetteer_code} {' '.join(book_arrival.bkw_tags)} {bkw_pass}".lower()
    bkw_base = _BKW_DOC_TOK_RE.findall(bkw_comb)
    bkw_pcs = list(bkw_base)
    for bkw_tk in bkw_base:
        if any("\u4e00" <= ch <= "\u9fff" for ch in bkw_tk) and len(bkw_tk) >= 2:
            for bkw_bi in range(len(bkw_tk) - 1):
                bkw_pcs.append(bkw_tk[bkw_bi:bkw_bi + 2])
    return bkw_pcs


def bkw_query_subterms(bkw_terms: Sequence[str]) -> List[str]:
    bkw_out: List[str] = []
    bkw_seen = set()
    for bkw_tm in bkw_terms:
        bkw_cl = bkw_tm.lower().strip()
        if bkw_cl and bkw_cl not in bkw_seen:
            bkw_seen.add(bkw_cl)
            bkw_out.append(bkw_cl)
        if any("\u4e00" <= ch <= "\u9fff" for ch in bkw_cl) and len(bkw_cl) >= 2:
            for bkw_bi in range(len(bkw_cl) - 1):
                bkw_bg = bkw_cl[bkw_bi:bkw_bi + 2]
                if bkw_bg not in bkw_seen:
                    bkw_seen.add(bkw_bg)
                    bkw_out.append(bkw_bg)
    return bkw_out


def bkw_bm25_scores(
    book_arrivals: Sequence[GazetteerVolCatalogItem],
    bkw_qterms: Sequence[str],
    bkw_bscale: float = 1.0,
) -> Tuple[Dict[str, float], Dict[str, Tuple[str, ...]]]:
    bkw_ndocs = len(book_arrivals)
    if bkw_ndocs == 0:
        return {}, {}
    bkw_exp_q = bkw_query_subterms(bkw_qterms)
    bkw_tok_map = {it.vol_id: bkw_doc_tokens(it) for it in book_arrivals}
    bkw_avg = sum(len(t) for t in bkw_tok_map.values()) / float(bkw_ndocs)
    if bkw_avg <= 0.0:
        return {}, {}
    bkw_df: Dict[str, int] = {}
    for bkw_tlist in bkw_tok_map.values():
        for bkw_ut in set(bkw_tlist):
            bkw_df[bkw_ut] = bkw_df.get(bkw_ut, 0) + 1

    bkw_scores: Dict[str, float] = {}
    bkw_m_map: Dict[str, Tuple[str, ...]] = {}
    for book_arrival in book_arrivals:
        bkw_dtoks = bkw_tok_map[book_arrival.vol_id]
        bkw_dlen = len(bkw_dtoks)
        bkw_tf: Dict[str, int] = {}
        for bkw_t in bkw_dtoks:
            bkw_tf[bkw_t] = bkw_tf.get(bkw_t, 0) + 1
        bkw_tot = 0.0
        bkw_matched: List[str] = []
        bkw_blob = f"{book_arrival.gazetteer_title} {book_arrival.gazetteer_code} {' '.join(book_arrival.bkw_tags)} {book_arrival.bkw_meta.get('passage', '')}".lower()
        for bkw_qt in bkw_exp_q:
            bkw_fr = bkw_tf.get(bkw_qt, 0)
            if bkw_fr == 0 and bkw_qt in bkw_blob:
                bkw_fr = 1
            if bkw_fr > 0:
                bkw_matched.append(bkw_qt)
                bkw_dfv = bkw_df.get(bkw_qt, 1)
                bkw_idf = math.log(1.0 + (bkw_ndocs - bkw_dfv + 0.5) / (bkw_dfv + 0.5))
                bkw_den = bkw_fr + 1.5 * (0.25 + 0.75 * (bkw_dlen / bkw_avg))
                bkw_tot += bkw_idf * (bkw_fr * 2.5) / bkw_den
        if bkw_tot > 0.0:
            bkw_scores[book_arrival.vol_id] = bkw_tot * bkw_bscale
            bkw_m_map[book_arrival.vol_id] = tuple(sorted(set(bkw_matched)))
    return bkw_scores, bkw_m_map


def bkw_secondary_channel_score(
    book_arrival: GazetteerVolCatalogItem,
    bkw_qterms: Sequence[str],
    bkw_tzone: str,
    bkw_sscale: float = 1.0,
) -> Tuple[float, str]:
    bkw_watchers = list(book_arrival.bkw_meta.get("subscribers", []))
    bkw_wb = min(1.0, 0.25 * len(bkw_watchers))
    bkw_cl = book_arrival.gazetteer_code.lower()
    bkw_ph = 0.45 if any(t and (t in bkw_cl or bkw_cl in t) for t in bkw_qterms) else 0.0
    bkw_zb = 0.30 if (bkw_tzone and book_arrival.province_era == bkw_tzone) else 0.0
    return (bkw_wb + bkw_ph + bkw_zb) * bkw_sscale, "bkw_reverse_watch"


def bkw_ips_weight(bkw_exp_pos: int) -> float:
    bkw_p = max(1, int(bkw_exp_pos))
    bkw_prop = 1.0 / math.log2(bkw_p + 1.0)
    return min(2.0, 1.0 / bkw_prop)


def _bkw_dual_pass(
    bkw_vis_items: Sequence[GazetteerVolCatalogItem],
    bkw_qterms: Sequence[str],
    bkw_tzone: str,
    bkw_bscale: float,
    bkw_sscale: float,
    bkw_tier: int,
) -> List[GazetteerVolRecallHit]:
    bkw_pool = [it for it in bkw_vis_items if not bkw_tzone or it.province_era == bkw_tzone]
    if not bkw_pool:
        return []
    bkw_bmap, bkw_mmap = bkw_bm25_scores(bkw_pool, bkw_qterms, bkw_bscale=bkw_bscale)
    if not bkw_bmap:
        return []
    bkw_smap: Dict[str, float] = {}
    bkw_nmap: Dict[str, str] = {}
    for book_arrival in bkw_pool:
        if book_arrival.vol_id in bkw_bmap:
            bkw_sv, bkw_nt = bkw_secondary_channel_score(book_arrival, bkw_qterms, bkw_tzone, bkw_sscale=bkw_sscale)
            bkw_smap[book_arrival.vol_id] = bkw_sv
            bkw_nmap[book_arrival.vol_id] = bkw_nt

    bkw_bord = sorted(bkw_bmap, key=lambda iid: (-bkw_bmap[iid], iid))
    bkw_sord = sorted(bkw_smap, key=lambda iid: (-bkw_smap[iid], iid))
    bkw_brk = {iid: idx + 1 for idx, iid in enumerate(bkw_bord)}
    bkw_srk = {iid: idx + 1 for idx, iid in enumerate(bkw_sord)}
    bkw_imap = {it.vol_id: it for it in bkw_pool}

    bkw_out: List[GazetteerVolRecallHit] = []
    for bkw_iid in bkw_bord:
        bkw_ra = bkw_brk[bkw_iid]
        bkw_rb = bkw_srk.get(bkw_iid, len(bkw_sord) + 1)
        bkw_rrf = (1.0 / (60.0 + bkw_ra)) + (1.0 / (60.0 + bkw_rb))
        bkw_iw = bkw_ips_weight(bkw_imap[bkw_iid].gazetteer_exp_pos)
        bkw_out.append(
            GazetteerVolRecallHit(
                vol_id=bkw_iid,
                bkw_bm25=bkw_bmap[bkw_iid],
                bkw_sec_raw=bkw_smap.get(bkw_iid, 0.0),
                bkw_rrf=bkw_rrf * (0.85 + 0.15 * bkw_iw),
                bkw_ips=bkw_iw,
                bkw_matched=bkw_mmap.get(bkw_iid, ()),
                bkw_ch_note=bkw_nmap.get(bkw_iid, "bkw_rrf"),
                bkw_tier=bkw_tier,
            )
        )
    bkw_out.sort(key=lambda h: (-h.bkw_rrf, h.vol_id))
    return bkw_out


def bkw_execute_recall(
    bkw_vis_items: Sequence[GazetteerVolCatalogItem],
    bkw_qterms: Sequence[str],
    bkw_tzone: str = "",
    bkw_all_masked: bool = False,
    bkw_mreason: str = "",
    bkw_bscale: float = 1.0,
    bkw_sscale: float = 1.0,
) -> GazetteerVolRecallResult:
    if bkw_all_masked:
        return GazetteerVolRecallResult(
            bkw_status=bkw_mreason or "BKW_ALL_MASKED",
            bkw_tier_used=0,
            bkw_trace=("bkw:all_candidates_masked",),
            bkw_hits=(),
        )
    if not bkw_vis_items:
        return GazetteerVolRecallResult(
            bkw_status="BKW_CORPUS_EMPTY",
            bkw_tier_used=0,
            bkw_trace=("bkw:visible_corpus_empty",),
            bkw_hits=(),
        )
    bkw_trc: List[str] = ["bkw:tier0_strict_visible_recall"]
    bkw_rhits = _bkw_dual_pass(bkw_vis_items, bkw_qterms, bkw_tzone, bkw_bscale, bkw_sscale, bkw_tier=0)

    if not bkw_rhits and bkw_tzone:
        bkw_rhits = _bkw_dual_pass(bkw_vis_items, bkw_qterms, "", bkw_bscale, bkw_sscale, bkw_tier=0)

    if not bkw_rhits:
        bkw_trc.append("bkw:zero_relevant_hits")
        return GazetteerVolRecallResult(
            bkw_status="BKW_ZERO_RELEVANT_HITS",
            bkw_tier_used=0,
            bkw_trace=tuple(bkw_trc),
            bkw_hits=(),
        )
    bkw_tu = bkw_rhits[0].bkw_tier
    bkw_code = "BKW_RELAXED_OK" if bkw_tu > 0 else "BKW_OK"
    return GazetteerVolRecallResult(
        bkw_status=bkw_code,
        bkw_tier_used=bkw_tu,
        bkw_trace=tuple(bkw_trc),
        bkw_hits=tuple(bkw_rhits),
    )
