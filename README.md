# jsonl-anomaly-guard

Streaming schema-drift, velocity-spike, duplicate-event, and numeric-outlier detector for JSONL event logs.

`jsonl-anomaly-guard` processes newline-delimited JSON streams in a single pass with bounded memory per field and entity. It uses Welford online mean/variance tracking, fixed-size rolling quartile windows, bounded LRU caches, and sliding event-time windows to catch data-quality regressions, replay loops, abusive bursts, and out-of-order records without external runtime dependencies.

## Architecture

```
JSONL Stream (file / stdin)
        |
        v
  [ Line Parser ] ------- malformed JSON / non-object -------> MALFORMED_JSON
        |
        v
  [ Schema Checker ] ---- unexpected key / missing key / ----> SCHEMA_*
        |                 type flip vs baseline (or warmup)
        v
  [ Timestamp Guard ] --- ts < max_ts - tolerance -----------> TIMESTAMP_BACKTRACK
        |
        v
  [ Idempotency Cache ] - bounded LRU (+ optional TTL) ------> DUPLICATE_ID
        |
        v
  [ Velocity Window ] --- per-entity rolling event count ----> VELOCITY_BURST
        |
        v
  [ Numeric Trackers ] -- Welford z-score + Rolling IQR -----> NUMERIC_*_OUTLIER
        |
        +--> Annotated JSONL Alerts (--alerts-out / --format jsonl)
        +--> Aggregate Summary Report (text / json)
```

### Bounded Memory Model

- **Schema tracking**: O(F) where F is the number of distinct top-level keys.
- **Numeric statistics**: O(1) per numeric field via Welford's online algorithm plus a bounded `deque(maxlen=iqr_window_size)` for rolling Tukey IQR fences.
- **Duplicate detection**: O(1) amortized lookups in an LRU `OrderedDict` capped at `dedup_window_size` entries with optional event-time TTL expiration.
- **Velocity tracking**: LRU map capped at `max_entities`, with per-entity timestamp coalescing capped to a constant bucket count per window.

## Installation

Requires Python 3.10+. Zero third-party runtime dependencies.

```bash
pip install git+https://github.com/amanhammadK/jsonl-anomaly-guard.git
```

For local development:

```bash
git clone https://github.com/amanhammadK/jsonl-anomaly-guard.git
cd jsonl-anomaly-guard
pip install -e ".[dev]"
```

## Quick Start

### 1. Infer a Schema Baseline from Clean Logs

```bash
jsonl-anomaly-guard learn clean_events.jsonl -o baseline.json
```

Sample `baseline.json`:

```json
{
  "allow_extra_keys": false,
  "fields": {
    "amount": {
      "types": ["number"],
      "required": true
    },
    "entity_id": {
      "types": ["string"],
      "required": true
    },
    "event_id": {
      "types": ["string"],
      "required": true
    },
    "timestamp": {
      "types": ["string"],
      "required": true
    }
  }
}
```

### 2. Scan a JSONL Stream and Write Annotated Alerts

```bash
jsonl-anomaly-guard scan events.jsonl \
  --baseline baseline.json \
  --alerts-out alerts.jsonl \
  --velocity-window 60 \
  --velocity-max 5 \
  --fail-on-anomaly
```

Sample terminal summary:

```text
jsonl-anomaly-guard Summary
===========================
Lines processed  : 150
Parsed events    : 149
Malformed lines  : 1
Anomalous events : 6
Total anomalies  : 7

Anomalies by Kind:
  duplicate_id            1
  malformed_json          1
  numeric_iqr_outlier     1
  numeric_zscore_outlier  1
  schema_type_flip        1
  timestamp_backtrack     1
  velocity_burst          1

Anomalies by Severity:
  critical  2
  high      3
  medium    2

Top Entities by Anomalies:
  acct_42  3
  acct_19  2
  acct_07  1

Numeric Field Statistics:
  amount: n=148 mean=49.8214 sd=8.1042 min=28.5 max=74.2 q1=44.1 med=49.9 q3=55.3
```

Sample record written to `alerts.jsonl`:

```json
{"event_id":"evt_104","entity_id":"acct_42","timestamp":"2026-06-15T10:05:12Z","amount":9850.0,"_line_number":104,"_anomalies":[{"kind":"numeric_zscore_outlier","severity":"critical","line_number":104,"message":"Z-score outlier on 'amount': value=9850.0 (z=1209.27, mean=49.8214, stddev=8.1042)","field":"amount","entity":"acct_42","value":9850.0,"details":{"zscore":1209.272011,"threshold":3.5,"mean":49.8214,"stddev":8.1042,"sample_count":103}}]}
```

