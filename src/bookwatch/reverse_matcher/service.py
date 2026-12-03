from typing import Sequence

from bookwatch.request_parser.contracts import GazetteerVolParsedQuery
from bookwatch.arrival_catalog.contracts import GazetteerVolCatalogItem
from bookwatch.copyright_gate.contracts import GazetteerVolVisibilitySnapshot
from bookwatch.reverse_matcher.contracts import GazetteerVolRecallResult
from bookwatch.reverse_matcher.watch_index import bkw_execute_recall


class GazetteerVolRecallService:
    def retrieve_bkw_candidates(
        self,
        bkw_parsed: GazetteerVolParsedQuery,
        book_arrivals: Sequence[GazetteerVolCatalogItem],
        bkw_vis: GazetteerVolVisibilitySnapshot,
        bkw_tzone: str = "",
        bkw_bscale: float = 1.0,
        bkw_sscale: float = 1.0,
    ) -> GazetteerVolRecallResult:
        bkw_vset = set(bkw_vis.bkw_visible_ids)
        bkw_vitems = [it for it in book_arrivals if it.vol_id in bkw_vset]
        return bkw_execute_recall(
            bkw_vis_items=bkw_vitems,
            bkw_qterms=bkw_parsed.bkw_terms,
            bkw_tzone=bkw_tzone,
            bkw_all_masked=bkw_vis.bkw_all_masked,
            bkw_mreason=bkw_vis.bkw_mask_reason,
            bkw_bscale=bkw_bscale,
            bkw_sscale=bkw_sscale,
        )
