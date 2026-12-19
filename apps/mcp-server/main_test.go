package main

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestTelemetryToolsOverHTTP(t *testing.T) {
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" || r.URL.Query().Get("asset_id") != "rack+A" ||
			r.URL.Query().Get("start_time") != "2026-01-01T00:00:00.25Z" {
			t.Errorf("unexpected upstream request: %s %s", r.Method, r.URL)
		}
		switch r.URL.Path {
		case "/telemetry/query":
			fmt.Fprint(w, `{"rows":[{"value":21.5}],"truncated":true}`)
		case "/telemetry/aggregate":
			if r.URL.Query().Get("bucket_seconds") != "60" {
				t.Error("missing bucket")
			}
			fmt.Fprint(w, `{"rows":[{"average":21.5}],"truncated":false,"bucket_seconds":60}`)
		default:
			http.NotFound(w, r)
		}
	}))
	defer upstream.Close()
	base, _ := url.Parse(upstream.URL)
	local := httptest.NewServer(handler(base))
	defer local.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	client := mcp.NewClient(&mcp.Implementation{Name: "test", Version: "1"}, nil)
	session, err := client.Connect(ctx, &mcp.StreamableClientTransport{Endpoint: local.URL + "/mcp"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer session.Close()
	list, err := session.ListTools(ctx, nil)
	if err != nil || len(list.Tools) != 2 {
		t.Fatalf("tools = %v, %v", list, err)
	}
	args := map[string]any{"start_time": "2026-01-01T00:00:00.250Z", "end_time": "2026-01-01T00:00:01Z", "asset_id": "rack+A"}
	for _, name := range []string{"query_telemetry", "aggregate_telemetry"} {
		if name == "aggregate_telemetry" {
			args["bucket_seconds"] = 60
		}
		result, err := session.CallTool(ctx, &mcp.CallToolParams{Name: name, Arguments: args})
		if err != nil || result.IsError || result.StructuredContent == nil {
			t.Fatalf("%s: %+v, %v", name, result, err)
		}
		out := result.StructuredContent.(map[string]any)
		if out["truncated"] != (name == "query_telemetry") || len(out["rows"].([]any)) != 1 {
			t.Fatalf("unexpected output: %v", out)
		}
	}
	args["bucket_seconds"] = 7
	result, err := session.CallTool(ctx, &mcp.CallToolParams{Name: "aggregate_telemetry", Arguments: args})
	if err == nil && !result.IsError {
		t.Fatal("invalid bucket accepted")
	}
	upstream.Close()
	delete(args, "bucket_seconds")
	result, err = session.CallTool(ctx, &mcp.CallToolParams{Name: "query_telemetry", Arguments: args})
	if err == nil && !result.IsError {
		t.Fatal("upstream outage did not return a tool error")
	}
}

func TestCanceledContext(t *testing.T) {
	base, _ := url.Parse("http://localhost:1")
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	now := time.Now()
	if _, err := readHistory(ctx, http.DefaultClient, base, "telemetry/query", historyInput{Start: now, End: now.Add(time.Second)}, 0); err == nil {
		t.Fatal("canceled query succeeded")
	}
}

func TestLocalExposure(t *testing.T) {
	base, err := url.Parse("http://api:8000")
	if err != nil {
		t.Fatal(err)
	}
	h := handler(base)
	for _, test := range []struct {
		name   string
		host   string
		origin string
		status int
	}{
		{"local health", "127.0.0.1:8093", "", http.StatusNoContent},
		{"nonlocal host", "example.test:8093", "", http.StatusForbidden},
		{"browser origin", "127.0.0.1:8093", "https://example.test", http.StatusForbidden},
	} {
		t.Run(test.name, func(t *testing.T) {
			req := httptest.NewRequest(http.MethodGet, "/health", nil)
			req.Host = test.host
			if test.origin != "" {
				req.Header.Set("Origin", test.origin)
			}
			rec := httptest.NewRecorder()
			h.ServeHTTP(rec, req)
			if rec.Code != test.status {
				t.Errorf("HTTP %d, want %d", rec.Code, test.status)
			}
		})
	}
}
