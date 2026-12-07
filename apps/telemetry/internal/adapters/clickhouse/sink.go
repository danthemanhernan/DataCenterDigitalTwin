package clickhouse

import (
	"bytes"
	"context"
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"strconv"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/ingest"
)

//go:embed migrations/001_shadow.sql
var shadowMigration string

var identifier = regexp.MustCompile(`^[a-zA-Z_][a-zA-Z0-9_]*$`)

type Sink struct {
	AsyncInsert                          bool
	URL, Database, Table, User, Password string
	Client                               *http.Client
}

func (s Sink) request(ctx context.Context, query string, body []byte) error {
	if !identifier.MatchString(s.Database) || !identifier.MatchString(s.Table) {
		return fmt.Errorf("invalid database or table identifier")
	}
	u, err := url.Parse(s.URL)
	if err != nil {
		return err
	}
	q := u.Query()
	q.Set("database", s.Database)
	q.Set("query", query)
	u.RawQuery = q.Encode()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, u.String(), bytes.NewReader(body))
	if err != nil {
		return err
	}
	req.SetBasicAuth(s.User, s.Password)
	resp, err := s.Client.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	b, err := io.ReadAll(io.LimitReader(resp.Body, 4096))
	if err != nil {
		return err
	}
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("ClickHouse HTTP %d: %s", resp.StatusCode, b)
	}
	return nil
}
func (s Sink) EnsureShadow(ctx context.Context) error {
	if s.Table == "telemetry_raw" {
		return fmt.Errorf("shadow migration cannot target production telemetry_raw")
	}
	return s.request(ctx, fmt.Sprintf(shadowMigration, s.Table), nil)
}
func (s Sink) Insert(ctx context.Context, rows []ingest.Row) error {
	if len(rows) == 0 {
		return nil
	}
	var b bytes.Buffer
	e := json.NewEncoder(&b)
	for _, r := range rows {
		if err := e.Encode(r); err != nil {
			return err
		}
	}
	return s.request(ctx, "INSERT INTO "+s.Table+" SETTINGS async_insert="+strconv.FormatBool(s.AsyncInsert)+", wait_for_async_insert=1 FORMAT JSONEachRow", b.Bytes())
}
