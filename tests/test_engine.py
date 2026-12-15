"""Integration tests for the streaming AnomalyGuard engine."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from jsonl_anomaly_guard import (
    AnomalyGuard,
    AnomalyKind,
    GuardConfig,
    SchemaBaseline,
)


def _make_event(
    idx: int,
    *,
    entity: str = "acct_1",
    ts: float | str = 1_750_000_000.0,
    amount: float | str | bool = 50.0,
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    event: dict[str, object] = {
        "event_id": f"evt_{idx}",
        "entity_id": entity,
        "timestamp": ts,
        "amount": amount,
    }
    if extra:
        event.update(extra)
    return event


def test_engine_detects_numeric_zscore_and_iqr_outliers() -> None:
    config = GuardConfig(
        min_samples=20,
        warmup_events=0,
        zscore_threshold=3.0,
        iqr_multiplier=1.5,
        outlier_method="both",
        velocity_max_events=100,
    )
    guard = AnomalyGuard(config=config)

    # Feed 25 well-behaved values around 50 +/- 2
    values = [48.0, 49.0, 50.0, 51.0, 52.0] * 5
    for idx, val in enumerate(values, start=1):
        res = guard.process_event(_make_event(idx, ts=1_750_000_000.0 + idx * 10, amount=val))
        assert not res.is_anomalous

    # Feed extreme outlier
    outlier_res = guard.process_event(_make_event(26, ts=1_750_000_300.0, amount=500.0))
    kinds = {a.kind for a in outlier_res.anomalies}
    assert AnomalyKind.NUMERIC_ZSCORE_OUTLIER in kinds
    assert AnomalyKind.NUMERIC_IQR_OUTLIER in kinds

    # Because update_stats_on_outlier=False, a subsequent normal event is still clean
    # and a second extreme outlier is still caught without mean/variance poisoning.
    normal_res = guard.process_event(_make_event(27, ts=1_750_000_310.0, amount=50.5))
    assert not normal_res.is_anomalous

    second_outlier = guard.process_event(_make_event(28, ts=1_750_000_320.0, amount=520.0))
    assert AnomalyKind.NUMERIC_ZSCORE_OUTLIER in {a.kind for a in second_outlier.anomalies}


def test_engine_outlier_method_modes() -> None:
    for method, expected_kind in (
        ("zscore", AnomalyKind.NUMERIC_ZSCORE_OUTLIER),
        ("iqr", AnomalyKind.NUMERIC_IQR_OUTLIER),
    ):
        guard = AnomalyGuard(
            config=GuardConfig(
                min_samples=10,
                warmup_events=0,
                outlier_method=method,
                velocity_max_events=100,
            )
        )
        for i in range(12):
            guard.process_event(_make_event(i, ts=1000.0 + i * 10, amount=10.0 + (i % 3)))
        res = guard.process_event(_make_event(99, ts=2000.0, amount=999.0))
        assert [a.kind for a in res.anomalies] == [expected_kind]


def test_engine_detects_duplicates_and_respects_ttl() -> None:
    guard = AnomalyGuard(
        config=GuardConfig(
            warmup_events=0,
            dedup_ttl_seconds=30.0,
            velocity_max_events=100,
        )
    )
    first = guard.process_event(_make_event(1, ts=100.0))
    assert not first.is_anomalous

    dup = guard.process_event(_make_event(1, ts=110.0))
    assert [a.kind for a in dup.anomalies] == [AnomalyKind.DUPLICATE_ID]
    assert dup.anomalies[0].details["first_seen_line"] == 1

    # After TTL (30s) has elapsed, same ID is accepted again.
    expired = guard.process_event(_make_event(1, ts=145.0))
    assert not expired.is_anomalous


def test_engine_detects_velocity_burst_and_recovers() -> None:
    guard = AnomalyGuard(
        config=GuardConfig(
            warmup_events=0,
            velocity_window_seconds=10.0,
            velocity_max_events=3,
        )
    )
    for i in range(3):
        res = guard.process_event(_make_event(i, entity="hot_acct", ts=1000.0 + i))
        assert not res.is_anomalous

    burst = guard.process_event(_make_event(4, entity="hot_acct", ts=1004.0))
    assert [a.kind for a in burst.anomalies] == [AnomalyKind.VELOCITY_BURST]
    assert burst.anomalies[0].details["window_count"] == 4

    # Other entity is unaffected
    other = guard.process_event(_make_event(5, entity="cold_acct", ts=1004.5))
    assert not other.is_anomalous

    # After rolling window advances past earlier events, hot_acct recovers
    recovered = guard.process_event(_make_event(6, entity="hot_acct", ts=1020.0))
    assert not recovered.is_anomalous


def test_engine_detects_timestamp_backtrack_global_and_per_entity() -> None:
    global_guard = AnomalyGuard(
        config=GuardConfig(
            warmup_events=0,
            backtrack_tolerance_seconds=2.0,
            per_entity_backtrack=False,
        )
    )
    assert not global_guard.process_event(_make_event(1, entity="a", ts=100.0)).is_anomalous
    # Within 2s tolerance
    assert not global_guard.process_event(_make_event(2, entity="b", ts=98.5)).is_anomalous
    # Exceeds 2s tolerance
    bt = global_guard.process_event(_make_event(3, entity="b", ts=95.0))
    assert [a.kind for a in bt.anomalies] == [AnomalyKind.TIMESTAMP_BACKTRACK]

    per_entity_guard = AnomalyGuard(
        config=GuardConfig(
            warmup_events=0,
            per_entity_backtrack=True,
        )
    )
    assert not per_entity_guard.process_event(_make_event(1, entity="a", ts=100.0)).is_anomalous
    # Entity 'b' starts earlier than 'a', allowed in per-entity mode
    assert not per_entity_guard.process_event(_make_event(2, entity="b", ts=50.0)).is_anomalous
    # Entity 'a' moves backward
    bt_a = per_entity_guard.process_event(_make_event(3, entity="a", ts=90.0))
    assert [a.kind for a in bt_a.anomalies] == [AnomalyKind.TIMESTAMP_BACKTRACK]


def test_engine_schema_auto_warmup_then_drift_detection() -> None:
    guard = AnomalyGuard(config=GuardConfig(warmup_events=3, velocity_max_events=100))
    for i in range(1, 4):
        res = guard.process_event(_make_event(i, ts=1000.0 + i * 10, amount=10.0 + i))
        assert not res.is_anomalous

    assert guard.baseline is not None
    # Now send an event with a type flip and an unexpected key
    drifted = guard.process_event(
        _make_event(4, ts=1040.0, amount="fifty", extra={"debug_flag": True})
    )
    kinds = {a.kind for a in drifted.anomalies}
    assert kinds == {AnomalyKind.SCHEMA_TYPE_FLIP, AnomalyKind.SCHEMA_UNEXPECTED_KEY}


def test_engine_handles_malformed_json_non_objects_and_blank_lines(tmp_path: Path) -> None:
    log_path = tmp_path / "mixed.jsonl"
    log_path.write_text(
        "\n".join(
            [
                "",
                json.dumps(_make_event(1, ts=100.0)),
                "{broken json",
                "[1, 2, 3]",
                "   ",
                json.dumps(_make_event(2, ts=110.0)),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    guard = AnomalyGuard(config=GuardConfig(warmup_events=0))
    results = list(guard.stream_file(log_path))
    assert len(results) == 4
    assert results[0].line_number == 2
    assert not results[0].is_anomalous
    assert results[1].line_number == 3
    assert results[1].anomalies[0].kind == AnomalyKind.MALFORMED_JSON
    assert results[1].to_annotated_dict()["_raw_line"] == "{broken json"
    assert results[2].line_number == 4
    assert results[2].anomalies[0].kind == AnomalyKind.MALFORMED_JSON
    assert results[3].line_number == 6

    summary = guard.summary()
    assert summary.total_lines == 4
    assert summary.parsed_events == 2
    assert summary.malformed_lines == 2
    assert summary.counts_by_kind["malformed_json"] == 2


def test_engine_explicit_baseline_and_summary_metrics() -> None:
    baseline = SchemaBaseline.from_dict(
        {
            "event_id": "string",
            "entity_id": "string",
            "timestamp": "number",
            "amount": "number",
        }
    )
    guard = AnomalyGuard(
        config=GuardConfig(velocity_window_seconds=10.0, velocity_max_events=2),
        baseline=baseline,
    )
    guard.process_event(_make_event(1, entity="e1", ts=100.0, amount=10.0))
    guard.process_event(_make_event(2, entity="e1", ts=101.0, amount=11.0))
    # Triggers duplicate + velocity burst + timestamp backtrack + unexpected key
    res = guard.process_event(_make_event(1, entity="e1", ts=99.0, amount=12.0, extra={"rogue": 1}))
    kinds = {a.kind for a in res.anomalies}
    assert kinds == {
        AnomalyKind.DUPLICATE_ID,
        AnomalyKind.VELOCITY_BURST,
        AnomalyKind.TIMESTAMP_BACKTRACK,
        AnomalyKind.SCHEMA_UNEXPECTED_KEY,
    }
    summary = guard.summary()
    assert summary.anomalous_events == 1
    assert summary.total_anomalies == 4
    assert summary.top_entities_by_anomalies == [{"entity": "e1", "anomaly_count": 4}]


def test_guard_config_validation() -> None:
    with pytest.raises(ValueError, match="outlier_method"):
        AnomalyGuard(config=GuardConfig(outlier_method="mad"))
    with pytest.raises(ValueError, match="zscore_threshold"):
        AnomalyGuard(config=GuardConfig(zscore_threshold=0))
    with pytest.raises(ValueError, match="min_samples"):
        AnomalyGuard(config=GuardConfig(min_samples=1))
    with pytest.raises(ValueError, match="velocity_max_events"):
        AnomalyGuard(config=GuardConfig(velocity_max_events=0))
    with pytest.raises(ValueError, match="backtrack_tolerance_seconds"):
        AnomalyGuard(config=GuardConfig(backtrack_tolerance_seconds=-0.5))
