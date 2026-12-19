# Architecture Overview

DataCenterDigitalTwin models a small 2N data center supervisory-control environment. It is intentionally compact, but the service boundaries mirror a production monitoring stack: telemetry generation, message transport, ingestion, storage, API access, alerting, dashboards, and an operator console.

Start with the [editable draw.io diagram](diagrams/container-architecture.drawio),
the default architecture diagram for this repository.

The collector target and staged migration rationale are recorded in [ADR 0001](adr/0001-go-telemetry-collector.md), with a [testing summary](testing/collector-migration-2026-12-06.md). Go is now the default deployment collector, with an explicit Python rollback override.

## Container map

Use the topology below to see where each service fits, the sequence diagram to
follow one request, or the [browser map](architecture-map.html) for a visual tour.
The [service inventory](#runtime-services) doubles as a port and dependency reference.
Open the [editable draw.io diagram](diagrams/container-architecture.drawio) for
separate canvases covering ingestion and operator/MCP access. On macOS, open
this Markdown file in VS Code and press **⌘K**, then **V** for a side preview.
Use **Markdown: Open Preview to the Side** from the Command Palette if the
shortcut has been remapped.

When a change affects service boundaries, ports, or communication paths, update
the relevant draw.io canvas in the same PR and refresh its PNG preview. Keep
telemetry and storage on the first canvas and operator and MCP access on the
second. Check the exported preview for readable labels and connectors.

Compare the rendered [draw.io telemetry](diagrams/previews/drawio-telemetry.png),
[draw.io access](diagrams/previews/drawio-access.png),
[Mermaid topology](diagrams/previews/mermaid-topology.png),
[Mermaid request sequence](diagrams/previews/mermaid-sequence.png), and
[browser map](diagrams/previews/browser-map.png) side by side.
See the [transport runbook](telemetry-transport.md) for rollback and validation.

```mermaid
flowchart LR
    Browser["Operator browser"]
    Client["Local MCP client"]
    subgraph Compose["Compose network · service DNS"]
        UI["frontend · nginx"]
        MCP["mcp · Go · optional"]
        API["api · FastAPI"]
        Sim["simulator · Go"]
        NATS["nats · Core NATS"]
        Ing["ingest · Go"]
        CH[("clickhouse · telemetry")]
        PG[("postgres · domain events")]
        Alerts["alerting · Python"]
        Maint["maintenance-model · Python"]
        Prom["prometheus"]
        Graf["grafana"]
        OTel["otel-collector · optional"]
        Control[("simulator_runtime")]
        Archive[("simulator_recordings")]
        Sim -->|NATS publish| NATS
        NATS -->|NATS messages| Ing
        Ing -->|HTTP batch inserts| CH
        API -->|HTTP queries and writes| CH
        API -->|SQL reads and appends| PG
        Sim -->|SQL scenario facts| PG
        Alerts -->|HTTP reads and writes| CH
        Alerts -->|SQL events when enabled| PG
        Maint -->|HTTP reads and writes| CH
        Maint -->|SQL inference events| PG
        API -->|writes control file| Control
        Control -->|reads control file| Sim
        Sim -->|writes run files| Archive
        Archive -.->|optional read-only mount| API
        MCP -->|read-only HTTP GET| API
        Prom -->|scrapes HTTP metrics| API
        Prom -->|scrapes HTTP metrics| Ing
        Graf -->|native queries| CH
        Graf -->|SQL annotations| PG
        Graf -->|HTTP queries| Prom
        API -.->|optional OTLP HTTP| OTel
    end
    Browser -->|5173 loads bundle| UI
    Browser -->|8000 sends REST requests| API
    Browser -->|3000 opens dashboards| Graf
    Client -.->|127.0.0.1:8093 · Streamable HTTP| MCP
```

### Choose a diagram editor

| Format | When it fits |
| --- | --- |
| draw.io | Default for maintaining the architecture map. Open the two-page `.drawio` file in Draw.io Desktop or with the Draw.io Integration extension in VS Code. |
| C4 | Optional views for explaining system boundaries and container responsibilities. |
| Mermaid | Review architecture changes with the code. The diagram source stays in Markdown and GitHub and current VS Code render it inline. |
| Browser map | Give someone a quick visual tour using the existing HTML page and service cards. |
| FigJam | Sketch alternatives together on a shared whiteboard during architecture reviews. |
| Lucidchart | Collaborate on formal diagrams in a shared workspace. Lucid documents Draw.io import and requires a paid plan to edit imported diagrams. |

See the [VS Code preview guide](https://code.visualstudio.com/docs/languages/markdown),
[draw.io editor integration](https://www.drawio.com/docs/integrations/embed-diagrams-vscode/),
[FigJam diagramming guide](https://www.figma.com/figjam/diagramming-tool/), and
[Lucidchart import guide](https://help.lucid.co/hc/en-us/articles/16389149809428-Import-files-into-Lucidchart).

In this diagram, arrows label either a request or a data handoff. The
NATS-to-ingest arrow shows message delivery over a subscription opened by
ingest. Dashed lines show optional features. The MCP service is defined by
the [optional override](../deploy/compose/mcp.override.yml).

## Follow an MCP telemetry request

```mermaid
sequenceDiagram
    participant Client as MCP client
    participant MCP as Go adapter
    participant API as FastAPI
    participant DB as ClickHouse
    Client->>MCP: Discover tools with tools/list
    MCP-->>Client: Tool names, descriptions and JSON schemas
    Client->>MCP: tools/call aggregate_telemetry with time and asset filters
    MCP->>API: GET /telemetry/aggregate
    API->>DB: Bounded query by time, asset and metric
    DB-->>API: Buckets, statistics and sample counts
    API-->>MCP: JSON rows and truncation flag
    MCP-->>Client: MCP structuredContent
```

The Go adapter and FastAPI are separate Compose services. The adapter
owns MCP discovery, tool validation and forwarding. FastAPI owns the data
contract, filters and query limits. Independent containers let each process
have its own runtime, build and lifecycle. A direct API client starts at the
FastAPI step. The adapter's health check covers the Go process while the tool
result reflects upstream availability.

## Target Hybrid Telemetry and Event Architecture

Phase 2 introduces two persistence paths with different responsibilities:

- **ClickHouse** is the analytical system of record for high-volume numeric telemetry, derived features, rollups, and time-window queries.
- **PostgreSQL event store** is the initial append-only system of record for lower-volume operational facts such as state changes, commands, alerts, maintenance actions, scenario transitions, and model inferences.
- **Core NATS** carries simulated equipment telemetry on the internal Compose network. MQTT is available through the explicit rollback overlay.
- **NATS JetStream** is a later option for durable internal event delivery, consumer replay, retries, and decoupled projectors. The broker is not the authoritative event history.

```mermaid
flowchart LR
    Simulator["Simulator and equipment models"] -->|Core NATS telemetry| NATS["Core NATS"]
    NATS --> Ingest["Telemetry ingest worker"]
    Ingest -->|raw and normalized process values| ClickHouse["ClickHouse telemetry store"]

    ClickHouse --> Detectors["Stateful detectors and feature workers"]
    ClickHouse --> Maintenance["Maintenance model worker"]

    API["FastAPI and operator actions"] --> EventWriter["Event writer abstraction"]
    Alerting["Alerting worker"] --> EventWriter
    Detectors -->|anomalies and state transitions| EventWriter
    Maintenance -->|risk scores and recommendations| EventWriter
    Simulator -->|scenario and equipment transitions| EventWriter

    EventWriter --> EventStore["PostgreSQL append-only event store"]
    EventStore --> Projectors["Idempotent projectors"]
    Projectors --> Timeline["Asset timeline read model"]
    Projectors --> AlertViews["Alert lifecycle read model"]
    Projectors --> MaintenanceViews["Maintenance history read model"]

    ClickHouse --> Grafana["Grafana dashboards"]
    Timeline --> API
    AlertViews --> API
    MaintenanceViews --> API
    ClickHouse --> API
    API --> Console["React operator console"]
    Grafana --> Console

    EventWriter -. later transactional outbox .-> JetStream["NATS JetStream"]
    JetStream -. durable delivery .-> Projectors
```

The same real-world occurrence can be represented in both stores at different levels of abstraction. For example, a pump temperature trend remains a dense ClickHouse time series, while `ThresholdExceeded`, `AnomalyDetected`, `MaintenanceRecommended`, and `MaintenanceCompleted` are durable events. Shared identifiers connect an event to the telemetry window that explains it.

## Runtime services

Default host ports come from the checked-in Compose example. Inside Compose,
connect using the service name and **container port**. The browser uses
host URLs such as `http://localhost:8000` because it runs outside the
Compose network. Nginx serves the React bundle and the browser makes its own
FastAPI requests.

| Compose service | Purpose and main connections | Container port → default host port |
| --- | --- | --- |
| `frontend` | Nginx serves the React operator console. Vite embeds the browser's API and Grafana base URLs at build time. | HTTP 80 → 5173 |
| `api` | FastAPI serves telemetry, alarms, scenarios, events and maintenance. Queries ClickHouse, reads and appends PostgreSQL events, writes simulator controls, and optionally reads finalized run files. | HTTP 8000 → 8000 |
| `simulator` | Go generates fixed-step telemetry and publishes it to Core NATS. Reads the shared control file, saves run data and appends scenario facts to PostgreSQL when enabled. | HTTP control/state 8092, internal |
| `nats` | Core NATS carries telemetry on `dc.telemetry.*.*`. | NATS 4222 and HTTP health 8222, internal |
| `ingest` | Go subscribes to Core NATS, normalizes and batches samples, and writes `telemetry_raw` over ClickHouse HTTP. | HTTP metrics 8091, internal |
| `clickhouse` | Stores sampled telemetry and analytical results, including existing alert records and actions. FastAPI and workers use HTTP. Grafana's configured datasource uses the native protocol. | HTTP 8123 → 8123, native TCP 9000 → 9000 |
| `postgres` | Stores append-only operational facts, including scenario transitions, operator actions, and model inference events. API, workers and Grafana connect over SQL. | PostgreSQL TCP 5432 → 5432 |
| `alerting` | Python evaluates telemetry windows and writes alert records in ClickHouse. Emits operational events to PostgreSQL when enabled. | Worker |
| `maintenance-model` | Python periodically computes baseline asset-risk scores from ClickHouse features and emits inference events when enabled. | Worker |
| `prometheus` | Scrapes `api:8000/metrics` and `ingest:8091/metrics`. Grafana queries Prometheus for service metrics. | HTTP 9090 → 9090 |
| `grafana` | Serves dashboards backed by native ClickHouse queries, Prometheus HTTP queries, and PostgreSQL event annotations. | HTTP 3000 → 3000 |
| `mcp` (optional) | Go exposes Streamable HTTP and forwards two bounded telemetry GET operations to `api:8000`. | HTTP 8093 → **127.0.0.1:8093** |
| `ingest-go-shadow` (optional) | With profile `go-shadow`, subscribes independently and writes `telemetry_go_shadow` to compare collectors. | HTTP metrics 8091, internal |
| `otel-collector` (optional) | Receives OTLP/HTTP. Exposes received metrics and collector metrics for inspection. The current development trace pipeline discards span contents after receipt. | OTLP HTTP 4318, metrics 9464 and 8888, health 13133, all internal |

The base Compose file runs the first eleven services. Python rollback overrides
can replace the Go simulator or ingester at the same service name. The Go alarm
journal projection package is an isolated code path. The running `alerting`
container still uses the Python worker. [Base Compose](../deploy/compose/docker-compose.yml)

### Shared state and exposure

- `simulator_runtime` holds the control file. FastAPI writes commands and the
  simulator reads them. The simulator's control HTTP port is separate.
- `simulator_recordings` holds run metadata and captured frames. With the
  [archive override](../deploy/compose/run-archive.override.yml), the API mounts
  the volume read-only and serves finalized-run previews. Bundled Run Lab
  exercises load reference recordings from the frontend bundle.
- `clickhouse_data`, `postgres_data`, and `grafana_data` persist the respective
  services' local data across container recreation.
- The MCP host port binds only to loopback. Local MCP calls have no login, and
  the fixed GET routes, request validation and FastAPI query limits enforce
  read scope. The base stack publishes its other ports separately, with
  default bindings on all host interfaces. The Grafana demo permits anonymous
  viewers. Treat the Compose stack as trusted local development.
- For shared or remote access, place MCP behind HTTPS and validate OAuth token
  audience and scopes. Keep FastAPI private or protect it independently.
  Broker, database and dashboard ports need their own access controls.
  [MCP service guide](../apps/mcp-server/README.md)

## Data Flow

### Current Telemetry Flow

1. The simulator chooses a normal profile or a temporary scenario profile.
2. It publishes metric payloads to NATS subjects such as `dc.telemetry.rack.rack-a01`.
3. The ingest worker parses each payload, adds site, zone, asset class, severity, alarm text, UTC ingestion time, and transport provenance and the canonical slash-delimited source topic, then writes batched rows into `dc_twin.telemetry_raw`.
4. FastAPI reads ClickHouse for summaries, recent telemetry, bounded history, active alarms, and alert lifecycle views.
5. The alerting worker evaluates ClickHouse queries on a schedule and writes alert events. FastAPI writes operator actions.
6. The maintenance worker builds metric baselines from recent telemetry and writes risk scores.
7. Grafana queries ClickHouse, Prometheus, and PostgreSQL for dashboards and annotations.
8. The React console calls FastAPI for workflow actions and embeds selected Grafana panels for trend context.

### Phase 2 Hybrid Flow

1. Raw process values continue through Core NATS and are batch-written to ClickHouse.
2. Scenario control, operator actions, alerting, equipment state transitions, anomaly detectors, and maintenance models create canonical domain events.
3. The event writer appends those events to a PostgreSQL event stream using unique event IDs and stream-version constraints.
4. Events contain correlation and causation identifiers plus references to relevant ClickHouse telemetry windows.
5. Idempotent projectors consume ordered events and update query-optimized timeline, alert, and maintenance views.
6. FastAPI combines event projections with ClickHouse telemetry so an operator can move from a durable event to the process values that explain it.
7. Predictive-maintenance training joins ClickHouse feature windows with event-store labels such as maintenance actions, interventions, recoveries, and failures.
8. Later, a transactional outbox can publish committed events to NATS JetStream for durable asynchronous processing without making the broker the source of truth.

The current Phase 2 UI integration is intentionally direct: FastAPI exposes recent event envelopes to the React console, and Grafana reads the PostgreSQL event store as a datasource for dashboard annotations. Projected read models can replace or enrich these direct queries later.

## Canonical Event Envelope

Every domain event should use a common envelope independent of the storage platform:

```json
{
  "event_id": "uuid",
  "event_type": "MaintenanceRiskScored",
  "event_version": 1,
  "stream_id": "pump:pump-12",
  "stream_version": 42,
  "asset_id": "pump-12",
  "asset_type": "pump",
  "occurred_at": "2026-07-10T14:31:12.123Z",
  "recorded_at": "2026-07-10T14:31:12.241Z",
  "correlation_id": "uuid",
  "causation_id": "uuid",
  "scenario_id": "cooling-degradation-001",
  "source": "maintenance-model",
  "payload": {},
  "metadata": {}
}
```

Event payloads are versioned. Existing events are never updated in place; readers either support prior versions or upcast them into the current in-memory representation.

## Storage Boundaries

### ClickHouse Owns

- Raw and normalized process telemetry
- Event-time analytical queries
- High-cardinality metric history
- Materialized rollups and retention tiers
- Predictive-maintenance feature windows
- Grafana trend data

### Event Store Owns

- Scenario lifecycle
- Equipment state changes
- Commands and operator actions
- Alert lifecycle
- Anomaly detections
- Model inferences and recommendations
- Maintenance interventions and outcomes
- Failure and recovery facts
- Correlation and causation history

### Read Models Own

- Asset timelines
- Current alert and acknowledgement state
- Maintenance history
- Recommendation workflow state
- Human-readable scenario narratives

Read models are disposable and rebuildable. ClickHouse telemetry and the append-only event store are durable records.

## State Boundaries

- Source-controlled state: app code, SQL schema, event schemas, Grafana dashboards, Prometheus config, Mosquitto config, examples, and docs.
- Runtime state: Docker volumes for ClickHouse, PostgreSQL event storage, projector checkpoints, Grafana, and simulator control state.
- Local-only state: `.env` files, `node_modules`, frontend build output, Python caches, and generated package artifacts.

## Scenario Control

The API and simulator share `SIMULATOR_CONTROL_PATH` through a Docker volume. Scenario endpoints write a short-lived control document, and the simulator reads it on each publish loop. This keeps scenario control simple while the app still runs as separate containers.

Current scenarios:

- `power_outage`
- `cooling_degradation`
- `load_transfer`
- `demand_response`

Phase 2 should emit events for scenario request, activation, derived equipment commands, state transitions, completion, cancellation, and recovery so the complete operational narrative can be replayed independently of the temporary control document.

The demand-response scenario now emits the first API-side event sequence into PostgreSQL:

- `ScenarioStarted`
- `UtilityPriceSpikeDetected`
- `DemandResponsePolicyEvaluated`
- `LoadSheddingRequested`
- `EquipmentCommandIssued`

## Observability

- FastAPI exposes Prometheus metrics at `/metrics`.
- Prometheus scrapes FastAPI and the Go ingester inside the Compose network.
- The optional API tracing override sends sampled FastAPI spans to the local OpenTelemetry Collector over OTLP HTTP.
- Grafana provisions ClickHouse, Prometheus, and PostgreSQL event-store datasources.
- Telemetry dashboards include query-backed domain-event annotations from PostgreSQL.
- Grafana dashboards are checked in as JSON so dashboard changes can be reviewed.
- Phase 2 should add event append latency, append failures, optimistic-concurrency conflicts, projector lag, projector retries, dead-letter counts, and telemetry-to-event detection metrics.

## Known Phase 1 Limits

- Compose is the only deployment target.
- Database initialization is file-based rather than migration-tool based.
- The maintenance model is a baseline scoring workflow, not production ML serving.
- Authentication and multi-user authorization are intentionally out of scope.
- CI runs isolated Compose smoke checks. Deployment to external hosts is a separate operation.
- ClickHouse currently stores operational records that will be separated into telemetry and event-specific persistence during Phase 2.

The [M1B simulator contract](../apps/telemetry/SIMULATOR.md) defines fixed process ticks, seeded inputs, additive identities, recordings and single-producer rollback. Core NATS delivery remains best effort; recorded runs do not imply durable telemetry acceptance.
