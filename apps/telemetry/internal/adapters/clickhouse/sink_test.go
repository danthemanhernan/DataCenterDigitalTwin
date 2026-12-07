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
