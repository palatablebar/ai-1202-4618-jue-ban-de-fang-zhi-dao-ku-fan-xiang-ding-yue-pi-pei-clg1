"""绝版地方志到库反向订阅匹配主业务编排管道：串联 7 个独立子包并维护四维版本同步。"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from bookwatch.db_store import ArchiveWatchLedger
from bookwatch.query_runner import run_bkw_query_plan
from bookwatch.request_parser.service import GazetteerVolLexiconService
from bookwatch.arrival_catalog.service import GazetteerVolCatalogConflictError, GazetteerVolCatalogService
from bookwatch.copyright_gate.service import GazetteerVolRestrictionService
from bookwatch.reverse_matcher.service import GazetteerVolRecallService
from bookwatch.circulation_stats.service import GazetteerVolTelemetryService
from bookwatch.alert_prioritizer.service import GazetteerVolRankerService
from bookwatch.notify_receipt.service import GazetteerVolAuditService, GazetteerVolStaleReceiptError


class ArrivalMatchPipeline:
    """负责绝版地方志到库反向订阅匹配的在线检索、暂存发布、回滚、禁售更新与回执核验。"""

    def __init__(self, store: ArchiveWatchLedger) -> None:
        self.bkw_store = store
        self.bkw_lock = threading.RLock()
        conn = store.connection
        self.bkw_lexicon = GazetteerVolLexiconService(conn)
        self.bkw_catalog = GazetteerVolCatalogService(conn)
        self.bkw_restriction = GazetteerVolRestrictionService(conn)
        self.bkw_recall = GazetteerVolRecallService()
        self.bkw_telemetry = GazetteerVolTelemetryService(conn)
        self.bkw_ranker = GazetteerVolRankerService(conn)
        self.bkw_audit = GazetteerVolAuditService(conn)

    def read_bkw_status(self) -> Dict[str, Any]:
        """汇总数据库模式、表记录数、四维世代与熔断状态。"""
        with self.bkw_lock:
            editions = self.bkw_audit.read_bkw_editions()
            return {
                "service": "bookwatch",
                "title": "绝版地方志到库反向订阅匹配",
                "mode": "subscription",
                "db_path": str(self.bkw_store.bkw_db_path),
                "journal_mode": self.bkw_store.read_bkw_journal_mode(),
                "editions": editions.serialize_bkw_editions(),
                "active_schema": self.bkw_telemetry.active_bkw_schema(),
                "breaker_tripped": self.bkw_ranker.is_bkw_breaker_tripped(),
                "counts": self.bkw_store.fetch_bkw_counts(),
            }

    def execute_bkw_query(
        self,
        query_text: str,
        at: str = "2026-12-02T10:00:00Z",
        zone: str = "",
        limit: int = 5,
        user_id: Optional[str] = None,
        subject_id: str = "",
        layer: str = "",
        history: Optional[Sequence[str]] = None,
        export_receipt_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """执行从词典解析、禁售过滤、双路召回、双时点遥测到重排与回执签发的完整链路。"""
        with self.bkw_lock:
            fresh = run_bkw_query_plan(
                self.bkw_store.connection,
                query_text,
                at,
                zone,
                limit,
                user_id,
                subject_id,
                layer,
                history,
            )
            parsed = fresh.bkw_parsed
            cat_gen = fresh.bkw_cat_gen
            visibility = fresh.bkw_visibility
            recall_res = fresh.bkw_recall
            bundle = fresh.bkw_bundle
            plan = fresh.bkw_plan
            slip = self.bkw_audit.issue_bkw_receipt(
                parsed,
                visibility,
                plan,
                cat_gen,
                bundle.bkw_tel_gen,
                at,
                export_receipt_path,
                bkw_query_params={
                    "zone": zone,
                    "limit": int(limit),
                    "user_id": user_id or "",
                    "subject_id": subject_id,
                    "layer": layer,
                    "history": list(history or ()),
                },
            )
            plan_data = plan.serialize_bkw_plan()
            return {
                "service": "bookwatch",
                "evaluated_at": at,
                "outcome_code": plan_data["outcome_code"],
                "matched_alerts": plan_data["matched_alerts"],
                "quota_allocation": plan_data["quota_allocation"],
                "experiment_arm": plan_data["experiment_arm"],
                "breaker_tripped": plan_data["breaker_tripped"],
                "breaker_reason": plan_data["breaker_reason"],
                "grounded_answer": plan_data["grounded_answer"],
                "provisional_count": plan_data.get("provisional_count", 0),
                "query_analysis": parsed.serialize_bkw_query(),
                "visibility": visibility.serialize_bkw_visibility(),
                "recall": recall_res.serialize_bkw_recall(),
                "telemetry": bundle.serialize_bkw_bundle(),
                "receipt": slip.serialize_bkw_receipt(),
            }

    def upsert_bkw_lexicon_rule(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.bkw_lock:
            return self.bkw_lexicon.upsert_bkw_rule(payload, at)

    def list_bkw_lexicon_rules(self) -> List[Dict[str, Any]]:
        with self.bkw_lock:
            return [r.serialize_bkw_rule() for r in self.bkw_lexicon.list_bkw_rules()]

    def stage_bkw_catalog_batch(
        self,
        batch_id: str,
        rows: Sequence[Dict[str, Any]],
        at: str,
    ) -> Dict[str, Any]:
        with self.bkw_lock:
            summary = self.bkw_catalog.stage_bkw_batch(batch_id, rows, at)
            return summary.serialize_bkw_stage()

    def publish_bkw_catalog_batch(
        self,
        batch_id: str,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.bkw_lock:
            edition = self.bkw_catalog.publish_bkw_batch(batch_id, expected_generation, at)
            return edition.serialize_bkw_edition()

    def restore_bkw_catalog_generation(
        self,
        target_generation: int,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.bkw_lock:
            edition = self.bkw_catalog.restore_bkw_generation(target_generation, expected_generation, at)
            return edition.serialize_bkw_edition()

    def list_bkw_catalog_items(self) -> List[Dict[str, Any]]:
        with self.bkw_lock:
            return [it.serialize_bkw_item() for it in self.bkw_catalog.list_bkw_items()]

    def set_bkw_restriction(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.bkw_lock:
            return self.bkw_restriction.set_bkw_restriction(payload, at)

    def upsert_bkw_grant(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.bkw_lock:
            return self.bkw_restriction.upsert_bkw_grant(payload, at)

    def ingest_bkw_telemetry(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.bkw_lock:
            return self.bkw_telemetry.ingest_bkw_point(payload, at)

    def trip_bkw_breaker(self, reason: str, at: str) -> Dict[str, Any]:
        with self.bkw_lock:
            return self.bkw_ranker.trip_bkw_breaker(reason, at)

    def reset_bkw_breaker(self, at: str) -> Dict[str, Any]:
        with self.bkw_lock:
            return self.bkw_ranker.reset_bkw_breaker(at)

    def verify_bkw_receipt(self, receipt_id: str) -> Dict[str, Any]:
        with self.bkw_lock:
            chk = self.bkw_audit.verify_bkw_receipt(receipt_id)
            return chk.serialize_bkw_check()

    def submit_bkw_feedback(self, receipt_id: str, note: str, at: str) -> Dict[str, Any]:
        with self.bkw_lock:
            return self.bkw_audit.submit_bkw_feedback(receipt_id, note, at)


GazetteerVolPipelineConflictError = GazetteerVolCatalogConflictError
GazetteerVolPipelineStaleReceiptError = GazetteerVolStaleReceiptError
