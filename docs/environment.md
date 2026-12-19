# Environment Variables

The main local stack environment file is `deploy/compose/.env`. Start from `deploy/compose/.env.example` or `examples/local-stack/lab-demo.env.example`.

Frontend-only development can also use `apps/operator-console/.env`, starting from `apps/operator-console/.env.example`.

## Telemetry Transport And Simulator

| Variable | Default | Used by | Purpose |
| --- | --- | --- | --- |
| `NATS_URL` | `nats://nats:4222` in Compose | Go simulator, Go ingest | Core NATS connection URL. Blank on the simulator selects MQTT or offline mode using its broker setting. |
| `INGEST_PROTOCOL` | `nats` in Compose | Go ingest | Selects `nats`, `mqtt` or `replay`. |
| `MQTT_HOST` | `localhost` locally, `mqtt` in Compose app containers | simulator, ingest, API env anchor | MQTT broker hostname. |
| `MQTT_PORT` | `1883` | simulator, ingest, Compose port mapping | MQTT broker port. |
| `MQTT_TOPIC_ROOT` | `dc/telemetry` | simulator, ingest | Canonical slash-delimited route prefix. NATS maps slashes to dots for broker subjects. |
| `SIM_INTERVAL_SECONDS` | `0.1` in code, `2.0` in env example | Python simulator rollback | Legacy wall-clock publish delay. |
| `SIM_STEP` | `100ms` | Go simulator | Fixed process-time step. |
| `SIM_SEED` | `1` | Go simulator | Versioned SplitMix64 seed. |
| `SIM_SPEED` | `1` | Go simulator | Wall pacing multiplier; keep 1 for legacy wall-clock alarm queries. |
| `SIMULATOR_RUNTIME_DIR` | `/recordings` in Compose | Go/Python simulators | Shared producer lock; Go recordings live under runs/run_id. |
| `SIMULATOR_LISTEN` | `127.0.0.1:8092` CLI, `0.0.0.0:8092` internal Compose | Go simulator | Run-control HTTP; no Compose host port published. |
| `SIMULATOR_CONTROL_PATH` | `/runtime/simulator-control.json` in Compose | API, simulator | Shared scenario-control file path. |

## Ingest

| Variable | Default | Used by | Purpose |
| --- | --- | --- | --- |
| `INGEST_BATCH_SIZE` | `1000` | ingest | Number of telemetry rows to buffer before writing to ClickHouse. |
| `INGEST_FLUSH_SECONDS` | `0.2` | ingest | Maximum time to hold buffered telemetry before flushing. |

Go is the deployment default. Existing `.env` overrides still take precedence.
The Python rollback uses PYTHON_INGEST_BATCH_SIZE (100) and
PYTHON_INGEST_FLUSH_SECONDS (5.0), independently of the Go tuning.
INGEST_QUEUE_SIZE (1000), INGEST_RETRY_INITIAL_SECONDS (1),
INGEST_RETRY_MAX_SECONDS (30), INGEST_RETRY_MAX_ATTEMPTS (0 = until cancellation),
and CLICKHOUSE_ASYNC_INSERT (true) are passed to Go. Its internal metrics listener
is :8091 and Prometheus scrapes ingest:8091; no host port is published.

## ClickHouse

| Variable | Default | Used by | Purpose |
| --- | --- | --- | --- |
| `CLICKHOUSE_HOST` | `localhost` locally, `clickhouse` in Compose app containers | API, ingest, alerting, maintenance model, ClickHouse container env | ClickHouse hostname. |
| `CLICKHOUSE_PORT` | `8123` | API, ingest, alerting, maintenance model, Compose port mapping | ClickHouse HTTP port. |
| `CLICKHOUSE_USER` | `default` | API, ingest, alerting, maintenance model, ClickHouse container env | ClickHouse username. |
| `CLICKHOUSE_PASSWORD` | `password` in examples | API, ingest, alerting, maintenance model, ClickHouse container env | ClickHouse password for local stack. |
| `CLICKHOUSE_DATABASE` | `dc_twin` | API, ingest, alerting, maintenance model, ClickHouse container env | Database name created by the init SQL. |

## Event Store

| Variable | Default | Used by | Purpose |
| --- | --- | --- | --- |
| `EVENT_STORE_ENABLED` | `true` in Compose, `false` for direct Python imports | API and workers | Enables PostgreSQL-backed domain-event writes. |
| `EVENT_STORE_HOST` | `postgres` in Compose | API and workers | PostgreSQL event-store hostname. |
| `EVENT_STORE_PORT` | `5432` | API and workers, Compose port mapping | PostgreSQL event-store port. |
| `EVENT_STORE_USER` | `dc_twin` | PostgreSQL container, API and workers | Event-store database user. |
| `EVENT_STORE_PASSWORD` | `events_password` in examples | PostgreSQL container, API and workers | Local event-store database password. |
| `EVENT_STORE_DATABASE` | `dc_twin_events` | PostgreSQL container, API and workers | Database containing the append-only `event_store.events` table. |

## API And Frontend

| Variable | Default | Used by | Purpose |
| --- | --- | --- | --- |
| `API_HOST` | `0.0.0.0` | local env convention | Host binding for API runs outside Compose. |
| `API_PORT` | `8000` | Compose port mapping | Host port for FastAPI. |
| `FRONTEND_PORT` | `5173` | Compose port mapping | Host port for the nginx-served operator console. |
| `SITE_NAME` | `DC-SJC-LAB` | telemetry normalization | Site label attached to telemetry rows. |
| `FRONTEND_ORIGINS` | local Vite/nginx origins | FastAPI CORS | Allowed browser origins for API calls. |
| `VITE_API_BASE_URL` | `http://localhost:8000` | frontend build | API URL embedded into the Vite build. |
| `VITE_GRAFANA_BASE_URL` | `http://localhost:3000` | frontend build | Grafana URL embedded into the Vite build. |

Vite embeds `VITE_*` values at build time. Rebuild the frontend image after changing them:

```bash
docker compose -f deploy/compose/docker-compose.yml --env-file deploy/compose/.env up -d --build frontend
```

## Alerting

| Variable | Default | Used by | Purpose |
| --- | --- | --- | --- |
| `ALERT_INTERVAL_SECONDS` | `30` | alerting | Delay between alert evaluation cycles. |

Alert rule thresholds are source-controlled in `apps/api/app/config/alarm_rules.json`.

## Maintenance Model

| Variable | Default | Used by | Purpose |
| --- | --- | --- | --- |
| `MAINTENANCE_MODEL_INTERVAL_SECONDS` | `300` | maintenance-model | Delay between maintenance scoring cycles. |
| `MAINTENANCE_MODEL_LOOKBACK_HOURS` | `24` | maintenance-model | Telemetry history window for model input. |
| `MAINTENANCE_MODEL_WINDOW_MINUTES` | `30` | maintenance-model | Recent scoring window. |
| `MAINTENANCE_MODEL_ROW_LIMIT` | `100000` | maintenance-model | Maximum telemetry rows to fetch per cycle. |

## Grafana

| Variable | Default | Used by | Purpose |
| --- | --- | --- | --- |
| `GRAFANA_ADMIN_USER` | `admin` | Grafana container | Local admin username. |
| `GRAFANA_ADMIN_PASSWORD` | `admin` | Grafana container | Local admin password. |

Grafana also enables anonymous viewer access in Compose so the operator console can embed dashboard panels.

## Source-Control Policy

- Commit `.env.example` files.
- Do not commit real `.env` files.
- Do not put production secrets in examples.
- Keep local-only values in `deploy/compose/.env` or `apps/operator-console/.env`.
