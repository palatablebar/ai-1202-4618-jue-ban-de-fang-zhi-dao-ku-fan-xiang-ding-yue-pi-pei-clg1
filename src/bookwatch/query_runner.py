"""共享的在线查询编排：供主管道签发回执与回执复检时重用同一套排序语义。"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from bookwatch.request_parser.contracts import GazetteerVolParsedQuery
from bookwatch.arrival_catalog.contracts import GazetteerVolCatalogItem
from bookwatch.copyright_gate.contracts import GazetteerVolVisibilitySnapshot
from bookwatch.reverse_matcher.contracts import GazetteerVolRecallResult
from bookwatch.circulation_stats.contracts import GazetteerVolSignalBundle
from bookwatch.alert_prioritizer.contracts import GazetteerVolRankingPlan
from bookwatch.request_parser.service import GazetteerVolLexiconService
from bookwatch.arrival_catalog.service import GazetteerVolCatalogService
from bookwatch.copyright_gate.service import GazetteerVolRestrictionService
from bookwatch.reverse_matcher.service import GazetteerVolRecallService
from bookwatch.circulation_stats.service import GazetteerVolTelemetryService
from bookwatch.alert_prioritizer.service import GazetteerVolRankerService


@dataclass(frozen=True)
class BkwQueryPlanResult:
    bkw_parsed: GazetteerVolParsedQuery
    bkw_visibility: GazetteerVolVisibilitySnapshot
    bkw_cat_gen: int
    bkw_recall: GazetteerVolRecallResult
    bkw_bundle: GazetteerVolSignalBundle
    bkw_plan: GazetteerVolRankingPlan


def run_bkw_query_plan(
    bkw_conn: sqlite3.Connection,
    bkw_query_text: str,
    bkw_at: str = "2026-12-02T10:00:00Z",
    bkw_zone: str = "",
    bkw_limit: int = 5,
    bkw_user_id: Optional[str] = None,
    bkw_subject_id: str = "",
    bkw_layer: str = "",
    bkw_history: Optional[Sequence[str]] = None,
    bkw_recheck: bool = False,
) -> BkwQueryPlanResult:
    """执行词典解析、禁售过滤、双路召回、双时点遥测与重排的完整链路。"""
    bkw_lexicon = GazetteerVolLexiconService(bkw_conn)
    bkw_catalog = GazetteerVolCatalogService(bkw_conn)
    bkw_restriction = GazetteerVolRestrictionService(bkw_conn)
    bkw_recall_svc = GazetteerVolRecallService()
    bkw_telemetry = GazetteerVolTelemetryService(bkw_conn)
    bkw_ranker = GazetteerVolRankerService(bkw_conn)

    bkw_parsed = bkw_lexicon.parse_bkw_request(bkw_query_text, bkw_at, bkw_history)
    bkw_items = bkw_catalog.list_bkw_items()
    bkw_cat_gen = bkw_catalog.current_bkw_cat_gen()
    bkw_visibility = bkw_restriction.evaluate_bkw_items(bkw_items, bkw_at, bkw_user_id)
    bkw_recall = bkw_recall_svc.retrieve_bkw_candidates(bkw_parsed, bkw_items, bkw_visibility, bkw_zone)
    # 只对本次真正可借且参与排序的卷册解析品相，禁借卷册不得经标准化扩散影响顺位。
    bkw_bundle = bkw_telemetry.resolve_bkw_bundle(
        bkw_items,
        bkw_at,
        bkw_scope_ids=bkw_visibility.bkw_visible_ids,
        bkw_recheck=bkw_recheck,
    )
    bkw_plan = bkw_ranker.rank_bkw_candidates(
        bkw_recall,
        bkw_items,
        bkw_bundle,
        bkw_limit,
        bkw_subject_id,
        bkw_layer,
        bkw_at,
    )
    return BkwQueryPlanResult(
        bkw_parsed=bkw_parsed,
        bkw_visibility=bkw_visibility,
        bkw_cat_gen=bkw_cat_gen,
        bkw_recall=bkw_recall,
        bkw_bundle=bkw_bundle,
        bkw_plan=bkw_plan,
    )


def snapshot_bkw_alerts(bkw_plan: GazetteerVolRankingPlan) -> List[Dict[str, Any]]:
    """把通知清单固化为可回读的轻量快照，用于复检时比对名单与顺位。"""
    return [
        {
            "vol_id": e.vol_id,
            "title": e.gazetteer_title,
            "final_score": round(e.bkw_score, 6),
            "signal_source": e.bkw_sig_src,
            "provisional": e.bkw_provisional,
            "quota_state": e.bkw_quota_state,
        }
        for e in bkw_plan.bkw_entries
    ]
