package main

import (
	"encoding/json"
	"testing"
	"time"
)

func TestTelemetryTimestamps(t *testing.T) {
	want := time.Date(2026, 1, 4, 12, 0, 0, 985000000, time.UTC)
	for _, wire := range []string{
		`"2026-01-04T12:00:00.985000"`,
		`"2026-01-04T06:00:00.985000-06:00"`,
	} {
		var got utcTime
		if err := json.Unmarshal([]byte(wire), &got); err != nil || !got.Equal(want) {
			t.Fatalf("decoded %s as %v, error %v", wire, got.Time, err)
		}
	}
}

func TestRankRequiresRecoveryCoverage(t *testing.T) {
	start := time.Date(2026, 1, 4, 12, 0, 0, 0, time.UTC)
	var rows []row
	for second := range 15 {
		rows = append(rows, row{
			Bucket:  utcTime{start.Add(time.Duration(second) * time.Second)},
			Asset:   "hvac-1",
			Unit:    "C",
			Average: 20,
			Maximum: 20,
			Samples: 10,
		})
	}
	if ranked := rank(rows, start, 5, "C"); len(ranked) != 1 {
		t.Fatalf("expected one candidate with complete coverage, got %v", ranked)
	}
	if ranked := rank(rows[:13], start, 5, "C"); len(ranked) != 0 {
		t.Fatalf("a candidate with missing recovery buckets was selected: %v", ranked)
	}
}
