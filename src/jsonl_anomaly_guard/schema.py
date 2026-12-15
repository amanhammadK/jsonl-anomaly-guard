"""Schema baseline inference and drift detection for JSONL objects."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonl_anomaly_guard.models import Anomaly, AnomalyKind, Severity

CANONICAL_TYPES = frozenset({"null", "boolean", "number", "string", "array", "object"})

_TYPE_ALIASES: dict[str, str] = {
    "null": "null",
    "none": "null",
    "bool": "boolean",
    "boolean": "boolean",
    "int": "number",
    "integer": "number",
    "float": "number",
    "double": "number",
    "number": "number",
    "str": "string",
    "string": "string",
    "list": "array",
    "array": "array",
    "dict": "object",
    "object": "object",
}


def json_type_name(value: Any) -> str:
    """Return the canonical JSON type name for a Python value."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def normalize_type_name(name: str) -> str:
    """Normalize user-provided type names into canonical JSON type names."""
    key = name.strip().lower()
    if key not in _TYPE_ALIASES:
        allowed = ", ".join(sorted(CANONICAL_TYPES))
        raise ValueError(f"Unknown JSON type {name!r}; expected one of: {allowed}")
    return _TYPE_ALIASES[key]


@dataclass(frozen=True)
class FieldSpec:
    """Schema expectation for a single top-level JSON key."""

    types: frozenset[str]
    required: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "types": sorted(self.types),
            "required": self.required,
        }


@dataclass(frozen=True)
class SchemaBaseline:
    """Expected top-level schema for a JSONL event stream."""

    fields: dict[str, FieldSpec]
    allow_extra_keys: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "allow_extra_keys": self.allow_extra_keys,
            "fields": {name: spec.to_dict() for name, spec in sorted(self.fields.items())},
        }

    def save(self, path: str | Path) -> None:
        """Write baseline specification to a formatted JSON file."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> SchemaBaseline:
        """Load baseline specification from a JSON file."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Schema baseline JSON must be an object")
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SchemaBaseline:
        """Construct a SchemaBaseline from rich or shorthand dictionary syntax.

        Rich syntax:
            {
                "allow_extra_keys": false,
                "fields": {"amount": {"types": ["number"], "required": true}}
            }

        Shorthand syntax:
            {"amount": "number", "note": ["string", "null"]}
        """
        if "fields" in data and isinstance(data["fields"], dict):
            allow_extra = bool(data.get("allow_extra_keys", False))
            raw_fields = data["fields"]
        else:
            allow_extra = bool(data.get("allow_extra_keys", False))
            raw_fields = {k: v for k, v in data.items() if k != "allow_extra_keys"}

        parsed_fields: dict[str, FieldSpec] = {}
        for field_name, raw_spec in raw_fields.items():
            if not isinstance(field_name, str):
                raise ValueError(f"Field names must be strings, got {type(field_name).__name__}")
            if isinstance(raw_spec, str):
                types = frozenset({normalize_type_name(raw_spec)})
                required = True
            elif isinstance(raw_spec, list):
                if not raw_spec:
                    raise ValueError(f"Field {field_name!r} must specify at least one type")
                types = frozenset(normalize_type_name(str(item)) for item in raw_spec)
                required = True
            elif isinstance(raw_spec, dict):
                raw_types = raw_spec.get("types")
                if isinstance(raw_types, str):
                    type_items = [raw_types]
                elif isinstance(raw_types, list) and raw_types:
                    type_items = [str(item) for item in raw_types]
                else:
                    raise ValueError(
                        f"Field {field_name!r} requires a non-empty 'types' list or string"
                    )
                types = frozenset(normalize_type_name(item) for item in type_items)
                required = bool(raw_spec.get("required", True))
            else:
                raise ValueError(f"Unsupported spec for field {field_name!r}: {raw_spec!r}")
            parsed_fields[field_name] = FieldSpec(types=types, required=required)

        return cls(fields=parsed_fields, allow_extra_keys=allow_extra)


class StreamingSchemaLearner:
    """Learns a SchemaBaseline incrementally in O(1) memory per distinct field."""

    def __init__(self, *, required_threshold: float = 1.0, allow_extra_keys: bool = False) -> None:
        if not 0.0 < required_threshold <= 1.0:
            raise ValueError("required_threshold must be in (0.0, 1.0]")
        self.required_threshold = required_threshold
        self.allow_extra_keys = allow_extra_keys
        self._event_count = 0
        self._field_counts: dict[str, int] = {}
        self._field_types: dict[str, set[str]] = {}

    @property
    def event_count(self) -> int:
        return self._event_count

    def observe(self, event: dict[str, Any]) -> None:
        """Record field presence and types from one parsed JSON event."""
        self._event_count += 1
        for key, value in event.items():
            self._field_counts[key] = self._field_counts.get(key, 0) + 1
            observed = self._field_types.setdefault(key, set())
            observed.add(json_type_name(value))

    def build(self) -> SchemaBaseline:
        """Materialize a SchemaBaseline from observed events."""
        fields: dict[str, FieldSpec] = {}
        total = max(self._event_count, 1)
        for key, types in self._field_types.items():
            presence_ratio = self._field_counts[key] / total
            fields[key] = FieldSpec(
                types=frozenset(types),
                required=presence_ratio >= self.required_threshold,
            )
        return SchemaBaseline(fields=fields, allow_extra_keys=self.allow_extra_keys)


def infer_baseline(
    events: Iterable[dict[str, Any]],
    *,
    required_threshold: float = 1.0,
    allow_extra_keys: bool = False,
) -> SchemaBaseline:
    """Infer a SchemaBaseline from an iterable of event dictionaries."""
    learner = StreamingSchemaLearner(
        required_threshold=required_threshold,
        allow_extra_keys=allow_extra_keys,
    )
    for event in events:
        learner.observe(event)
    return learner.build()


def check_schema(
    event: dict[str, Any],
    baseline: SchemaBaseline,
    line_number: int,
) -> list[Anomaly]:
    """Compare one event against a SchemaBaseline and return any drift anomalies."""
    anomalies: list[Anomaly] = []

    if not baseline.allow_extra_keys:
        for key in sorted(event.keys()):
            if key not in baseline.fields:
                observed_type = json_type_name(event[key])
                anomalies.append(
                    Anomaly(
                        kind=AnomalyKind.SCHEMA_UNEXPECTED_KEY,
                        severity=Severity.MEDIUM,
                        line_number=line_number,
                        field=key,
                        message=f"Unexpected key {key!r} (type={observed_type}) not in baseline",
                        details={"observed_type": observed_type},
                    )
                )

    for key, spec in baseline.fields.items():
        if key not in event:
            if spec.required:
                anomalies.append(
                    Anomaly(
                        kind=AnomalyKind.SCHEMA_MISSING_KEY,
                        severity=Severity.HIGH,
                        line_number=line_number,
                        field=key,
                        message=f"Missing required key {key!r}",
                        details={"expected_types": sorted(spec.types)},
                    )
                )
            continue

        observed_type = json_type_name(event[key])
        if observed_type not in spec.types:
            expected = sorted(spec.types)
            anomalies.append(
                Anomaly(
                    kind=AnomalyKind.SCHEMA_TYPE_FLIP,
                    severity=Severity.HIGH,
                    line_number=line_number,
                    field=key,
                    value=event[key],
                    message=(
                        f"Type flip on {key!r}: expected {', '.join(expected)}, got {observed_type}"
                    ),
                    details={
                        "expected_types": expected,
                        "observed_type": observed_type,
                    },
                )
            )

    return anomalies
