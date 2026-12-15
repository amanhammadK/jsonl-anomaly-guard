"""Unit tests for timestamp parsing and schema baseline drift checks."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from jsonl_anomaly_guard.models import AnomalyKind
from jsonl_anomaly_guard.schema import (
    SchemaBaseline,
    check_schema,
    infer_baseline,
    json_type_name,
)
from jsonl_anomaly_guard.timestamps import parse_timestamp


def test_parse_timestamp_formats() -> None:
    iso_z = parse_timestamp("2026-06-15T12:00:00Z")
    iso_offset = parse_timestamp("2026-06-15T14:00:00+02:00")
    iso_naive = parse_timestamp("2026-06-15T12:00:00")
    assert iso_z is not None
    assert iso_offset is not None
    assert iso_naive is not None
    assert math.isclose(iso_z, iso_offset, abs_tol=1e-6)
    assert math.isclose(iso_z, iso_naive, abs_tol=1e-6)

    assert parse_timestamp(1_750_000_000) == 1_750_000_000.0
    assert parse_timestamp("1750000000.5") == 1_750_000_000.5
    assert parse_timestamp(1_750_000_000_000) == 1_750_000_000.0
    assert parse_timestamp(1_750_000_000_000_000) == 1_750_000_000.0

    assert parse_timestamp(True) is None
    assert parse_timestamp(None) is None
    assert parse_timestamp("not-a-timestamp") is None
    assert parse_timestamp(float("nan")) is None
    assert parse_timestamp({"nested": 1}) is None


def test_json_type_name_distinguishes_bool_from_number() -> None:
    assert json_type_name(True) == "boolean"
    assert json_type_name(False) == "boolean"
    assert json_type_name(42) == "number"
    assert json_type_name(3.14) == "number"
    assert json_type_name(None) == "null"
    assert json_type_name("hi") == "string"
    assert json_type_name([1, 2]) == "array"
    assert json_type_name({"a": 1}) == "object"


def test_schema_baseline_round_trip_and_shorthand(tmp_path: Path) -> None:
    baseline = SchemaBaseline.from_dict(
        {
            "event_id": "str",
            "amount": ["int", "float"],
            "active": "bool",
            "note": ["string", "null"],
        }
    )
    assert baseline.fields["event_id"].types == frozenset({"string"})
    assert baseline.fields["amount"].types == frozenset({"number"})
    assert baseline.fields["active"].types == frozenset({"boolean"})
    assert baseline.fields["note"].types == frozenset({"string", "null"})

    out = tmp_path / "baseline.json"
    baseline.save(out)
    loaded = SchemaBaseline.load(out)
    assert loaded == baseline


def test_infer_baseline_required_threshold() -> None:
    events = [
        {"event_id": "1", "amount": 10, "tag": "a"},
        {"event_id": "2", "amount": 20.5},
        {"event_id": "3", "amount": 30, "tag": "b"},
        {"event_id": "4", "amount": 40},
    ]
    baseline = infer_baseline(events, required_threshold=0.75)
    assert baseline.fields["event_id"].required is True
    assert baseline.fields["amount"].required is True
    assert baseline.fields["tag"].required is False
    assert baseline.fields["amount"].types == frozenset({"number"})


def test_check_schema_detects_missing_unexpected_and_type_flip() -> None:
    baseline = SchemaBaseline.from_dict(
        {
            "allow_extra_keys": False,
            "fields": {
                "event_id": {"types": ["string"], "required": True},
                "amount": {"types": ["number"], "required": True},
                "optional_note": {"types": ["string"], "required": False},
            },
        }
    )

    clean = {"event_id": "e1", "amount": 12.5}
    assert check_schema(clean, baseline, line_number=1) == []

    drifted = {"amount": True, "unexpected": "boom"}
    anomalies = check_schema(drifted, baseline, line_number=2)
    kinds = {a.kind for a in anomalies}
    assert kinds == {
        AnomalyKind.SCHEMA_MISSING_KEY,
        AnomalyKind.SCHEMA_UNEXPECTED_KEY,
        AnomalyKind.SCHEMA_TYPE_FLIP,
    }


def test_schema_baseline_rejects_invalid_types() -> None:
    with pytest.raises(ValueError, match="Unknown JSON type"):
        SchemaBaseline.from_dict({"amount": "decimal128"})
