"""Streaming anomaly detection engine for JSONL event logs."""

from __future__ import annotations

import json
import math
from collections import Counter, OrderedDict
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from jsonl_anomaly_guard.models import (
    Anomaly,
    AnomalyKind,
    EventResult,
    GuardConfig,
    RunSummary,
    Severity,
)
from jsonl_anomaly_guard.schema import (
    SchemaBaseline,
    StreamingSchemaLearner,
    check_schema,
    json_type_name,
)
from jsonl_anomaly_guard.stats import (
    BoundedIdCache,
    NumericFieldTracker,
    VelocityTracker,
)
from jsonl_anomaly_guard.timestamps import parse_timestamp


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class AnomalyGuard:
    """Single-pass streaming detector for JSONL event logs.

    Maintains bounded O(1) state per tracked field/entity using Welford online
    moments, fixed-size rolling quartile windows, LRU idempotency caches, and
    rolling event-time velocity windows.
    """

    def __init__(
        self,
        config: GuardConfig | None = None,
        baseline: SchemaBaseline | None = None,
    ) -> None:
        self.config = config or GuardConfig()
        self.config.validate()

        self._baseline: SchemaBaseline | None = baseline
        self._learner: StreamingSchemaLearner | None = None
        if (
            self._baseline is None
            and self.config.detect_schema_drift
            and self.config.warmup_events > 0
        ):
            self._learner = StreamingSchemaLearner()

        self._numeric_trackers: dict[str, NumericFieldTracker] = {}
        self._id_cache = BoundedIdCache(
            max_size=self.config.dedup_window_size,
            ttl_seconds=self.config.dedup_ttl_seconds,
        )
        self._velocity = VelocityTracker(
            window_seconds=self.config.velocity_window_seconds,
            max_events=self.config.velocity_max_events,
            max_entities=self.config.max_entities,
        )

        self._max_timestamp: float | None = None
        self._entity_max_timestamps: OrderedDict[str, float] = OrderedDict()

        self._line_counter: int = 0
        self._total_lines: int = 0
        self._parsed_events: int = 0
        self._malformed_lines: int = 0
        self._anomalous_events: int = 0
        self._total_anomalies: int = 0
        self._counts_by_kind: Counter[str] = Counter()
        self._counts_by_severity: Counter[str] = Counter()
        self._observed_schema_types: dict[str, set[str]] = {}
        self._entity_anomaly_counts: Counter[str] = Counter()

    @property
    def baseline(self) -> SchemaBaseline | None:
        """Return the active SchemaBaseline, if explicitly provided or learned."""
        return self._baseline

    def set_baseline(self, baseline: SchemaBaseline) -> None:
        """Replace or activate the schema baseline used for drift detection."""
        self._baseline = baseline
        self._learner = None

    def process_line(self, line: str, line_number: int | None = None) -> EventResult | None:
        """Parse and evaluate a single JSONL line. Blank lines return None."""
        stripped = line.strip()
        if not stripped:
            if line_number is None:
                self._line_counter += 1
            return None

        if line_number is None:
            self._line_counter += 1
            current_line = self._line_counter
        else:
            current_line = line_number
            self._line_counter = max(self._line_counter, line_number)

        self._total_lines += 1

        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            self._malformed_lines += 1
            anomaly = Anomaly(
                kind=AnomalyKind.MALFORMED_JSON,
                severity=Severity.CRITICAL,
                line_number=current_line,
                message=f"Invalid JSON on line {current_line}: {exc.msg}",
                details={"position": exc.pos},
            )
            self._record_anomalies([anomaly])
            return EventResult(
                line_number=current_line,
                raw_event=None,
                anomalies=[anomaly],
                raw_line=stripped,
            )

        if not isinstance(parsed, dict):
            self._malformed_lines += 1
            observed_type = json_type_name(parsed)
            anomaly = Anomaly(
                kind=AnomalyKind.MALFORMED_JSON,
                severity=Severity.CRITICAL,
                line_number=current_line,
                message=(
                    f"Expected top-level JSON object on line {current_line}, got {observed_type}"
                ),
                details={"observed_type": observed_type},
            )
            self._record_anomalies([anomaly])
            return EventResult(
                line_number=current_line,
                raw_event=None,
                anomalies=[anomaly],
                raw_line=stripped,
            )

        return self._evaluate_event(parsed, current_line)

    def process_event(
        self,
        event: dict[str, Any],
        line_number: int | None = None,
    ) -> EventResult:
        """Evaluate an already-parsed JSON object dictionary."""
        if line_number is None:
            self._line_counter += 1
            current_line = self._line_counter
        else:
            current_line = line_number
            self._line_counter = max(self._line_counter, line_number)

        self._total_lines += 1
        return self._evaluate_event(event, current_line)

    def stream_lines(self, lines: Iterable[str]) -> Iterator[EventResult]:
        """Yield EventResult objects while streaming raw JSONL text lines."""
        for idx, line in enumerate(lines, start=1):
            result = self.process_line(line, line_number=idx)
            if result is not None:
                yield result

    def stream_file(self, path: str | Path) -> Iterator[EventResult]:
        """Stream and evaluate a JSONL file line by line without loading it into memory."""
        with Path(path).open("r", encoding="utf-8") as handle:
            yield from self.stream_lines(handle)

    def _evaluate_event(self, event: dict[str, Any], line_number: int) -> EventResult:
        self._parsed_events += 1
        anomalies: list[Anomaly] = []

        for key, value in event.items():
            self._observed_schema_types.setdefault(key, set()).add(json_type_name(value))

        entity = self._extract_string_field(event, self.config.entity_field)
        timestamp = self._extract_timestamp(event)

        if self.config.detect_schema_drift:
            anomalies.extend(self._check_schema_drift(event, line_number))

        if self.config.detect_backtracks and timestamp is not None:
            backtrack = self._check_backtrack(timestamp, entity, line_number)
            if backtrack is not None:
                anomalies.append(backtrack)

        if self.config.detect_duplicates:
            duplicate = self._check_duplicate(event, timestamp, entity, line_number)
            if duplicate is not None:
                anomalies.append(duplicate)

        if self.config.detect_velocity and entity is not None and timestamp is not None:
            burst = self._check_velocity(entity, timestamp, line_number)
            if burst is not None:
                anomalies.append(burst)

        if self.config.detect_outliers and self.config.outlier_method != "none":
            anomalies.extend(self._check_numeric_outliers(event, entity, line_number))

        if anomalies:
            self._record_anomalies(anomalies, entity=entity)

        return EventResult(
            line_number=line_number,
            raw_event=event,
            anomalies=anomalies,
            timestamp=timestamp,
        )

    def _extract_string_field(self, event: dict[str, Any], field_name: str | None) -> str | None:
        if not field_name or field_name not in event:
            return None
        val = event[field_name]
        if val is None or isinstance(val, (dict, list)):
            return None
        text = str(val).strip()
        return text if text else None

    def _extract_timestamp(self, event: dict[str, Any]) -> float | None:
        ts_field = self.config.timestamp_field
        if not ts_field or ts_field not in event:
            return None
        return parse_timestamp(event[ts_field])

    def _check_schema_drift(self, event: dict[str, Any], line_number: int) -> list[Anomaly]:
        if self._baseline is not None:
            return check_schema(event, self._baseline, line_number)
        if self._learner is not None:
            self._learner.observe(event)
            if self._learner.event_count >= self.config.warmup_events:
                self._baseline = self._learner.build()
                self._learner = None
        return []

    def _check_backtrack(
        self,
        timestamp: float,
        entity: str | None,
        line_number: int,
    ) -> Anomaly | None:
        tolerance = self.config.backtrack_tolerance_seconds
        if self.config.per_entity_backtrack:
            if entity is None:
                return None
            prev_max = self._entity_max_timestamps.get(entity)
            if prev_max is not None and timestamp < (prev_max - tolerance):
                delta = prev_max - timestamp
                return Anomaly(
                    kind=AnomalyKind.TIMESTAMP_BACKTRACK,
                    severity=Severity.MEDIUM,
                    line_number=line_number,
                    field=self.config.timestamp_field,
                    entity=entity,
                    value=timestamp,
                    message=(
                        f"Timestamp backtracked by {delta:.3f}s for entity {entity!r} "
                        f"(got {timestamp:.3f}, max seen {prev_max:.3f})"
                    ),
                    details={
                        "previous_max_ts": round(prev_max, 6),
                        "backtrack_seconds": round(delta, 6),
                    },
                )
            if prev_max is None or timestamp > prev_max:
                self._entity_max_timestamps[entity] = timestamp
                self._entity_max_timestamps.move_to_end(entity)
                while len(self._entity_max_timestamps) > self.config.max_entities:
                    self._entity_max_timestamps.popitem(last=False)
            return None

        if self._max_timestamp is not None and timestamp < (self._max_timestamp - tolerance):
            delta = self._max_timestamp - timestamp
            return Anomaly(
                kind=AnomalyKind.TIMESTAMP_BACKTRACK,
                severity=Severity.MEDIUM,
                line_number=line_number,
                field=self.config.timestamp_field,
                entity=entity,
                value=timestamp,
                message=(
                    f"Timestamp backtracked by {delta:.3f}s "
                    f"(got {timestamp:.3f}, max seen {self._max_timestamp:.3f})"
                ),
                details={
                    "previous_max_ts": round(self._max_timestamp, 6),
                    "backtrack_seconds": round(delta, 6),
                },
            )
        if self._max_timestamp is None or timestamp > self._max_timestamp:
            self._max_timestamp = timestamp
        return None

    def _check_duplicate(
        self,
        event: dict[str, Any],
        timestamp: float | None,
        entity: str | None,
        line_number: int,
    ) -> Anomaly | None:
        event_id = self._extract_string_field(event, self.config.id_field)
        if event_id is None:
            return None
        is_dup, first_line = self._id_cache.check_and_record(
            event_id=event_id,
            line_number=line_number,
            timestamp=timestamp,
        )
        if not is_dup:
            return None
        return Anomaly(
            kind=AnomalyKind.DUPLICATE_ID,
            severity=Severity.HIGH,
            line_number=line_number,
            field=self.config.id_field,
            entity=entity,
            value=event_id,
            message=f"Duplicate idempotency ID {event_id!r} (first seen on line {first_line})",
            details={"first_seen_line": first_line},
        )

    def _check_velocity(
        self,
        entity: str,
        timestamp: float,
        line_number: int,
    ) -> Anomaly | None:
        exceeded, count = self._velocity.record(entity, timestamp)
        if not exceeded:
            return None
        severity = (
            Severity.CRITICAL if count >= self.config.velocity_max_events * 2 else Severity.HIGH
        )
        return Anomaly(
            kind=AnomalyKind.VELOCITY_BURST,
            severity=severity,
            line_number=line_number,
            field=self.config.entity_field,
            entity=entity,
            value=count,
            message=(
                f"Velocity burst for entity {entity!r}: {count} events in "
                f"{self.config.velocity_window_seconds:g}s window "
                f"(limit {self.config.velocity_max_events})"
            ),
            details={
                "window_count": count,
                "window_seconds": self.config.velocity_window_seconds,
                "threshold": self.config.velocity_max_events,
            },
        )

    def _check_numeric_outliers(
        self,
        event: dict[str, Any],
        entity: str | None,
        line_number: int,
    ) -> list[Anomaly]:
        anomalies: list[Anomaly] = []
        if self.config.numeric_fields is not None:
            candidate_fields = self.config.numeric_fields
        else:
            excluded = {self.config.timestamp_field, self.config.id_field}
            candidate_fields = tuple(key for key in sorted(event.keys()) if key not in excluded)

        method = self.config.outlier_method
        check_z = method in ("zscore", "both")
        check_iqr = method in ("iqr", "both")

        for field_name in candidate_fields:
            if field_name not in event:
                continue
            raw_val = event[field_name]
            if not _is_finite_number(raw_val):
                continue
            val = float(raw_val)

            tracker = self._numeric_trackers.get(field_name)
            if tracker is None:
                tracker = NumericFieldTracker(iqr_window_size=self.config.iqr_window_size)
                self._numeric_trackers[field_name] = tracker

            flagged = False
            if tracker.welford.count >= self.config.min_samples:
                if check_z:
                    z = tracker.welford.zscore(val)
                    if z is not None and abs(z) > self.config.zscore_threshold:
                        flagged = True
                        z_display = "inf" if math.isinf(z) else f"{z:.2f}"
                        severity = (
                            Severity.CRITICAL
                            if math.isinf(z) or abs(z) >= self.config.zscore_threshold * 1.5
                            else Severity.HIGH
                        )
                        anomalies.append(
                            Anomaly(
                                kind=AnomalyKind.NUMERIC_ZSCORE_OUTLIER,
                                severity=severity,
                                line_number=line_number,
                                field=field_name,
                                entity=entity,
                                value=raw_val,
                                message=(
                                    f"Z-score outlier on {field_name!r}: value={raw_val} "
                                    f"(z={z_display}, mean={tracker.welford.mean:.4f}, "
                                    f"stddev={tracker.welford.stddev:.4f})"
                                ),
                                details={
                                    "zscore": None if math.isinf(z) else round(z, 6),
                                    "threshold": self.config.zscore_threshold,
                                    "mean": round(tracker.welford.mean, 6),
                                    "stddev": round(tracker.welford.stddev, 6),
                                    "sample_count": tracker.welford.count,
                                },
                            )
                        )

                if check_iqr:
                    iqr_res = tracker.iqr.check_outlier(val, self.config.iqr_multiplier)
                    if iqr_res is not None and iqr_res[0]:
                        flagged = True
                        metrics = iqr_res[1]
                        anomalies.append(
                            Anomaly(
                                kind=AnomalyKind.NUMERIC_IQR_OUTLIER,
                                severity=Severity.MEDIUM,
                                line_number=line_number,
                                field=field_name,
                                entity=entity,
                                value=raw_val,
                                message=(
                                    f"IQR outlier on {field_name!r}: value={raw_val} outside "
                                    f"[{metrics['lower_fence']:.4f}, {metrics['upper_fence']:.4f}]"
                                ),
                                details={
                                    **metrics,
                                    "multiplier": self.config.iqr_multiplier,
                                    "window_count": tracker.iqr.count,
                                },
                            )
                        )

            if not flagged or self.config.update_stats_on_outlier:
                tracker.update(val)

        return anomalies

    def _record_anomalies(self, anomalies: list[Anomaly], entity: str | None = None) -> None:
        self._anomalous_events += 1
        self._total_anomalies += len(anomalies)
        for anomaly in anomalies:
            self._counts_by_kind[anomaly.kind.value] += 1
            self._counts_by_severity[anomaly.severity.value] += 1
        if entity is not None:
            self._entity_anomaly_counts[entity] += len(anomalies)
            if len(self._entity_anomaly_counts) > self.config.max_entities:
                # Keep top contributors while bounding counter cardinality.
                top_keep = dict(self._entity_anomaly_counts.most_common(self.config.max_entities))
                self._entity_anomaly_counts = Counter(top_keep)

    def summary(self, *, top_entities: int = 10) -> RunSummary:
        """Build an aggregate summary report of all processed events."""
        numeric_stats = {
            name: tracker.summary() for name, tracker in sorted(self._numeric_trackers.items())
        }
        schema_observed = {
            name: sorted(types) for name, types in sorted(self._observed_schema_types.items())
        }
        top_entity_list = [
            {"entity": entity, "anomaly_count": count}
            for entity, count in self._entity_anomaly_counts.most_common(top_entities)
        ]
        return RunSummary(
            total_lines=self._total_lines,
            parsed_events=self._parsed_events,
            malformed_lines=self._malformed_lines,
            anomalous_events=self._anomalous_events,
            total_anomalies=self._total_anomalies,
            counts_by_kind=dict(sorted(self._counts_by_kind.items())),
            counts_by_severity=dict(sorted(self._counts_by_severity.items())),
            numeric_field_stats=numeric_stats,
            schema_fields_observed=schema_observed,
            top_entities_by_anomalies=top_entity_list,
        )
