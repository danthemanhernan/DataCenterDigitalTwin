package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"strconv"
	"time"

	"github.com/google/jsonschema-go/jsonschema"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type historyInput struct {
	Start     time.Time `json:"start_time" jsonschema:"Inclusive RFC3339 timestamp with timezone"`
	End       time.Time `json:"end_time" jsonschema:"Exclusive RFC3339 timestamp with timezone"`
	AssetType string    `json:"asset_type,omitempty"`
	AssetID   string    `json:"asset_id,omitempty"`
	Metric    string    `json:"metric,omitempty"`
	Limit     int       `json:"limit,omitempty" jsonschema:"Maximum rows, defaults to 500, maximum 5000"`
}

type aggregateInput struct {
	historyInput
	Bucket int `json:"bucket_seconds,omitempty" jsonschema:"One of 1, 10, 60, 300, 900 or 3600 seconds; defaults to 300"`
}

type telemetryRow struct {
	Timestamp string   `json:"ts,omitempty"`
	Bucket    string   `json:"bucket,omitempty"`
	AssetType string   `json:"asset_type,omitempty"`
	AssetID   string   `json:"asset_id,omitempty"`
	Metric    string   `json:"metric,omitempty"`
	Unit      string   `json:"unit,omitempty"`
	Status    string   `json:"status,omitempty"`
	Value     *float64 `json:"value,omitempty"`
	Average   *float64 `json:"average,omitempty"`
	Minimum   *float64 `json:"minimum,omitempty"`
	Maximum   *float64 `json:"maximum,omitempty"`
	Stddev    *float64 `json:"stddev,omitempty"`
	Samples   *uint64  `json:"samples,omitempty"`
}

type historyResult struct {
	Rows      []telemetryRow `json:"rows"`
	Truncated bool           `json:"truncated"`
	Bucket    int            `json:"bucket_seconds,omitempty"`
}

func readHistory(ctx context.Context, client *http.Client, base *url.URL, path string, input historyInput, bucket int) (historyResult, error) {
	var result historyResult
	if input.Start.IsZero() || input.End.IsZero() || !input.End.After(input.Start) || input.End.Sub(input.Start) > 7*24*time.Hour {
		return result, fmt.Errorf("use a positive time window of at most seven days")
	}
	if input.Limit < 0 || input.Limit > 5000 {
		return result, fmt.Errorf("limit must be between 1 and 5000")
	}
	if len([]rune(input.AssetID)) > 256 || len([]rune(input.AssetType)) > 128 || len([]rune(input.Metric)) > 256 {
		return result, fmt.Errorf("telemetry filter exceeds the allowed length")
	}
	query := url.Values{"start_time": {input.Start.Format(time.RFC3339Nano)}, "end_time": {input.End.Format(time.RFC3339Nano)}}
	for key, value := range map[string]string{"asset_type": input.AssetType, "asset_id": input.AssetID, "metric": input.Metric} {
		if value != "" {
			query.Set(key, value)
		}
	}
	if input.Limit > 0 {
		query.Set("limit", strconv.Itoa(input.Limit))
	}
	if bucket != 0 {
		query.Set("bucket_seconds", strconv.Itoa(bucket))
	}
	target := base.JoinPath(path)
	target.RawQuery = query.Encode()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, target.String(), nil)
	if err != nil {
		return result, err
	}
	res, err := client.Do(req)
	if err != nil {
		return result, fmt.Errorf("telemetry API unavailable: %w", err)
	}
	defer res.Body.Close()
	if res.StatusCode == http.StatusUnprocessableEntity {
		return result, fmt.Errorf("telemetry API rejected the query; narrow the window or add asset and metric filters")
	}
	if res.StatusCode != http.StatusOK {
		return result, fmt.Errorf("telemetry API returned HTTP %d", res.StatusCode)
	}
	const maxResponse = 8 << 20
	body, err := io.ReadAll(io.LimitReader(res.Body, maxResponse+1))
	if err != nil || len(body) > maxResponse || json.Unmarshal(body, &result) != nil || result.Rows == nil {
		return historyResult{}, fmt.Errorf("invalid or oversized telemetry API response")
	}
	return result, nil
}

