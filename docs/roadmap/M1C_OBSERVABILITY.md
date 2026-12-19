# M1C — OpenTelemetry across the stack

Status: planned, 0/18 complete. Added December 6, 2026 by user request.
Start after M1B; the reference/alarm work can proceed alongside it. Instrument
new services and frontend flows as they are added, and recheck coverage before
the hosted-demo/release gate. This adds 18 tasks to the execution checklist:
94/257 verified overall at planning time; it does not mark existing signals as
complete OpenTelemetry coverage.

## Required outcome

Every deployed service/container has appropriate metrics and logs. Owned backend
services have application/runtime metrics and tracing for request or meaningful
work boundaries. Browser applications trace user/API flows with context carried
into FastAPI and downstream work. Logs carry trace/span IDs where context exists.
Infrastructure containers use native signals, receivers or exporters rather than
requiring an SDK in every third-party image. An explicit coverage matrix records
signal support, collection method, dashboards and justified limitations for each
service, container, job and browser application.

Use OpenTelemetry instrumentation and a Collector-based pipeline, preserving
existing useful Prometheus/Grafana signals. Select signal storage/export targets
and rollout details in the implementation ADR; this roadmap does not mandate a
new vendor, broker, Kubernetes deployment or database schema.

## Coverage scope

| Component | Metrics | Traces | Logs |
|---|---|---|---|
| Go ingester | Runtime/process, input/output rates, queue, lag, batch/retry/failure/drain and rejected/lost signals | Work/batch spans or links when useful; sample high-volume ingestion | Structured operational/errors, with correlation when available |
| Go simulator / Python rollback | Runtime, frame/publish rates, pacing, control failures, recording I/O and disconnected publication | Run-control/API and meaningful publish/work spans, sampled | Run/control/lifecycle, broker/recording failures; distinguish audit and process time |
| Python FastAPI | Request rate, latency, errors, runtime/process and dependency signals | Inbound HTTP through database/outbound requests | Structured requests/errors and correlated operational logs |
| Alarm and maintenance workers | Work duration/rate/errors, scheduling lag, dependency/runtime signals | Meaningful evaluation/model jobs and dependency work | Structured job, lifecycle and error logs |
| Operator Console and retained Control Lab | Appropriate browser performance/error signals | Navigation/user actions and fetch/XHR → API flows | Appropriate browser errors/diagnostics, sampled and redacted |
| Frontend nginx | Requests, latency/status, process/container resources | Request correlation/proxy context where supported | Access/error logs with available request/trace correlation |
| Core NATS, Mosquitto (rollback), ClickHouse, PostgreSQL | Native/exporter health, workload, errors and resources | Trace client calls; server tracing only where supported and useful | Native operational/error logs, parsed consistently |
| Prometheus, Grafana and OTel Collector | Self-health, ingestion/export/scrape failures, resource and pipeline signals | Relevant HTTP/client work where supported; document exceptions | Native service/startup/error logs |
| Exporters, one-shot jobs and future containers | Inventory-appropriate health/work/resource signals | Meaningful owned work where applicable | Startup/completion/failure diagnostics |

## Acceptance gate

A representative browser → API → dependency operation is discoverable as a
connected trace and linked to its logs. Backend/infrastructure metrics and logs
are queryable for every inventory entry, with documented exceptions where a
signal is inapplicable. A cooling/control exercise exposes meaningful worker
signals. Collector/export failures are visible and bounded and do not make the
application unavailable. CI proves trace context, signal arrival and redaction;
overhead and cardinality limits are measured under a representative workload.

Observability uses wall-clock timestamps/durations; simulation time, run and
sample identity are separate attributes. Preserve product telemetry and event
contracts. Do not add trace/run/sample IDs, raw URLs or tag paths as unbounded
metric labels. Exclude secrets, credentials and sensitive payloads; restrict
browser export/context propagation to trusted origins and use an appropriate
server-side export boundary without browser-embedded backend credentials.

## Implementation checklist

- [ ] M1C-01 — Inventory every service/container/job/browser app and create a metrics/traces/logs coverage matrix with current gaps and justified exceptions
- [ ] M1C-02 — Record the OTel pipeline/backend ADR, preserving existing Prometheus/Grafana; define OTLP/export boundaries, retention, sampling, cardinality and overhead budgets
- [ ] M1C-03 — Define consistent service/version/environment/instance/container resource attributes and wall-time versus simulation-time conventions
- [ ] M1C-04 — Add shared Go instrumentation for ingester and simulator: runtime/application metrics, meaningful spans and trace-correlated structured logs
- [ ] M1C-05 — Instrument FastAPI inbound requests, database/outbound calls, runtime/request metrics and correlated request/error logs
- [ ] M1C-06 — Instrument Python rollback workers, alarm evaluation and maintenance jobs with work/runtime metrics, appropriate spans and structured logs
- [ ] M1C-07 — Instrument Operator Console and retained Control Lab browser flows, API calls, performance/errors and appropriate redacted diagnostics
- [ ] M1C-08 — Verify trusted-origin browser/API/downstream trace-context propagation, CORS handling and supported asynchronous links without breaking MQTT/event contracts
- [ ] M1C-09 — Collect infrastructure/container metrics for nginx, Core NATS, Mosquitto (rollback), ClickHouse, PostgreSQL, Prometheus, Grafana, Collector, exporters and one-shot jobs
- [ ] M1C-10 — Collect application/container stdout/stderr and native infrastructure logs; normalize severity/resources and preserve available trace/span correlation
- [ ] M1C-11 — Add Collector Compose configuration, health/self-observability, bounded queues/retries/memory and visible export/drop/backpressure signals
- [ ] M1C-12 — Build dashboards linking service health, traffic/errors/latency, worker queues/lag, resources, traces and logs
- [ ] M1C-13 — Add actionable alerts for service/pipeline failures, missing telemetry and sustained error/latency/resource conditions with runbook links
- [ ] M1C-14 — Add an end-to-end browser → API → dependency trace/log/metric acceptance fixture plus a cooling/worker observability exercise
- [ ] M1C-15 — Test Collector/backend unavailability, reconnect, bounded buffering/drain and visible loss without breaking product availability
- [ ] M1C-16 — Measure instrumentation overhead and high-volume sampling/cardinality under the M1 workload; tune and record results
- [ ] M1C-17 — Add bounded CI signal-arrival/context/redaction checks and useful diagnostics; verify secrets/payloads and untrusted origins are excluded
- [ ] M1C-18 — Publish coverage evidence and operations/rollout/rollback instructions; require coverage for new services and revalidate the matrix at M4 release
