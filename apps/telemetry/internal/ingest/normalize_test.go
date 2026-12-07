package ingest

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
	"time"
)

func TestPythonParityFixtures(t *testing.T) {
	n, e := LoadNormalizer("../../../api/app/config", "DC-SJC-LAB")
	if e != nil {
		t.Fatal(e)
	}
	b, e := os.ReadFile("../../testdata/normalization.json")
	if e != nil {
		t.Fatal(e)
	}
	var cases []struct {
		Topic    string
		Payload  json.RawMessage
		Expected Row
	}
	if e = json.Unmarshal(b, &cases); e != nil {
		t.Fatal(e)
	}
	now := time.Date(2026, 12, 5, 12, 0, 1, 0, time.UTC)
	for _, c := range cases {
		r, e := n.Normalize(c.Topic, c.Payload, now)
		if e != nil {
			t.Fatal(e)
		}
		if !reflect.DeepEqual(r, c.Expected) {
			t.Fatalf("got %+v; want %+v", r, c.Expected)
		}
	}
}
func TestInvalidPackets(t *testing.T) {
	n := Normalizer{}
	for _, p := range []string{`null`, `[]`, `{`, `{"metric":"m","value":null}`, `{"metric":"m","value":"NaN"}`, `{"metric":"m","value":1,"ts":"yesterday"}`, `{"value":1}`} {
		if _, e := n.Normalize("dc/rack/a", []byte(p), time.Now()); e == nil {
			t.Errorf("accepted %s", p)
		}
	}
	if _, e := n.Normalize("bad", []byte(`{"metric":"m","value":1}`), time.Now()); e == nil {
		t.Fatal("accepted malformed topic")
	}
}
func TestMissingTimestampDefaults(t *testing.T) {
	now := time.Now()
	r, e := (Normalizer{}).Normalize("dc/rack/a", []byte(`{"metric":"m","value":1}`), now)
	if e != nil || r.TS != timestamp(now) || r.Quality != "good" {
		t.Fatalf("%+v %v", r, e)
	}
}

// TestM0GoldenCoolingFixtures binds the Go migration to the merged M0 contract,
// in addition to the earlier eight-packet edge/boundary fixture suite.
func TestM0GoldenCoolingFixtures(t *testing.T) {
	n, err := LoadNormalizer("../../../api/app/config", "DC-SJC-LAB")
	if err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile("../../../../docs/contracts/fixtures/cooling.json")
	if err != nil {
		t.Fatal(err)
	}
	var fixture struct {
		Samples []struct {
			Phase    string
			Topic    string
			Payload  json.RawMessage
			Expected Row
		}
	}
	if err = json.Unmarshal(data, &fixture); err != nil {
		t.Fatal(err)
	}
	if len(fixture.Samples) != 78 {
		t.Fatalf("expected 78 M0 samples, got %d", len(fixture.Samples))
	}
	for _, sample := range fixture.Samples {
		t.Run(sample.Phase+"/"+sample.Topic+"/"+sample.Expected.Metric, func(t *testing.T) {
			now, err := time.Parse(time.RFC3339Nano, sample.Expected.IngestedAt)
			if err != nil {
				t.Fatal(err)
			}
			source, err := time.Parse(time.RFC3339Nano, sample.Expected.TS)
			if err != nil {
				t.Fatal(err)
			}
			got, err := n.Normalize(sample.Topic, sample.Payload, now)
			if err != nil {
				t.Fatal(err)
			}
			want := sample.Expected
			want.TS = timestamp(source)
			want.IngestedAt = timestamp(now)
			if !reflect.DeepEqual(got, want) {
				t.Fatalf("got %+v; want %+v", got, want)
			}
		})
	}
}
