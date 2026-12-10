# ADR 0003: Stage OpenTelemetry without changing the telemetry path

**Status:** Proposed for M1C. The opt-in metrics proof below does not enable stack
instrumentation or satisfy the M1C acceptance gate.

## Decision

- Preserve existing Prometheus targets and Grafana dashboards. Send new,
  low-cardinality application metrics over internal OTLP HTTP to an optional
  Collector. Promote its Prometheus scrape target separately after vetting
  dashboard compatibility; do not emit equivalent old/new metric names twice.
- The opt-in Collector accepts **metrics only**. It exposes a health endpoint,
  a separate self-metrics endpoint, and a Prometheus endpoint. No host ports,
  public receivers, external exports, or application dependencies are added.
  Adding traces and logs requires choosing local backends and validating policy
  before enabling those pipelines. The current in-memory Prometheus exporter
  is not durable storage.
- Bound this development profile to 192 MiB container memory, 100 MiB Go
  soft target, 128 MiB receiver limiter with a 32 MiB spike allowance, 1 MiB
  request bodies and 512-point batches. These are starting limits, not measured
  service guarantees. Unavailable Collector must never stall product traffic:
  use SDK-side queues and finite timeouts in future SDK work. Do not buffer
  operational product telemetry alongside diagnostic data.
- Use `service.name` (stable role), `service.version` (build), and
  `deployment.environment.name`. Use `service.instance.id` for replicas where
  needed, but do not turn it into a metric dimension by default. Wall time is
  the clock for traces/logs; simulation process time and run identity can appear
  in approved diagnostic spans or logs, never as metric label dimensions.
- Future browser telemetry reaches a trusted, same-origin ingress, never raw
  OTLP with backend credentials. Strip or drop credential fields, raw query
  strings, raw telemetry payloads, user notes and sensitive headers. Allowlist
  metric attributes. Do not add automatic tail sampling/queues or publish
  retention claims before a backend and operating budget are reviewed.
- Initial review targets for the later workload test: under 5% p95 application
  latency overhead and no throughput regression beyond 5% at unchanged workload.
  Start trace sampling at no more than 5% in synthetic load tests, with 100%
  retained only for controlled acceptance runs, and measure the result. Define
  retention and budget after measuring signal volume; no backend retention is
  configured by this slice.

## Rollback

Stop the optional Collector. Base Compose, existing Prometheus scrapes and
Grafana are unchanged; their services have no dependency on the Collector.
