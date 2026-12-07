package clickhouse

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/ingest"
)

func TestClickHouseRequest(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		user, pass, ok := r.BasicAuth()
		if !ok || user != "u" || pass != "p" {
			t.Error("missing auth")
		}
		q := r.URL.Query()
		if q.Get("database") != "dc_twin" || !strings.Contains(q.Get("query"), "wait_for_async_insert=1") {
			t.Error(q)
		}
		b, _ := io.ReadAll(r.Body)
		if !strings.Contains(string(b), `"source_topic":"dc/rack/a"`) {
			t.Error(string(b))
		}
		w.WriteHeader(503)
	}))
	defer server.Close()
	s := Sink{URL: server.URL, Database: "dc_twin", Table: "telemetry_go_shadow", User: "u", Password: "p", Client: server.Client()}
	if e := s.Insert(context.Background(), []ingest.Row{{SourceTopic: "dc/rack/a"}}); e == nil {
		t.Fatal("ignored server failure")
	}
	s.Table = "x; DROP TABLE telemetry_raw"
	if e := s.Insert(context.Background(), []ingest.Row{{}}); e == nil {
		t.Fatal("accepted unsafe identifier")
	}
}

func TestVersionedShadowMigrationProtectsProduction(t *testing.T) {
	calls := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		query := r.URL.Query().Get("query")
		if !strings.Contains(query, "migration 001") || !strings.Contains(query, "CREATE TABLE IF NOT EXISTS telemetry_go_shadow AS telemetry_raw") {
			t.Error(query)
		}
	}))
	defer server.Close()
	s := Sink{URL: server.URL, Database: "dc_twin", Table: "telemetry_go_shadow", Client: server.Client()}
	for i := 0; i < 2; i++ {
		if err := s.EnsureShadow(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	s.Table = "telemetry_raw"
	if err := s.EnsureShadow(context.Background()); err == nil {
		t.Fatal("allowed production migration")
	}
	if calls != 2 {
		t.Fatal(calls)
	}
}