// The encoder omits nil numeric pointers, and readHistory rejects nil rows.
// Advertise the resulting wire format without nullable type unions.
func historyOutputSchema() *jsonschema.Schema {
	schema, err := jsonschema.For[historyResult](nil)
	if err != nil {
		panic(err)
	}
	rows := schema.Properties["rows"]
	rows.Type = "array"
	rows.Types = nil
	for _, field := range []string{"value", "average", "minimum", "maximum", "stddev"} {
		rows.Items.Properties[field].Type = "number"
		rows.Items.Properties[field].Types = nil
	}
	samples := rows.Items.Properties["samples"]
	samples.Type = "integer"
	samples.Types = nil
	return schema
}

func handler(base *url.URL) http.Handler {
	client := &http.Client{
		Timeout:       15 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	server := mcp.NewServer(&mcp.Implementation{Name: "datacenter-telemetry", Version: "0.1.0"}, nil)
	mcp.AddTool(server, &mcp.Tool{Name: "query_telemetry", Description: "Read historical samples from ClickHouse through FastAPI. Returns newest first and indicates truncation.", OutputSchema: historyOutputSchema(), Annotations: &mcp.ToolAnnotations{ReadOnlyHint: true}},
		func(ctx context.Context, _ *mcp.CallToolRequest, input historyInput) (*mcp.CallToolResult, historyResult, error) {
			out, err := readHistory(ctx, client, base, "telemetry/query", input, 0)
			return nil, out, err
		})
	mcp.AddTool(server, &mcp.Tool{Name: "aggregate_telemetry", Description: "Read bucketed averages, minima, maxima, standard deviation and sample counts. Includes truncation status.", OutputSchema: historyOutputSchema(), Annotations: &mcp.ToolAnnotations{ReadOnlyHint: true}},
		func(ctx context.Context, _ *mcp.CallToolRequest, input aggregateInput) (*mcp.CallToolResult, historyResult, error) {
			if input.Bucket == 0 {
				input.Bucket = 300
			}
			switch input.Bucket {
			case 1, 10, 60, 300, 900, 3600:
			default:
				return nil, historyResult{}, fmt.Errorf("unsupported bucket interval")
			}
			out, err := readHistory(ctx, client, base, "telemetry/aggregate", input.historyInput, input.Bucket)
			return nil, out, err
		})
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusNoContent)
	})
	mux.Handle("/mcp", mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return server }, &mcp.StreamableHTTPOptions{Stateless: true, JSONResponse: true}))
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		host := r.Host
		if name, _, err := net.SplitHostPort(host); err == nil {
			host = name
		}
		if (host != "localhost" && host != "127.0.0.1") || r.Header.Get("Origin") != "" {
			http.Error(w, "local MCP clients only", http.StatusForbidden)
			return
		}
		mux.ServeHTTP(w, r)
	})
}

func main() {
	source := os.Getenv("MCP_API_URL")
	if source == "" {
		source = "http://localhost:8000"
	}
	base, err := url.Parse(source)
	if err != nil || base.Hostname() == "" || (base.Scheme != "http" && base.Scheme != "https") || base.User != nil || base.RawQuery != "" || base.Fragment != "" {
		log.Fatal("MCP_API_URL must be an HTTP(S) base URL without credentials, query or fragment")
	}
	addr := os.Getenv("MCP_LISTEN_ADDR")
	if addr == "" {
		addr = "127.0.0.1:8093"
	}
	srv := &http.Server{Addr: addr, Handler: handler(base), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 20 * time.Second, IdleTimeout: 30 * time.Second}
	log.Printf("Telemetry MCP server listening on %s", addr)
	log.Fatal(srv.ListenAndServe())
}
