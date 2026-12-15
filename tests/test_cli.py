"""CLI end-to-end tests for jsonl-anomaly-guard."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from jsonl_anomaly_guard.cli import EXIT_ANOMALIES, EXIT_ERROR, EXIT_OK, main


def _write_sample_jsonl(path: Path, events: list[dict[str, object] | str]) -> None:
    lines = [item if isinstance(item, str) else json.dumps(item) for item in events]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["version"])
    assert rc == EXIT_OK
    captured = capsys.readouterr()
    assert "jsonl-anomaly-guard 0.1.0" in captured.out


def test_cli_learn_and_scan_with_outputs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clean_file = tmp_path / "clean.jsonl"
    baseline_file = tmp_path / "baseline.json"
    scan_file = tmp_path / "scan.jsonl"
    alerts_file = tmp_path / "alerts.jsonl"
    summary_file = tmp_path / "summary.json"

    clean_events = [
        {
            "event_id": f"c_{i}",
            "entity_id": "acct_1",
            "timestamp": f"2026-06-15T10:00:{i:02d}Z",
            "amount": 50.0 + (i % 5),
        }
        for i in range(1, 26)
    ]
    _write_sample_jsonl(clean_file, clean_events)

    assert main(["learn", str(clean_file), "-o", str(baseline_file)]) == EXIT_OK
    baseline_data = json.loads(baseline_file.read_text(encoding="utf-8"))
    assert set(baseline_data["fields"].keys()) == {"event_id", "entity_id", "timestamp", "amount"}

    scan_events: list[dict[str, object] | str] = list(clean_events)
    scan_events.append(
        {
            "event_id": "c_25",  # duplicate
            "entity_id": "acct_1",
            "timestamp": "2026-06-15T10:00:26Z",
            "amount": 9000.0,  # outlier
            "extra_key": "drift",  # schema drift
        }
    )
    _write_sample_jsonl(scan_file, scan_events)

    rc = main(
        [
            "scan",
            str(scan_file),
            "--baseline",
            str(baseline_file),
            "--alerts-out",
            str(alerts_file),
            "--summary-out",
            str(summary_file),
            "--velocity-max",
            "100",
            "--min-samples",
            "20",
            "--fail-on-anomaly",
        ]
    )
    assert rc == EXIT_ANOMALIES

    out = capsys.readouterr().out
    assert "jsonl-anomaly-guard Summary" in out
    assert "Anomalous events : 1" in out

    alert_lines = alerts_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(alert_lines) == 1
    alert_obj = json.loads(alert_lines[0])
    kinds = {a["kind"] for a in alert_obj["_anomalies"]}
    assert {
        "duplicate_id",
        "numeric_zscore_outlier",
        "numeric_iqr_outlier",
        "schema_unexpected_key",
    }.issubset(kinds)

    summary_obj = json.loads(summary_file.read_text(encoding="utf-8"))
    assert summary_obj["anomalous_events"] == 1
    assert summary_obj["counts_by_kind"]["duplicate_id"] == 1


def test_cli_scan_json_format_and_clean_exit(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    log_file = tmp_path / "ok.jsonl"
    _write_sample_jsonl(
        log_file,
        [
            {"event_id": f"e{i}", "entity_id": "u1", "timestamp": 1000 + i * 10, "amount": 10.0}
            for i in range(5)
        ],
    )
    rc = main(
        [
            "scan",
            str(log_file),
            "--format",
            "json",
            "--warmup-events",
            "2",
            "--fail-on-anomaly",
        ]
    )
    assert rc == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_lines"] == 5
    assert payload["total_anomalies"] == 0


def test_cli_scan_stdin_jsonl_include_clean(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    stdin_payload = "\n".join(
        [
            json.dumps({"event_id": "1", "entity_id": "u1", "timestamp": 100, "amount": 5}),
            json.dumps({"event_id": "1", "entity_id": "u1", "timestamp": 101, "amount": 5}),
        ]
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload + "\n"))

    rc = main(["scan", "-", "--format", "jsonl", "--include-clean", "--warmup-events", "0"])
    assert rc == EXIT_OK
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    second = json.loads(lines[1])
    assert first["_anomalies"] == []
    assert second["_anomalies"][0]["kind"] == "duplicate_id"


def test_cli_error_codes_for_missing_file_and_invalid_config(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc_missing = main(["scan", "does_not_exist_12345.jsonl"])
    assert rc_missing == EXIT_ERROR
    assert "error:" in capsys.readouterr().err

    rc_bad_cfg = main(["scan", "-", "--zscore-threshold", "-1"])
    assert rc_bad_cfg == EXIT_ERROR
    assert "error:" in capsys.readouterr().err
