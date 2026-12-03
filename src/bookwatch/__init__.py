"""绝版地方志到库反向订阅匹配后端服务包。"""

from bookwatch.db_store import ArchiveWatchLedger, resolve_bkw_db_path
from bookwatch.pipeline import ArrivalMatchPipeline
from bookwatch.seed_loader import load_bkw_baseline_seed, load_bkw_dirty_bundle

PACKAGE_NAME = "bookwatch"
SERVICE_TITLE = "绝版地方志到库反向订阅匹配"
DEFAULT_PORT = 18257
DEFAULT_ENDPOINT = "/api/v1/alerts"
METRIC_FIELD = "preservation_grade"
METRIC_UNIT = "grade"
ALT_METRIC_UNIT = "pct"
ZONE_FIELD = "province_era"
ARCHETYPE_MODE = "subscription"
RESULT_COLLECTION_KEY = "matched_alerts"


def describe_bkw_package() -> dict[str, object]:
    """返回服务包元信息，便于自检与路由清单核对。"""
    return {
        "package": PACKAGE_NAME,
        "title": SERVICE_TITLE,
        "port": DEFAULT_PORT,
        "endpoint": DEFAULT_ENDPOINT,
        "metric": METRIC_FIELD,
        "unit": METRIC_UNIT,
        "zone_field": ZONE_FIELD,
        "mode": ARCHETYPE_MODE,
    }


__all__ = [
    "ARCHETYPE_MODE",
    "DEFAULT_ENDPOINT",
    "DEFAULT_PORT",
    "METRIC_FIELD",
    "METRIC_UNIT",
    "PACKAGE_NAME",
    "RESULT_COLLECTION_KEY",
    "SERVICE_TITLE",
    "ZONE_FIELD",
    "ArchiveWatchLedger",
    "ArrivalMatchPipeline",
    "describe_bkw_package",
    "load_bkw_baseline_seed",
    "load_bkw_dirty_bundle",
    "resolve_bkw_db_path",
]