### 3. Pipe Directly from stdin in JSONL Mode

```bash
cat events.jsonl | jsonl-anomaly-guard scan - --format jsonl --warmup-events 20
```

## CLI Reference

### Subcommands

| Subcommand | Description |
| --- | --- |
| `scan [INPUT]` | Stream a JSONL file or stdin (`-`) and detect anomalies. |
| `learn [INPUT]` | Infer a JSON schema baseline from a clean JSONL stream. |
| `version` | Print installed version and exit. |

### `scan` Flags

| Flag | Default | Description |
| --- | --- | --- |
| `--baseline PATH` | none | Schema baseline JSON file (if omitted, learns from `--warmup-events`). |
| `--alerts-out PATH` | none | File path to stream annotated JSONL alert records. |
| `--summary-out PATH` | none | File path to write the run summary (`.json` writes JSON, else text). |
| `--format {text,json,jsonl}` | `text` | Primary stdout output mode. |
| `--include-clean` | `false` | Include non-anomalous events in JSONL output with empty `_anomalies`. |
| `--timestamp-field NAME` | `timestamp` | Field containing ISO-8601 or Unix epoch timestamp (or `none`). |
| `--id-field NAME` | `event_id` | Field containing idempotency ID (or `none`). |
| `--entity-field NAME` | `entity_id` | Field identifying the entity for velocity checks (or `none`). |
| `--numeric-fields A,B` | auto | Comma-separated numeric fields to monitor (default: all top-level numeric fields). |
| `--outlier-method MODE` | `both` | Numeric outlier detector: `zscore`, `iqr`, `both`, or `none`. |
| `--zscore-threshold FLOAT` | `3.5` | Absolute z-score threshold for Welford outlier alerts. |
| `--iqr-multiplier FLOAT` | `1.5` | Tukey fence multiplier for rolling IQR outlier alerts. |
| `--min-samples INT` | `20` | Minimum observations per field before flagging numeric outliers. |
| `--iqr-window-size INT` | `256` | Fixed rolling window size per numeric field for IQR calculation. |
| `--warmup-events INT` | `10` | Initial events used to auto-infer schema baseline when `--baseline` is unset. |
| `--velocity-window FLOAT` | `60.0` | Rolling velocity window length in seconds. |
| `--velocity-max INT` | `10` | Maximum events allowed per entity within `--velocity-window`. |
| `--max-entities INT` | `50000` | Maximum entity entries retained in LRU trackers. |
| `--dedup-window INT` | `100000` | Maximum idempotency IDs retained in LRU deduplication cache. |
| `--dedup-ttl FLOAT` | none | Optional event-time TTL (seconds) after which an ID may reappear. |
| `--backtrack-tolerance FLOAT` | `0.0` | Allowed clock skew in seconds before flagging timestamp backtracks. |
| `--per-entity-backtrack` | `false` | Enforce monotonic timestamps per entity instead of globally. |
| `--update-stats-on-outlier` | `false` | Feed flagged outliers into online Welford and IQR statistics. |
| `--no-schema` / `--no-duplicates` / `--no-velocity` / `--no-backtracks` | `false` | Disable individual detectors. |
| `--fail-on-anomaly` | `false` | Exit with code `2` when one or more anomalies are detected. |
| `--quiet` | `false` | Suppress primary summary output on stdout. |

### Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | Scan completed (and zero anomalies if `--fail-on-anomaly` is set). |
| `1` | Invalid CLI arguments, bad configuration, or file I/O error. |
| `2` | One or more anomalies detected with `--fail-on-anomaly`. |

## Python API

```python
from jsonl_anomaly_guard import AnomalyGuard, GuardConfig, SchemaBaseline

baseline = SchemaBaseline.from_dict(
    {
        "event_id": "string",
        "entity_id": "string",
        "timestamp": "string",
        "amount": "number",
    }
)
config = GuardConfig(
    min_samples=15,
    zscore_threshold=3.0,
    velocity_window_seconds=30.0,
    velocity_max_events=5,
)
guard = AnomalyGuard(config=config, baseline=baseline)

for result in guard.stream_file("events.jsonl"):
    if result.is_anomalous:
        print(result.to_annotated_dict())

print(guard.summary().to_dict())
```

## Development

```bash
ruff format --check src tests
ruff check src tests
pytest -q
```

## License

MIT License. See [LICENSE](LICENSE).
