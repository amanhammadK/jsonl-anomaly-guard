"""Streaming schema-drift, velocity-spike, duplicate-event, and numeric-outlier detector."""

from __future__ import annotations

__version__ = "0.1.0"

from jsonl_anomaly_guard.engine import AnomalyGuard
from jsonl_anomaly_guard.models import (
    Anomaly,
    AnomalyKind,
    EventResult,
    GuardConfig,
    RunSummary,
    Severity,
)
from jsonl_anomaly_guard.reporter import (
    format_summary_json,
    format_summary_text,
    write_annotated_jsonl,
)
from jsonl_anomaly_guard.schema import (
    FieldSpec,
    SchemaBaseline,
    StreamingSchemaLearner,
    check_schema,
    infer_baseline,
    json_type_name,
)
from jsonl_anomaly_guard.stats import (
    BoundedIdCache,
    NumericFieldTracker,
    RollingIQR,
    VelocityTracker,
    WelfordStats,
)
from jsonl_anomaly_guard.timestamps import parse_timestamp

__all__ = [
    "__version__",
    "Anomaly",
    "AnomalyGuard",
    "AnomalyKind",
    "BoundedIdCache",
    "EventResult",
    "FieldSpec",
    "GuardConfig",
    "NumericFieldTracker",
    "RollingIQR",
    "RunSummary",
    "SchemaBaseline",
    "Severity",
    "StreamingSchemaLearner",
    "VelocityTracker",
    "WelfordStats",
    "check_schema",
    "format_summary_json",
    "format_summary_text",
    "infer_baseline",
    "json_type_name",
    "parse_timestamp",
    "write_annotated_jsonl",
]
