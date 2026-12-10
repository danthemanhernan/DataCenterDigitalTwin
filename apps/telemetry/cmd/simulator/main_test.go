package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/adapters/simruntime"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/simulation"
)

func TestReplaySavedRunAndRejectCorruption(t *testing.T) {
	inputs, err := simulation.Load("../../../api/app/config")
	if err != nil {
		t.Fatal(err)
	}
	id, _ := simulation.NewRunID()
	m := simulation.Metadata{RunID: id, ModelVersion: simulation.Version, Seed: 13, Start: time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC), Step: time.Second, Site: "test", Root: "dc/telemetry", Inputs: inputs}
	engine, _ := simulation.New(m)
	record, err := simruntime.Create(t.TempDir(), m)
	if err != nil {
		t.Fatal(err)
	}
	var expected bytes.Buffer
	for i := 0; i < 3; i++ {
		f, _ := engine.FrameAt()
		record.Frame(f)
		json.NewEncoder(&expected).Encode(f)
	}
	if replayRun(record.Dir, &bytes.Buffer{}) == nil {
		t.Fatal("unfinalized record accepted")
	}
	record.Close("completed")
	var actual bytes.Buffer
	if err = replayRun(record.Dir, &actual); err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(expected.Bytes(), actual.Bytes()) {
		t.Fatal("replay changed sample")
	}
	p := filepath.Join(record.Dir, "frames.ndjson")
	f, _ := os.OpenFile(p, os.O_APPEND|os.O_WRONLY, 0644)
	f.WriteString(`{"tick":`)
	f.Close()
	if replayRun(record.Dir, &bytes.Buffer{}) == nil {
		t.Fatal("corrupt prefix silently accepted")
	}
}
