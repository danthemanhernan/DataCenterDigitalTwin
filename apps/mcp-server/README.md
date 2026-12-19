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
