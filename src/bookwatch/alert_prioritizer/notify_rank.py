import hashlib
import math
from typing import Dict, List, Sequence, Tuple

from bookwatch.arrival_catalog.contracts import GazetteerVolCatalogItem
from bookwatch.reverse_matcher.contracts import GazetteerVolRecallHit
from bookwatch.circulation_stats.contracts import GazetteerVolResolvedSignal
from bookwatch.alert_prioritizer.contracts import GazetteerVolRankedEntry


def bkw_stable_softmax(bkw_logits: Sequence[float], bkw_temp: float = 1.0) -> List[float]:
    if not bkw_logits:
        return []
    bkw_t = max(1e-6, float(bkw_temp))
    bkw_sc = [float(x) / bkw_t for x in bkw_logits]
    bkw_pk = max(bkw_sc)
    bkw_ex = [math.exp(x - bkw_pk) for x in bkw_sc]
    bkw_dn = sum(bkw_ex)
    if bkw_dn <= 0.0:
        return [1.0 / len(bkw_logits) for _ in bkw_logits]
    return [v / bkw_dn for v in bkw_ex]


def bkw_select_entries(
    bkw_hits: Sequence[GazetteerVolRecallHit],
    bkw_imap: Dict[str, GazetteerVolCatalogItem],
    bkw_smap: Dict[str, GazetteerVolResolvedSignal],
    bkw_limit: int,
) -> List[GazetteerVolRankedEntry]:
    bkw_sc: List[Tuple[float, GazetteerVolCatalogItem, GazetteerVolRecallHit, GazetteerVolResolvedSignal]] = []
    for bkw_hit in bkw_hits:
        book_arrival = bkw_imap[bkw_hit.vol_id]
        bkw_sig = bkw_smap[bkw_hit.vol_id]
        bkw_tp = bkw_hit.bkw_tier * 0.25
        bkw_val = (bkw_hit.bkw_rrf * 32.0) + (book_arrival.bkw_base_score * 1.2) + max(-0.4, min(0.4, bkw_sig.bkw_zscore * 0.15)) - bkw_tp
        bkw_sc.append((bkw_val, book_arrival, bkw_hit, bkw_sig))
    bkw_sc.sort(key=lambda r: (-r[0], r[1].vol_id))
    bkw_prs = bkw_stable_softmax([r[0] for r in bkw_sc], bkw_temp=1.0)
    bkw_res: List[GazetteerVolRankedEntry] = []
    for bkw_idx, (bkw_val, book_arrival, bkw_hit, bkw_sig) in enumerate(bkw_sc[:bkw_limit]):
        bkw_rsn = "BKW_RELAXED_RANKED" if bkw_hit.bkw_tier > 0 else "BKW_DIRECT_RANKED"
        bkw_res.append(
            GazetteerVolRankedEntry(
                vol_id=book_arrival.vol_id,
                gazetteer_title=book_arrival.gazetteer_title,
                province_era=book_arrival.province_era,
                bkw_score=bkw_val,
                bkw_prob=bkw_prs[bkw_idx],
                bkw_sig_val=bkw_sig.bkw_canon_val,
                bkw_sig_src=bkw_sig.bkw_src_kind,
                bkw_fb_reason=bkw_sig.bkw_fb_reason,
                bkw_dec_reason=bkw_rsn,
            )
        )
    return bkw_res

