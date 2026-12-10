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
deployed service or browser-app coverage. Trace and log pipelines, SDKs, full
end-to-end flow and production bounds are not implemented in this slice.

See [ADR 0003](../../adr/0003-observability-pipeline.md) for scope and rollback.
