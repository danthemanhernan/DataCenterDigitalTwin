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
FastAPI owns the history query and scan limits. Remote deployment and authentication
belong to MCP-03.

Run `go test -race ./...`, `go vet ./...`, and `go build ./...` to verify.
The transport test uses a real MCP client and an HTTP fixture for FastAPI.
