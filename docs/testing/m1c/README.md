# M1C initial coverage and Collector metrics proof

The [coverage matrix](coverage.csv) is the M1B deployment inventory, not a
claim that all signals are present. Its Compose rows include the optional
Go shadow ingester and Collector. Rollbacks reuse the `ingest` and `simulator`
service IDs; review their alternate signals in those rows. There are no
separate runtime exporter or one-shot containers in these Compose files.
ClickHouse/PostgreSQL initialization scripts run inside their database
containers; GitHub CI smoke jobs are test-only, not deployed services.
Keep the matrix until the [M1C gate](../../roadmap/M1C_OBSERVABILITY.md) passes.

## Try the isolated metrics bridge

From the repository root:

```sh
docker compose --env-file deploy/compose/.env.example \
  -f deploy/compose/docker-compose.yml -f deploy/compose/observability.override.yml \
  --profile observability up -d --no-deps otel-collector
```

When running with the full opt-in stack, services on the Compose network can
reach HTTP OTLP at `otel-collector:4318`; metric exposition is on 9464 and
Collector self-metrics on 8888. Do not publish these endpoints or send browser
traffic directly to them. Existing Prometheus scrape targets are untouched.
CI starts the single Collector in isolation, sends a synthetic gauge, and
checks the exported value and receiver metrics. It also detects drift in
deployed service or browser-app coverage. The trace receiver is acceptance-only; there is no trace retention. Log pipelines,
other SDKs, the connected browser/DB flow and production bounds remain open.

See [ADR 0003](../../adr/0003-observability-pipeline.md) for scope and rollback.


## Opt-in FastAPI tracing

Use the same base Compose and observability override above and add
`-f deploy/compose/api-tracing.override.yml`. With `--profile observability`,
the API installs the optional tracing extra and exports to the private
Collector. The base API image and default Compose remain unchanged. To
disable tracing, start the API with base Compose, without the tracing override.

The API emits only the method, templated route, and status. It does not attach
URLs, IDs from route parameters, request/response data, headers, exception
messages, or untrusted parent contexts. This is a policy for emitted spans,
not a redaction pass for existing API access logs. Export is queued with a
256-span limit, bounded batches, and one-second HTTP timeout. The default
sample rate is 5%; use `DC_TRACE_SAMPLE_RATE=1` only for the controlled smoke.
No trace backend is selected yet: the Collector counts accepted spans and
discards them. This proves the API-to-Collector hop, not browser-to-DB tracing.

CI decodes synthetic OTLP payloads to check the allowlist and fires a real
`GET /health` at the project entry point to prove delivery. Run offline
redaction and exporter-independence tests with:

```sh
uv sync --locked --package dc-digital-twin --extra tracing
uv run --no-sync --package dc-digital-twin pytest scripts/m1c/test_api_tracing.py
```
