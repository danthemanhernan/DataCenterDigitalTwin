# Existing Compose service inventory

Source: `deploy/compose/docker-compose.yml` at main `de19073`, resolved using
`.env.example`. [Machine-readable inventory](../testing/m0/evidence/compose-inventory.json)
contains commands, exact dependencies, health probes and exposed port bindings.

| Service | Role / command | Dependencies | Configured health probe | Default exposed host ports |
|---|---|---|---|---|
| mqtt | Mosquitto | none | none in Compose | 1883 |
| clickhouse | sampled telemetry and legacy alerts | none | HTTP /ping via wget | 8123, 9000 |
| postgres | operational event store | none | pg_isready | 5432 |
| api | uvicorn app.api:app | healthy ClickHouse/Postgres; started MQTT | HTTP /health | 8000 |
| frontend | React build served by nginx | API, Grafana started | none in Compose (image may provide one) | 5173 |
| ingest | python -m app.ingest | API started; healthy ClickHouse; MQTT started | none | none |
| simulator | python -m app.simulator | API and MQTT started | none | none |
| alerting | python -m app.alerting | API started; healthy ClickHouse | none | none |
| maintenance-model | python -m app.maintenance_model | healthy ClickHouse and Postgres | none | none |
| prometheus | Prometheus with mounted config | API started | none | 9090 |
| grafana | engineering diagnostics | ClickHouse, Prometheus started | none | 3000 |

Default container names are fixed `mini-dc-*`; project name is
`mini-dc-digital-twin`. API and maintenance share the same Python build/image tag;
ingest/simulator/alerting consume that image. Runtime volumes are clickhouse_data,
postgres_data, grafana_data and simulator_runtime. The API and simulator share
the control volume; initialization SQL and monitoring configuration are bind mounts.

The M0 harness resolves this existing config, substitutes unique project/container
and local build-image names, **explicitly namespaces all named volumes and
networks**, binds ephemeral host ports to loopback, and mounts read-only test
files in API. It builds the shared image once before `up --no-build` to avoid
concurrent exporter collisions. It does not edit deployment commands, runtime
worker language, health checks, schema or simulation settings.

A container reported `running` without a health probe is not a proven healthy
application. The capture separately exercises API and MQTT/storage paths.
See the [execution report](../testing/m0/REPORT.md) for observed health, initial
failures and the corrected isolation bug.
