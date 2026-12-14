# Telemetry implementation reference

The canonical usage and limits are in the [telemetry guide](TELEMETRY_GUIDE.md).
This file retains the engineering details previously repeated across the
implementation and completion summaries.

## Components and data flow

- `src/mammoth_os/telemetry_engine.py`: `TelemetryRecord` and `TelemetryEngine`,
  protected by an `RLock`, with a bounded in-memory deque and optional SQLite
  inserts into `trust_telemetry`.
- `api_server.py`: initializes the default engine with `db_path=None`.
- `server_routes/runtime_routes.py`: admin-gated record, window, readiness,
  summary and separate provenance-metrics endpoints.
- `ui/mad-architecht-command-center/src/pages/TelemetryPage.jsx`: polls the
  summary and displays a gauge, factors, trends and provider breakdown.

SQLite insert/initialization failures currently produce warnings. The
aggregation methods use only the current process's buffer, even if persistence
was configured. A standalone engine is not the server's engine.

## Scoring and trends

The two-hour score starts at 100 and subtracts:

| Factor | Failure condition | Deduction |
| --- | --- | --- |
| Average recorded confidence | Below 0.72 | 30 |
| Contradiction count per response | At least 0.08 | 25 |
| Average citations per response | Below 2.5 | 25 |
| Provider heuristic | Any recorded provider averages below 0.5 confidence | 20 |

`ready` is `true` for a score of at least 70. This is a fixed heuristic:
provider health here means only the recorded-confidence comparison, not a live
health check; contradiction count per response is not necessarily a percentage
of independently checked disagreements. The score does not verify claims or
certify a release. With no records, some factors still pass their thresholds,
so always inspect `record_count`.

Trends group in-memory records into 15-minute buckets by default and calculate
a normalized linear-regression slope across bucket averages. A direction is a
description of recorded values, not proof of improvement or degradation.
The dashboard's color coding should not be read as a calibrated quality score.

## Related checks

The release workflows and actual deployment controls are separate from this
dashboard; see [runtime operations](docs/shared_runtime_operations.md) and
[engineering validation](docs/engineering/validation.md). Historical
completion claims are not current production acceptance evidence; see
[telemetry completion note](TELEMETRY_COMPLETE.md).
