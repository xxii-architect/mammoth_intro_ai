# Telemetry quickstart

1. Start the backend and Command Center using
   [runtime operations](docs/shared_runtime_operations.md#local-startup).
2. Sign in with an account authorized for the backend admin endpoints and open
   **Telemetry**. The page reads `/api/telemetry/summary`.
3. Check `record_count` and where the measurements came from before interpreting
   the score. It is a heuristic, not a release certification.

For an isolated local example, this creates its own in-memory engine; it does
**not** add records to the running server:

```python
from mammoth_os.telemetry_engine import TelemetryEngine

engine = TelemetryEngine()
engine.record_response(
    provider="example-provider",
    confidence=0.87,
    contradiction_count=0,
    citation_count=3,
    response_latency_ms=245,
)
print(engine.get_summary())
```

Server recording requires an authorized `POST /api/telemetry/record` with the
same fields. Do not treat example values or default confidence as real
measurements. See the [guide](TELEMETRY_GUIDE.md) for access and storage limits.
