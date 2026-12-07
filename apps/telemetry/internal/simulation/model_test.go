package simulation

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
	"time"
)

func metadata(t *testing.T) Metadata {
	t.Helper()
	c, err := Load("../../../api/app/config")
	if err != nil {
		t.Fatal(err)
	}
	return Metadata{RunID: "00000000-0000-0000-0000-000000000003", ModelVersion: Version, Seed: 42, Start: time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC), Step: 100 * time.Millisecond, Site: "DC-SJC-LAB", Root: "dc/telemetry", Inputs: c}
}
func TestReproducibleScheduledTrace(t *testing.T) {
	m := metadata(t)
	a, _ := New(m)
	b, _ := New(m)
	for _, e := range []*Engine{a, b} {
		if err := e.Schedule(10, Command{Action: "fault", Scenario: "cooling_degradation", Duration: 3 * time.Second}); err != nil {
			t.Fatal(err)
		}
		e.Schedule(35, Command{Action: "restore"})
	}
	for i := 0; i < 100; i++ {
		x, _ := a.FrameAt()
		y, _ := b.FrameAt()
		if !reflect.DeepEqual(x, y) {
			t.Fatalf("different frame %d", i)
		}
	}
}
func TestDifferentRunsSameProcessDifferentIdentity(t *testing.T) {
	m := metadata(t)
	a, _ := New(m)
	m.RunID, _ = NewRunID()
	b, _ := New(m)
	x, _ := a.FrameAt()
	y, _ := b.FrameAt()
	for i := range x.Samples {
		if x.Samples[i].Value != y.Samples[i].Value || x.Samples[i].SampleID == y.Samples[i].SampleID {
			t.Fatal("process/identity conflated")
		}
	}
}
func TestSpeedPauseStepAndStop(t *testing.T) {
	e, _ := New(metadata(t))
	if e.Apply(Command{Action: "step"}) == nil {
		t.Fatal("running step")
	}
	e.Apply(Command{Action: "pause"})
	e.Apply(Command{Action: "speed", Speed: 100})
	if e.Tick != 0 {
		t.Fatal("clock advanced by controls")
	}
	e.Apply(Command{Action: "step"})
	f, _ := e.FrameAt()
	if !e.Paused || e.Tick != 1 || !f.Samples[0].TS.Equal(e.Meta.Start) {
		t.Fatal("step time")
	}
	e.Apply(Command{Action: "resume"})
	f, _ = e.FrameAt()
	if !f.Samples[0].TS.Equal(e.Meta.Start.Add(e.Meta.Step)) {
		t.Fatal("speed changed process time")
	}
	e.Apply(Command{Action: "stop"})
	if _, err := e.FrameAt(); err == nil {
		t.Fatal("stopped frame")
	}
}
func TestFaultRestoreAndExpiry(t *testing.T) {
	e, _ := New(metadata(t))
	e.Apply(Command{Action: "fault", Scenario: "cooling_degradation", Duration: time.Second})
	f, _ := e.FrameAt()
	if f.Samples[0].Value != 25.6 {
		t.Fatal(f)
	}
	for i := 0; i < 10; i++ {
		e.FrameAt()
	}
	if e.Fault != nil {
		t.Fatal("no expiry")
	}
	e.Apply(Command{Action: "fault", Scenario: "cooling_degradation", Duration: time.Second})
	e.Apply(Command{Action: "restore"})
	if e.Fault != nil {
		t.Fatal("no restore")
	}
}
func TestIdentityADRVector(t *testing.T) {
	id, err := SampleID("00000000-0000-0000-0000-000000000003", "DC-SJC-LAB", "dc/telemetry/rack/rack-a01/rack_temp_c", 24)
	if err != nil || id != "796ad06b-0e67-5789-95c0-1ad8621e81d3" {
		t.Fatal(id, err)
	}
}
func TestSeedAndInputsAffectTrace(t *testing.T) {
	m := metadata(t)
	a, _ := New(m)
	m.Seed++
	b, _ := New(m)
	x, _ := a.FrameAt()
	y, _ := b.FrameAt()
	bx, _ := json.Marshal(x)
	by, _ := json.Marshal(y)
	if string(bx) == string(by) {
		t.Fatal("seed ignored")
	}
	m.Inputs.Baselines["rack|rack-a01|rack_temp_c"] = []float64{99}
	c, _ := New(m)
	z, _ := c.FrameAt()
	if z.Samples[0].Value != 99 {
		t.Fatal("snapshot ignored")
	}
}
func TestValidation(t *testing.T) {
	m := metadata(t)
	m.Step = 0
	if _, err := New(m); err == nil {
		t.Fatal("zero step")
	}
	e, _ := New(metadata(t))
	for _, c := range []Command{{Action: "speed", Speed: 0}, {Action: "fault", Scenario: "unknown", Duration: time.Second}, {Action: "fault", Scenario: "cooling_degradation"}, {Action: "unknown"}} {
		if e.Apply(c) == nil {
			t.Fatal(c)
		}
	}
	if e.Schedule(0, Command{Action: "pause"}) == nil {
		t.Fatal("pause schedule")
	}
}

func TestPythonControlledProfiles(t *testing.T) {
	b, err := os.ReadFile("../../../../docs/testing/m1b/python-profiles.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []struct {
		Scenario string `json:"scenario"`
		Tick     uint64 `json:"tick"`
		Points   []struct {
			AssetType string    `json:"asset_type"`
			AssetID   string    `json:"asset_id"`
			Metric    string    `json:"metric"`
			Value     float64   `json:"value"`
			Unit      string    `json:"unit"`
			TS        time.Time `json:"ts"`
		} `json:"points"`
	}
	if err = json.Unmarshal(b, &cases); err != nil {
		t.Fatal(err)
	}
	for _, c := range cases {
		m := metadata(t)
		m.Start = time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
		m.Step = time.Second
		for k, v := range m.Inputs.Baselines {
			m.Inputs.Baselines[k] = []float64{v[2]}
		}
		e, _ := New(m)
		if c.Scenario != "normal" {
			e.Apply(Command{Action: "fault", Scenario: c.Scenario, Duration: 100 * time.Second})
		}
		e.Tick = c.Tick
		f, err := e.FrameAt()
		if err != nil {
			t.Fatal(err)
		}
		for i, s := range f.Samples {
			p := c.Points[i]
			if s.AssetType != p.AssetType || s.AssetID != p.AssetID || s.Metric != p.Metric || s.Value != p.Value || s.Unit != p.Unit || !s.TS.Equal(p.TS) {
				t.Fatalf("%s tick %d tag %s: got %+v want %+v", c.Scenario, c.Tick, s.Metric, s, p)
			}
		}
	}
}

func TestIdentityUTF8AndLiteralEscapes(t *testing.T) {
	id, err := SampleID("00000000-0000-0000-0000-000000000003", "DC<&>", "dc/telemetry/é/ ", 7)
	if err != nil || id != "0672e663-32ee-5c1b-a7bd-625e2adf261d" {
		t.Fatal(id, err)
	}
	id, err = SampleID("00000000-0000-0000-0000-000000000003", "DC\\u003c", "tag/\"/\\u2028", 7)
	if err != nil || id != "2bc9b969-42a7-54e7-b04b-285f66660fd3" {
		t.Fatal(id, err)
	}
	id, err = SampleID("00000000-0000-0000-0000-000000000003", "DC\n\t", "path/\\", 7)
	if err != nil || id != "0be57735-e90e-54dd-8cab-be0570176b5c" {
		t.Fatal(id, err)
	}
}
