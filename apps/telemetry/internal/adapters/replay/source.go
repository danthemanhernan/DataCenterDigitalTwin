// Package replay supplies broker-independent NDJSON input for testing and replay.
package replay

import (
	"bufio"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"os"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/ingest"
)

// Each line contains {"route":"dc/telemetry/rack/rack-a01","payload":{...}}.
// EOF drains the pipeline. This is a finite file adapter, not a durable consumer.
type Source struct{ Path string }

func (s Source) Run(ctx context.Context, emit func(context.Context, ingest.Message) error) error {
	f, err := os.Open(s.Path)
	if err != nil {
		return err
	}
	defer f.Close()
	return Read(ctx, f, emit)
}
func Read(ctx context.Context, r io.Reader, emit func(context.Context, ingest.Message) error) error {
	scanner := bufio.NewScanner(r)
	scanner.Buffer(make([]byte, 4096), 1024*1024)
	for line := 1; scanner.Scan(); line++ {
		if err := ctx.Err(); err != nil {
			return err
		}
		var packet struct {
			Route   string          `json:"route"`
			Payload json.RawMessage `json:"payload"`
		}
		if err := json.Unmarshal(scanner.Bytes(), &packet); err != nil {
			return fmt.Errorf("replay line %d: %w", line, err)
		}
		if err := emit(ctx, ingest.Message{Route: packet.Route, Payload: packet.Payload, Source: "replay-ingest"}); err != nil {
			return fmt.Errorf("replay line %d: %w", line, err)
		}
	}
	return scanner.Err()
}
