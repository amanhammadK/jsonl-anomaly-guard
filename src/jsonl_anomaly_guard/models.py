"""Core data models and configuration for jsonl-anomaly-guard."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dataclass_field
from enum import Enum
from typing import Any


class AnomalyKind(str, Enum):
    """Supported anomaly classifications."""

    MALFORMED_JSON = "malformed_json"
    SCHEMA_UNEXPECTED_KEY = "schema_unexpected_key"
    SCHEMA_MISSING_KEY = "schema_missing_key"
    SCHEMA_TYPE_FLIP = "schema_type_flip"
    NUMERIC_ZSCORE_OUTLIER = "numeric_zscore_outlier"
    NUMERIC_IQR_OUTLIER = "numeric_iqr_outlier"
    DUPLICATE_ID = "duplicate_id"
    VELOCITY_BURST = "velocity_burst"
    TIMESTAMP_BACKTRACK = "timestamp_backtrack"


class Severity(str, Enum):
    """Severity level attached to an anomaly record."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


VALID_OUTLIER_METHODS = frozenset({"zscore", "iqr", "both", "none"})


@dataclass(frozen=True)
class Anomaly:
    """Single detected anomaly tied to an input line."""

    kind: AnomalyKind
    severity: Severity
    line_number: int
    message: str
    field: str | None = None
    entity: str | None = None
    value: Any = None
    details: dict[str, Any] = dataclass_field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize anomaly to a JSON-compatible dictionary."""
        payload: dict[str, Any] = {
            "kind": self.kind.value,
            "severity": self.severity.value,
            "line_number": self.line_number,
            "message": self.message,
        }
        if self.field is not None:
            payload["field"] = self.field
        if self.entity is not None:
            payload["entity"] = self.entity
        if self.value is not None:
            payload["value"] = self.value
        if self.details:
            payload["details"] = self.details
        return payload


@dataclass(frozen=True)
class EventResult:
    """Evaluation output for a single JSONL record."""

    line_number: int
    raw_event: dict[str, Any] | None
    anomalies: list[Anomaly] = dataclass_field(default_factory=list)
    timestamp: float | None = None
    raw_line: str | None = None

    @property
    def is_anomalous(self) -> bool:
        """Return True if at least one anomaly was recorded for this line."""
        return bool(self.anomalies)

    def to_annotated_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable event annotated with detected anomalies."""
        if self.raw_event is not None:
            annotated = dict(self.raw_event)
        else:
            annotated = {"_raw_line": self.raw_line or ""}
        annotated["_line_number"] = self.line_number
        annotated["_anomalies"] = [anomaly.to_dict() for anomaly in self.anomalies]
        return annotated


@dataclass
class GuardConfig:
    """Configuration options for the streaming anomaly detector."""

    timestamp_field: str | None = "timestamp"
    id_field: str | None = "event_id"
    entity_field: str | None = "entity_id"
    numeric_fields: tuple[str, ...] | None = None
    zscore_threshold: float = 3.5
    iqr_multiplier: float = 1.5
    outlier_method: str = "both"
    min_samples: int = 20
    iqr_window_size: int = 256
    warmup_events: int = 10
    velocity_window_seconds: float = 60.0
    velocity_max_events: int = 10
    max_entities: int = 50_000
    dedup_window_size: int = 100_000
    dedup_ttl_seconds: float | None = None
    backtrack_tolerance_seconds: float = 0.0
    per_entity_backtrack: bool = False
    detect_schema_drift: bool = True
    detect_outliers: bool = True
    detect_duplicates: bool = True
    detect_velocity: bool = True
    detect_backtracks: bool = True
    update_stats_on_outlier: bool = False

    def validate(self) -> None:
        """Validate configuration bounds and raise ValueError on invalid input."""
        if self.outlier_method not in VALID_OUTLIER_METHODS:
            allowed = ", ".join(sorted(VALID_OUTLIER_METHODS))
            raise ValueError(
                f"Invalid outlier_method {self.outlier_method!r}; expected one of: {allowed}"
            )
        if self.zscore_threshold <= 0:
            raise ValueError("zscore_threshold must be > 0")
        if self.iqr_multiplier <= 0:
            raise ValueError("iqr_multiplier must be > 0")
        if self.min_samples < 2:
            raise ValueError("min_samples must be >= 2")
        if self.iqr_window_size < 4:
            raise ValueError("iqr_window_size must be >= 4")
        if self.warmup_events < 0:
            raise ValueError("warmup_events must be >= 0")
        if self.velocity_window_seconds <= 0:
            raise ValueError("velocity_window_seconds must be > 0")
        if self.velocity_max_events < 1:
            raise ValueError("velocity_max_events must be >= 1")
        if self.max_entities < 1:
            raise ValueError("max_entities must be >= 1")
        if self.dedup_window_size < 1:
            raise ValueError("dedup_window_size must be >= 1")
        if self.dedup_ttl_seconds is not None and self.dedup_ttl_seconds <= 0:
            raise ValueError("dedup_ttl_seconds must be > 0 when set")
        if self.backtrack_tolerance_seconds < 0:
            raise ValueError("backtrack_tolerance_seconds must be >= 0")


@dataclass
class RunSummary:
    """Aggregate report produced after scanning a JSONL stream."""

    total_lines: int
    parsed_events: int
    malformed_lines: int
    anomalous_events: int
    total_anomalies: int
    counts_by_kind: dict[str, int]
    counts_by_severity: dict[str, int]
    numeric_field_stats: dict[str, dict[str, Any]]
    schema_fields_observed: dict[str, list[str]]
    top_entities_by_anomalies: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        """Serialize run summary to a JSON-compatible dictionary."""
        return {
            "total_lines": self.total_lines,
            "parsed_events": self.parsed_events,
            "malformed_lines": self.malformed_lines,
            "anomalous_events": self.anomalous_events,
            "total_anomalies": self.total_anomalies,
            "counts_by_kind": dict(self.counts_by_kind),
            "counts_by_severity": dict(self.counts_by_severity),
            "numeric_field_stats": self.numeric_field_stats,
            "schema_fields_observed": self.schema_fields_observed,
            "top_entities_by_anomalies": list(self.top_entities_by_anomalies),
        }
