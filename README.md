# DataCenterDigitalTwin

[![CI](https://github.com/danthemanhernan/DataCenterDigitalTwin/actions/workflows/ci.yml/badge.svg)](https://github.com/danthemanhernan/DataCenterDigitalTwin/actions/workflows/ci.yml)

DataCenterDigitalTwin is a local AI data center digital twin for practicing supervisory controls, industrial telemetry, observability, alerting, and operator workflow design.

It simulates rack, HVAC, UPS, and PDU telemetry; publishes points through Core NATS; normalizes and stores telemetry in ClickHouse; exposes a FastAPI surface; evaluates alert rules; runs a lightweight maintenance-risk model; and presents the system through Grafana dashboards and a React operator console.

## Quick Start

This is a local development stack. Published Compose ports bind to
`127.0.0.1`, and the example credentials are for local use. See
[security limitations](docs/known-limitations.md#security) before exposing
any service to other machines.

From the repository root, with Docker running:

```bash
test -f deploy/compose/.env || cp deploy/compose/.env.example deploy/compose/.env
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml up -d --build
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml ps
curl --fail http://localhost:8000/health
```

Open:

- Operator console: `http://localhost:5173`
- FastAPI docs: `http://localhost:8000/docs`
- Grafana: `http://localhost:3000`
- Prometheus: `http://localhost:9090`
- Core NATS broker inside Compose: `nats:4222`

The deployment collector is Go (`apps/telemetry/cmd/ingester`), writing the existing
telemetry contract to ClickHouse. Python remains available through the explicit
[rollback override](deploy/compose/ingest-python.rollback.yml). The simulator is also Go, with a separate [Python simulator rollback](deploy/compose/simulator-python.rollback.yml). The API,
alarm worker and maintenance model remain Python. Existing `.env` files retain
their configured batch/flush values; new examples use 1,000 rows / 0.2 seconds.

For transport validation and switching both workers together, see the
[Core NATS runbook](docs/telemetry-transport.md). For the visual service map,
start with the [draw.io diagrams](docs/architecture.md#container-map).

## Test the operator workspace

Use the default ports below or substitute the ports from your `.env`. Wait for
`/health` to return `{"status":"ok"}` and for the simulator and collector to start.

1. Open [the operator workspace](http://localhost:5173). In **Facility Twin**,
   select `rack-a01` or `hvac-1`. The inspector should show recent values and
   sample times. Switch to **3D walkthrough** and verify the equipment selection
   stays the same. Try **Find in walkthrough** to turn toward that asset.
2. Select **Start cooling exercise**. Compare the rack temperatures, select
   `rack-a01`, and click **Confirm selected rack**. Compare HVAC supply
   temperatures, select `hvac-1`, and click **Confirm selected HVAC unit**.
3. Click **Show recorded restoration**. Verify the recovery check passes after
   three consecutive samples below the exercise thresholds. Click **Replay this
   run** to open **Run Lab**. This exercise plays a bundled Go simulation and
   works without a live API.
4. In **Run Lab**, click **Rack warning threshold crossed** on the timeline.
   Toggle **Compare baseline** and verify the same-seed baseline line appears
   and disappears. Try play, pause, stepping, and scrubbing. Click **Inspect in
   Facility Twin** and verify the same rack and recorded sample time appear.
5. Open **Live Console**. Confirm the workspace returns to live API readings.

For the full manual review path and the boundaries of the reference capture,
see the [M3 workspace guide](docs/roadmap/M3_OPERATOR_WORKSPACE.md).

### Replay a run recorded by your local stack

1. With the stack running, enable the read-only archive on the local API:

   ```bash
   docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml \
     -f deploy/compose/run-archive.override.yml up -d --no-deps api
   ```

2. Wait for `/health` to respond again. Let the Go simulator collect samples
   for a few seconds, then stop it gracefully so it finalizes the recording:

   ```bash
   docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml stop -t 30 simulator
   curl --fail http://localhost:8000/simulator/runs
   ```

   Expect `enabled: true` and a run ID in `runs`. The archive lists finalized
   recordings only. Use the override on a trusted local stack because the
   archive API has no authentication.
3. In the browser, open **Run Lab → Browse saved runs → Refresh saved runs**.
   Select the newest run, choose a signal, then use **Play window** or **+1** to
   verify that the frame number and source timestamp advance. If the run has
   more than 300 frames, try **Next window**. The browser previews up to 3,600
   frames from each recording.
4. Resume live publishing. This starts a fresh run and retains the saved one:

   ```bash
   docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml start simulator
   ```

### Run the automated frontend checks

With Node.js 22 installed, run from the repository root:

```bash
cd apps/operator-console
npm ci
npm run typecheck
npm test
npm run build
npx playwright install chromium
npm run test:browser
```

Playwright starts its own preview server on port 4173. The regular suite
exercises the bundled exercise and saved-run UI with test data. The optional
browser case that needs a real archive run is skipped unless configured.

## Interactive control lab

The [Data Center Control Lab](apps/control-lab/README.md) is a standalone browser workspace for cooling and power experiments, fault injection, and guided labs. Follow its setup instructions to run it alongside the operator console on port 5174.

## Documentation

- [Master roadmap](docs/roadmap/MASTER_ROADMAP.md)
- [M3 operator workspace and replay](docs/roadmap/M3_OPERATOR_WORKSPACE.md)
- [M0 contracts and cooling fixtures](docs/contracts/README.md)
- [M0 execution status and evidence](docs/testing/m0/REPORT.md)
- [Go collector and shadow migration](apps/telemetry/README.md)
- [ADR 0001: Go collector decision](docs/adr/0001-go-telemetry-collector.md)
- [ADR 0002: Best-effort MVP scope and sample identity](docs/adr/0002-best-effort-mvp-telemetry.md)
- [Collector migration testing summary](docs/testing/collector-migration-2026-12-06.md)
- [Phase 1 roadmap](docs/roadmap/phase-1-production.md)
- [Architecture overview](docs/architecture.md)
- [Interactive architecture map](docs/architecture-map.html)
- [Local development guide](docs/local-development.md)
- [Local stack operations](docs/local-stack.md)
- [Environment variables](docs/environment.md)
- [Repository structure](docs/repository-structure.md)
- [Python tooling](docs/python-tooling.md)
- [CI/CD foundation](docs/ci-cd.md)
- [Release hygiene](docs/release-hygiene.md)
- [Known limitations](docs/known-limitations.md)
- [Screenshots](docs/screenshots.md)
- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)

The repo is organized as a deployable monorepo:

- `apps/api/`: Python FastAPI, alerting and maintenance services, legacy simulator/collector rollback, and shared configs.
- `apps/telemetry/`: Go collector and deterministic simulator, protocol adapters, recordings, fixtures and isolated acceptance tests.
- `apps/operator-console/`: React/Vite operator console served by nginx in Docker.
- `deploy/compose/`: Docker Compose entrypoint and environment example.
- `deploy/clickhouse/`, `deploy/grafana/`, `deploy/prometheus/`, `deploy/mosquitto/`: service configuration mounted by Compose.
- `docs/local-stack.md`: local stack operation notes and endpoint details.
- `docs/repository-structure.md`: module and ownership boundaries for the monorepo.
- `docs/python-tooling.md`: uv, Ruff, dependency, and type-checking plan for the Python backend.
- `docs/ci-cd.md`: GitHub Actions workflow explanation and local parity commands.
- `docs/release-hygiene.md`: release tags, GitHub Releases, GHCR concepts, and license review.
- `docs/known-limitations.md`: current runtime, security, data, observability, and deployment constraints.
- `docs/architecture.md`: service boundaries and data flow.
- `docs/architecture-map.html`: visual architecture map with platform icons and owned-service symbols.
- `docs/local-development.md`: day-to-day development commands.
- `docs/environment.md`: environment variable reference.
- `docs/screenshots.md`: sample UI screenshots and recapture notes.
- `examples/`: sample environment files and API request payloads for local demos.

## CI/CD

GitHub Actions validates pull requests and pushes to `main` with the same gates used locally: uv lock/sync, pytest, Ruff formatting and linting, Python package build, frontend install/build, Docker Compose configuration rendering, and Go race tests, vet, build, and Core NATS parity, reconnect and MQTT rollback smoke tests.

Docker Compose currently builds local images named `mini-dc-app:latest`, `mini-dc-go-ingest:latest`, `mini-dc-go-simulator:latest` and `mini-dc-frontend:latest` from this checkout. Those images live in the local Docker image store on the machine that ran the build. The next deployment step is publishing versioned images to an artifact registry such as GitHub Container Registry, then updating Compose or a deployment manifest to pull those immutable tags.

The Go simulator now shares the telemetry module: [run controls, recordings, compatibility and Python rollback](apps/telemetry/SIMULATOR.md).
