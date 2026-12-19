# Local telemetry MCP adapter

Start the repository's FastAPI stack, then run the adapter from this directory.

```sh
go run .
```

The Streamable HTTP endpoint is `http://127.0.0.1:8093/mcp`. Set
`MCP_API_URL` to change the upstream FastAPI base URL from
`http://localhost:8000`. Connect an MCP client using Streamable HTTP and
list tools. The local endpoint is intended for native clients or the
server-side MCP Inspector proxy.

- `query_telemetry` reads raw samples, newest first.
- `aggregate_telemetry` reads statistics per time bucket. The default is
  300 seconds.

Both take `start_time` and `end_time` as RFC3339 timestamps with offsets.
The start is inclusive and the end is exclusive. Optional filters are
`asset_type`, `asset_id` and `metric`. Use all three for a narrow query
such as rack temperature. Results include `truncated`; tighten the window
if you need the entire result.

The adapter exposes fixed GET routes and bounds upstream time and response size.
FastAPI owns the history query and scan limits.

Run `go test -race ./...`, `go vet ./...`, and `go build ./...` to verify.
The transport test uses a real MCP client and an HTTP fixture for FastAPI.

## Run with Docker Compose

From the repo root, use the existing Compose environment and the optional MCP
override. Build the API as well so it includes the historical telemetry routes.

```sh
docker compose --env-file deploy/compose/.env \
  -f deploy/compose/docker-compose.yml -f deploy/compose/mcp.override.yml \
  up -d --build api mcp
curl -fsS http://127.0.0.1:8093/health
npx @modelcontextprotocol/inspector --cli http://127.0.0.1:8093/mcp \
  --transport http --method tools/list --strict
```

The health route checks the adapter process. An MCP call checks the full
FastAPI and database path. The Go container reaches FastAPI at
`http://api:8000` through the Compose network. The host publishes the MCP
port only on `127.0.0.1:8093`. Stop the optional service with the same
Compose files and `stop mcp`.

The local endpoint has no login and is intended for trusted local clients.
Host and Origin checks protect the local HTTP entry point from browser-origin
requests. Other containers on the Compose network should also be trusted.
FastAPI's host exposure is configured separately by the base stack.

A remote deployment needs HTTPS, an OAuth-compatible MCP resource server with
token audience and scope checks, and a private or independently authenticated
FastAPI upstream. Use separate service credentials if FastAPI requires them.
The local Compose override supplies the local transport only.

## Investigate a cooling fault (MCP-04)

From the repository root, with Docker and Go available:

```sh
python3 scripts/mcp04/cooling_demo.py
```

This starts a disposable Compose project, publishes a seeded 30-second cooling
run through Core NATS, and runs the investigation against that project's MCP
endpoint. It checks both the full fault/restoration window and an incomplete
window. The fixture driver operates the synthetic simulator in the disposable
project, then removes its containers and volumes. The investigation client
only discovers and calls the read-only tools.

To investigate the normal local stack instead, start it with the base and MCP
Compose files, then run the client from the repository root:

```sh
docker compose --env-file deploy/compose/.env \
  -f deploy/compose/docker-compose.yml -f deploy/compose/mcp.override.yml \
  up -d --build --wait
go -C apps/mcp-server run ./cmd/cooling-investigation
```

The default slices the last complete 90 seconds into three 30-second windows.
For a controlled live exercise, note a whole-second UTC baseline start, wait
30 seconds, then select **Cooling Degradation** for 30 seconds from
**Live Console → Scenario controls**. Wait until another 30 seconds of normal
telemetry have arrived. Supply the baseline timestamp and use the same
phase length. For example:

```sh
go -C apps/mcp-server run ./cmd/cooling-investigation \
  --start 2026-12-19T23:45:00Z --phase-seconds 30
```

Replace the example timestamp with the one you recorded. If the simulator is
running behind wall time, use the sample timestamps shown by the console to
choose the three windows. The client uses
`tools/list`, ranks simulated racks and HVAC units by the rise in their
sample-weighted temperature means, and uses `query_telemetry` to corroborate the
selected peaks and threshold statuses. Rack power provides additional context.
Each observed temperature series must have a sample in every one-second bucket.
The client rejects truncated tool results. A rise of at least 2 °C on both selected series
and warning/critical raw peaks supports the cooling hypothesis. Recovery here
means both selected series cool to within 2 °C of their baseline means.

Use a time window with one simulator run. Current history has no run ID filter
or quality field. One-second coverage cannot detect every dropped sample.
Threshold status comes from telemetry and does not verify alarm activation,
acknowledgment, or clearing. Co-movement does not prove the root cause, and
this temperature recovery estimate does not establish operator sign-off.


The seeded acceptance run on the local tool path returned the following values:

| Series | Baseline mean | Fault mean | Recovery mean | Raw fault peak |
| --- | ---: | ---: | ---: | --- |
| rack-a01 inlet | 25.59 °C | 31.61 °C | 25.49 °C | 35.40 °C, warning |
| hvac-1 supply | 18.82 °C | 24.46 °C | 18.98 °C | 28.60 °C, critical |

Both series had 100 samples per phase. Shifting the analysis window beyond
the end of the fixture produced an inconclusive result.
