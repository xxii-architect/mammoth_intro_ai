# Telemetry dashboard guide

The telemetry dashboard summarizes explicitly recorded provider confidence,
contradiction counts, citation counts and latency. It is an operator signal,
not independent assessment of response correctness, verified provider health,
or a production release decision. A citation count is not evidence that a
claim is supported; an uncalibrated confidence value is not a probability of
correctness.

The [quickstart](TELEMETRY_QUICKSTART.md) shows how to inspect it. The
[implementation reference](TELEMETRY_IMPLEMENTATION.md) explains the
calculation and storage limits. The
[provenance contract](PROVENANCE_CONTRACT.md) describes the separate trust
validation surface.

## What is recorded

`src/mammoth_os/telemetry_engine.py` accepts a provider label, confidence
between 0 and 1, contradiction count, citation count and response latency.
The backend creates an in-memory engine with a 500-record buffer **per
process**. The `POST /api/telemetry/record` route records values explicitly;
the existence of the dashboard does not establish that all model responses
are recorded automatically.

Optional SQLite persistence exists when an engine is constructed with a
`db_path`; it is not enabled by the backend's default initialization. Current
window and trend queries read the in-memory buffer, not past SQLite rows.
Restarts and multiple workers therefore affect what a dashboard request sees.
The separate provenance-metrics endpoint uses a different store.

## API and dashboard

These endpoints require the backend admin gate:

| Endpoint | Purpose |
| --- | --- |
| `GET /api/telemetry/trust-metrics?hours=2` | In-memory window and provider aggregates |
| `GET /api/telemetry/release-readiness` | Heuristic score and factors for the last two hours |
| `POST /api/telemetry/record` | Explicitly submit a metric |
| `GET /api/telemetry/summary` | Metrics, trends and score for the dashboard |
| `GET /api/telemetry/provenance-metrics` | Separate provenance-validation records |

The Command Center Telemetry page polls the summary every five seconds. Its
gauge and trends describe the available recorded sample only; neither green
color nor `ready: true` establishes that a release is safe. Check the sample
count and its origin, and use actual CI, operational and human review evidence.
Access is enforced by the backend, not by whether a UI item is visible.

## Troubleshooting

- An empty dashboard can mean nothing was explicitly recorded, the process
  restarted, or another worker received the records.
- A 403 requires appropriate backend administrator access; do not disable
  authentication to bypass production access controls.
- Inspect backend and browser logs for errors; verify the specific worker and
  deployment before interpreting missing observations as provider failure.
