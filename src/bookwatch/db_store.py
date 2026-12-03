"""绝版地方志到库反向订阅匹配 SQLite WAL 持久化存储层。"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Dict, Optional, Tuple

DEFAULT_BKW_DB_REL = Path("data/bookwatch_ledger.sqlite3")
BKW_EDITION_SLOTS: Tuple[str, ...] = ("lexicon", "catalog", "restriction", "telemetry")


def resolve_bkw_db_path(explicit_path: Optional[str] = None) -> Path:
    """按参数与环境变量 BOOKWATCH_DB_PATH 解析 SQLite 数据库文件路径。"""
    raw_path = explicit_path or os.environ.get("BOOKWATCH_DB_PATH", "").strip()
    if raw_path:
        return Path(raw_path).expanduser()
    return DEFAULT_BKW_DB_REL


def _build_bkw_schema_statements() -> Tuple[str, ...]:
    """构造绝版地方志到库反向订阅匹配所需的 9 张业务与版本台账表 DDL。"""
    return (
        """
        CREATE TABLE IF NOT EXISTS bkw_edition_ledger (
            bkw_domain_slot TEXT PRIMARY KEY,
            bkw_generation INTEGER NOT NULL,
            bkw_updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS bkw_lexicon_rules (
            bkw_rule_id TEXT PRIMARY KEY,
            bkw_alias_src TEXT NOT NULL,
            bkw_canon_dst TEXT NOT NULL,
            bkw_rule_prio INTEGER NOT NULL,
            bkw_equiv_grp TEXT NOT NULL,
            bkw_eff_start TEXT NOT NULL,
            bkw_eff_end TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS bkw_active_gazetteers (
            vol_id TEXT PRIMARY KEY,
            gazetteer_title TEXT NOT NULL,
            province_era TEXT NOT NULL,
            gazetteer_code TEXT NOT NULL,
            gazetteer_tags_json TEXT NOT NULL,
            preservation_grade REAL NOT NULL,
            bkw_base_score REAL NOT NULL,
            gazetteer_exp_pos INTEGER NOT NULL,
            gazetteer_is_new INTEGER NOT NULL,
            bkw_win_start TEXT NOT NULL,
            bkw_win_end TEXT NOT NULL,
            gazetteer_meta_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS bkw_staged_gazetteers (
            bkw_batch_id TEXT NOT NULL,
            vol_id TEXT NOT NULL,
            bkw_snapshot_json TEXT NOT NULL,
            bkw_updated_at TEXT NOT NULL,
            PRIMARY KEY (bkw_batch_id, vol_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS bkw_catalog_snapshots (
            bkw_generation INTEGER PRIMARY KEY,
            bkw_source_action TEXT NOT NULL,
            bkw_updated_at TEXT NOT NULL,
            bkw_snapshot_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS bkw_restriction_rules (
            vol_id TEXT NOT NULL,
            bkw_block_reason TEXT NOT NULL,
            bkw_win_start TEXT NOT NULL,
            bkw_win_end TEXT NOT NULL,
            bkw_is_blocked INTEGER NOT NULL,
            PRIMARY KEY (vol_id, bkw_win_start)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS bkw_telemetry_feed (
            vol_id TEXT NOT NULL,
            bkw_obs_val REAL NOT NULL,
            bkw_obs_unit TEXT NOT NULL,
            bkw_schema_ver TEXT NOT NULL,
            bkw_sampled_at TEXT NOT NULL,
            bkw_arrived_at TEXT NOT NULL,
            bkw_exp_arm TEXT NOT NULL,
            bkw_arm_impr INTEGER NOT NULL,
            bkw_arm_fail INTEGER NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS bkw_issued_receipts (
            bkw_receipt_id TEXT PRIMARY KEY,
            bkw_issued_at TEXT NOT NULL,
            bkw_query_text TEXT NOT NULL,
            bkw_outcome_code TEXT NOT NULL,
            bkw_editions_json TEXT NOT NULL,
            bkw_edition_digest TEXT NOT NULL,
            bkw_result_ids_json TEXT NOT NULL,
            bkw_feedback_cnt INTEGER NOT NULL DEFAULT 0,
            bkw_result_digest TEXT NOT NULL DEFAULT '',
            bkw_query_at TEXT NOT NULL DEFAULT '',
            bkw_query_params_json TEXT NOT NULL DEFAULT '{}',
            bkw_result_alerts_json TEXT NOT NULL DEFAULT '[]'
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS bkw_runtime_state (
            bkw_state_key TEXT PRIMARY KEY,
            bkw_state_json TEXT NOT NULL,
            bkw_updated_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_bkw_tel_item ON bkw_telemetry_feed (vol_id, bkw_sampled_at)",
        "CREATE INDEX IF NOT EXISTS idx_bkw_rest_item ON bkw_restriction_rules (vol_id, bkw_is_blocked)",
    )


class ArchiveWatchLedger:
    """管理绝版地方志到库反向订阅匹配的 SQLite WAL 连接、表结构初始化与状态统计。"""

    def __init__(self, db_path: Path) -> None:
        self.bkw_db_path = Path(db_path)
        self.bkw_db_path.parent.mkdir(parents=True, exist_ok=True)
        self._bkw_conn: sqlite3.Connection = sqlite3.connect(
            str(self.bkw_db_path),
            check_same_thread=False,
            timeout=15.0,
        )
        self._bkw_conn.execute("PRAGMA journal_mode=WAL")
        self._bkw_conn.execute("PRAGMA synchronous=NORMAL")
        self._bkw_conn.execute("PRAGMA foreign_keys=ON")
        self._bkw_conn.execute("PRAGMA busy_timeout=5000")
        self.initialize_bkw_schema()

    @property
    def connection(self) -> sqlite3.Connection:
        return self._bkw_conn

    def initialize_bkw_schema(self, init_at: str = "2026-12-01T00:00:00Z") -> None:
        with self._bkw_conn:
            for ddl_sql in _build_bkw_schema_statements():
                self._bkw_conn.execute(ddl_sql)
            self._ensure_bkw_receipt_columns()
            for slot_name in BKW_EDITION_SLOTS:
                self._bkw_conn.execute(
                    "INSERT OR IGNORE INTO bkw_edition_ledger (bkw_domain_slot, bkw_generation, bkw_updated_at) VALUES (?, ?, ?)",
                    (slot_name, 1, init_at),
                )

    def _ensure_bkw_receipt_columns(self) -> None:
        """旧库升级：为已存在的回执台账补齐结果快照相关列，保证可原地复检。"""
        bkw_existing = {
            str(row[1])
            for row in self._bkw_conn.execute("PRAGMA table_info(bkw_issued_receipts)").fetchall()
        }
        bkw_wanted = {
            "bkw_result_digest": "TEXT NOT NULL DEFAULT ''",
            "bkw_query_at": "TEXT NOT NULL DEFAULT ''",
            "bkw_query_params_json": "TEXT NOT NULL DEFAULT '{}'",
            "bkw_result_alerts_json": "TEXT NOT NULL DEFAULT '[]'",
        }
        for bkw_col, bkw_ddl in bkw_wanted.items():
            if bkw_col not in bkw_existing:
                self._bkw_conn.execute(f"ALTER TABLE bkw_issued_receipts ADD COLUMN {bkw_col} {bkw_ddl}")

    def fetch_bkw_counts(self) -> Dict[str, int]:
        """返回关键表当前记录数，用于健康检查与运维巡检。"""
        table_map = {
            "lexicon_rules": "bkw_lexicon_rules",
            "gazetteers": "bkw_active_gazetteers",
            "staged_rows": "bkw_staged_gazetteers",
            "snapshots": "bkw_catalog_snapshots",
            "restrictions": "bkw_restriction_rules",
            "telemetry_points": "bkw_telemetry_feed",
            "receipts": "bkw_issued_receipts",
        }
        counts: Dict[str, int] = {}
        for label, tbl_name in table_map.items():
            row = self._bkw_conn.execute(f"SELECT COUNT(1) FROM {tbl_name}").fetchone()
            counts[label] = int(row[0]) if row else 0
        return counts

    def read_bkw_journal_mode(self) -> str:
        row = self._bkw_conn.execute("PRAGMA journal_mode").fetchone()
        return str(row[0]).lower() if row else "unknown"

    def close(self) -> None:
        if self._bkw_conn is not None:
            self._bkw_conn.close()
