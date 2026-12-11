# Master Roadmap

DataCenterDigitalTwin is intended to grow from a local telemetry simulator into a realistic, cloud-native AI data center digital twin.

## Product roadmap

- [Product and simulator roadmap](PRODUCT_ROADMAP.md): Go migration, operator workflow, Ignition alarm parity, and the first end-to-end cooling scenario.
- [M0 execution status](M0_STATUS.md): current Python contracts, cooling fixtures and no-cutover validation.
- [M1 collector status](M1_STATUS.md): Go shadow implementation, measured results and remaining acceptance gates.

- [M1B simulator status](M1B_STATUS.md): deterministic Go simulator, recordings and rollback evidence.
- [M1C OpenTelemetry](M1C_OBSERVABILITY.md): metrics, traces and logs across all services/containers and browser/API flows; planned implementation and acceptance gate.

## Phases

- [Phase 1: Production-Quality Repository](phase-1-production.md)
- [Phase 2: Grid-Aware Data Center Simulation](phase-2-grid-aware-simulation.md)
- [Phase 3: Kubernetes Learning and Deployment](phase-3-kubernetes.md)
- [Phase 4: Cloud-Native Digital Twin](phase-4-cloud-native.md)
- [Phase 5: Home Lab Deployment](phase-5-home-lab.md)

## Phase Summary

### Phase 1 — Production-Quality Repository
Prepare the repository with clean structure, tests, linting, CI, documentation, and a professional engineering workflow.

### Phase 2 — Grid-Aware Data Center Simulation
Expand the simulator into a realistic AI data center model with utility pricing, electrical constraints, GPU loads, liquid cooling, PUE, alerting, and operator controls. Introduce a hybrid data architecture that keeps high-volume process telemetry in ClickHouse while persisting operational, maintenance, alarm, command, and model-inference events in a separate append-only event store.

### Phase 3 — Kubernetes Learning and Deployment
Use the project as the application for learning Kubernetes, Helm, kind, k3d, CI-based deployment testing, and observability.

### Phase 4 — Cloud-Native Digital Twin
Convert the platform into a Kubernetes-native system with scalable services, ingestion workers, rolling deployments, health checks, alerting, and production-style operations.

### Phase 5 — Home Lab Deployment
Run the system on a cheap always-on K3s home lab using a mini PC, persistent storage, Grafana, MQTT, backups, and remote access.

## Roadmap-first engineering workflow

Before implementation, record every planned repository change in this roadmap or a linked milestone document, including scope, dependencies, acceptance criteria and status. Update status and evidence in the same PR as implementation; record blockers and next steps. Use Planned, In progress, Blocked, Implemented (unverified), and Verified statuses. Mark Verified only with test evidence and commit/PR references. Preserve completed history and reconcile the roadmap after merges.

## AI integration and telemetry analytics track

Status as of 2026-12-10: Planned; design discussed, no implementation or tests verified. Existing FastAPI recent telemetry endpoint and MQTT/Go ingestion remain unchanged.

| Work item | Status | Acceptance criteria |
| --- | --- | --- |
| MCP-01: bounded FastAPI raw and aggregate telemetry | In progress | Timezone-aware time windows, asset/metric filters, parameterized ClickHouse queries, allowlisted bucket sizes, row/time limits, truncation metadata; deterministic pytest fixtures and ClickHouse integration tests. Preserve existing live endpoint. |
| MCP-02: Go Streamable HTTP MCP adapter | Planned | Separate apps/mcp-server service wrapping FastAPI; typed tools, cancellation/timeouts, schema discovery, httptest and MCP Inspector validation. |
| MCP-03: deployment and CI | Planned | Compose localhost-only exposure, health checks, Go race/vet/build checks, backend failure isolation; authentication and authorization before remote exposure. |
| MCP-04: agent analytics demo | Planned | Read-only alarm and telemetry investigation; coarse-to-fine fault analysis with evidence, uncertainty and reproducible simulator fixtures. |
| MCP-05: isolated simulation and supervisory workflows | Planned — future | Explicit simulation boundaries, audited commands and human approval before any real control; no unrestricted SQL or live writes. |

### MCP operator-console assistant (planned)

MCP-06 — Add a chat panel to the existing React operator console, with a server-side AI host and MCP client connecting to the Go MCP server. Keep model credentials server-side. Stream responses and tool progress; show source asset IDs, time windows, units, truncation and evidence, with links to trends and alarms. Read-only by default; simulation actions require explicit approval and audit. Acceptance: a cooling-fault question invokes actual MCP tools and displays evidence, handles unavailable services and cancellation, and never disrupts the operator console. Depends on MCP-01 through MCP-04. Provider selection remains open.

## Systems programming learning track

Status: Planned; independent of the production collector migration. Suggested pacing is flexible.

- C fundamentals (4–6 weeks): pointers, stack/heap, allocation, binary layouts, POSIX file descriptors, pipes, sockets, threads, mutexes and debugging. Build a small TCP telemetry collector with framed messages, partial reads, bounded buffers and sanitizer tests.
- Rust (8–12 weeks): ownership, borrowing, lifetimes, error handling, concurrency and async networking. Reimplement the same collector with equivalent protocol and correctness tests.
- Benchmark C, Rust and Go under identical payloads, connection counts and workloads; record throughput, p50/p95/p99 latency, CPU, memory and overload/recovery behavior. Publish reproducible commands and results. Keep experimental code isolated from production services.
- C++ is optional for robotics/CUDA/simulation; C# is optional for .NET industrial integrations. No language migration is implied by this learning track.

## Long-Term Goal

Build a portfolio-grade platform demonstrating controls engineering, electrical and cooling simulation, data engineering, event-driven architecture, Kubernetes, CI/CD, observability, distributed systems, and AI-assisted data center operations.
