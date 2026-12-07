package simruntime

import (
	"context"
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/simulation"
)

func runner(t *testing.T) *Runner {
	t.Helper()
	inputs, err := simulation.Load("../../../../api/app/config")
	if err != nil {
		t.Fatal(err)
	}
	id, _ := simulation.NewRunID()
	m := simulation.Metadata{RunID: id, ModelVersion: simulation.Version, Seed: 12, Start: time.Now().UTC(), Step: 100 * time.Millisecond, Site: "test", Root: "dc/telemetry", Inputs: inputs}
	e, err := simulation.New(m)
	if err != nil {
		t.Fatal(err)
	}
	r, err := Create(t.TempDir(), m)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { r.Close("test") })
	return &Runner{Engine: e, Record: r}
}
func request(r *Runner, body string) int {
	w := httptest.NewRecorder()
	r.Handler().ServeHTTP(w, httptest.NewRequest("POST", "/commands", strings.NewReader(body)))
	return w.Code
}
func TestHTTPPauseStepSpeedLifecycle(t *testing.T) {
	r := runner(t)
	if request(r, `{"action":"step"}`) != 400 {
		t.Fatal("step running")
	}
	for _, c := range []string{`{"action":"pause"}`, `{"action":"speed","speed":100}`, `{"action":"step"}`} {
		if request(r, c) != 204 {
			t.Fatal(c)
		}
	}
	if !r.Engine.Paused || r.Engine.Tick != 1 {
		t.Fatal("step didn't remain paused")
	}
	b, _ := os.ReadFile(filepath.Join(r.Record.Dir, "frames.ndjson"))
	if strings.Count(string(b), "\n") != 1 {
		t.Fatal("wrong recorded frame count")
	}
	for _, body := range []string{`{"action":"speed","speed":0}`, `{"action":"stop","extra":1}`, `{"action":"pause"} {}`} {
		if request(r, body) != 400 {
			t.Fatal(body)
		}
	}
}
func TestPausedRunnerDoesNotAdvance(t *testing.T) {
	r := runner(t)
	r.Engine.Paused = true
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Millisecond)
	defer cancel()
	r.Run(ctx)
	if r.Engine.Tick != 0 {
		t.Fatal("paused advanced")
	}
}
func TestRuntimeLockExcludesCompetingProducers(t *testing.T) {
	dir := t.TempDir()
	a, err := Lock(dir)
	if err != nil {
		t.Fatal(err)
	}
	if b, err := Lock(dir); err == nil {
		b.Close()
		t.Fatal("second producer accepted")
	}
	a.Close()
	b, err := Lock(dir)
	if err != nil {
		t.Fatal("lock not released", err)
	}
	b.Close()
}
func TestRecordingExclusiveAndReplayInputs(t *testing.T) {
	r := runner(t)
	root := filepath.Dir(filepath.Dir(r.Record.Dir))
	if _, err := Create(root, r.Engine.Meta); err == nil {
		t.Fatal("overwrote run")
	}
	if err := r.frame(context.Background()); err != nil {
		t.Fatal(err)
	}
	var saved simulation.Metadata
	b, _ := os.ReadFile(filepath.Join(r.Record.Dir, "metadata.json"))
	if json.Unmarshal(b, &saved) != nil || saved.ModelVersion != simulation.Version || len(saved.Inputs.Order) != 26 {
		t.Fatal("missing snapshot")
	}
}

type eventSpy struct {
	transitions int
	reason      string
}

func (e *eventSpy) Transition(_ context.Context, _, _ *Control, reason string) error {
	e.transitions++
	e.reason = reason
	return nil
}
func TestLegacyControlRecordedAndReset(t *testing.T) {
	r := runner(t)
	r.ControlPath = filepath.Join(t.TempDir(), "control.json")
	events := &eventSpy{}
	r.Events = events
	c := Control{Scenario: "cooling_degradation", ID: "test", Correlation: "00000000-0000-0000-0000-000000000003", Duration: 5, Activated: time.Now(), Expires: time.Now().Add(5 * time.Second)}
	b, _ := json.Marshal(c)
	os.WriteFile(r.ControlPath, b, 0644)
	if err := r.control(context.Background()); err != nil {
		t.Fatal(err)
	}
	r.control(context.Background())
	if events.transitions != 1 || r.Engine.Fault == nil {
		t.Fatal("duplicate or missing command")
	}
	os.Remove(r.ControlPath)
	if err := r.control(context.Background()); err != nil {
		t.Fatal(err)
	}
	if r.Engine.Fault != nil || events.transitions != 2 || events.reason != "operator_reset" {
		t.Fatal("reset")
	}
}
func TestMalformedControlFailsClearly(t *testing.T) {
	r := runner(t)
	r.ControlPath = filepath.Join(t.TempDir(), "control.json")
	os.WriteFile(r.ControlPath, []byte(`{"scenario":`), 0644)
	if r.control(context.Background()) == nil {
		t.Fatal("malformed ignored")
	}
}
