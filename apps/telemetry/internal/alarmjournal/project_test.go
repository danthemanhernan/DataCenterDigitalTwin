package alarmjournal

import (
	"strings"
	"testing"
	"time"
)

var source = SourceKey{Site: "train", RunID: "run-1", Path: "rack-01/temperature/high"}

func event(id, occurrence string, kind Kind) Transition {
	e := Transition{ID: id, OccurrenceID: occurrence, Source: source, Kind: kind, At: time.Unix(200, 0)}
	if kind == Ack {
		e.Actor, e.Notes = "operator", "investigating cooling"
	}
	return e
}

func checkStates(t *testing.T, journal []Transition, expected map[string]State) {
	t.Helper()
	got, err := Project(journal)
	if err != nil || len(got) != len(expected) {
		t.Fatalf("Project = %v, %v; want states %v", got, err, expected)
	}
	for id, state := range expected {
		if occurrence, ok := got[id]; !ok || occurrence.State() != state {
			t.Fatalf("occurrence %s = %+v (present=%t); want %s", id, occurrence, ok, state)
		}
	}
}

func TestAckWhileActiveAndThenClear(t *testing.T) {
	journal := []Transition{event("e1", "o1", Activate), event("e2", "o1", Ack), event("e3", "o1", Clear)}
	checkStates(t, journal[:1], map[string]State{"o1": ActiveUnacked})
	checkStates(t, journal[:2], map[string]State{"o1": ActiveAcked})
	checkStates(t, journal, map[string]State{"o1": ClearAcked})
	projection, _ := Project(journal)
	if got := projection["o1"]; got.AckActor != "operator" || got.AckNotes != "investigating cooling" {
		t.Fatalf("ack audit fields lost: %+v", got)
	}
}

func TestRetriggerBeforeAck(t *testing.T) {
	journal := []Transition{
		event("e1", "o1", Activate), event("e2", "o1", Clear),
		event("e3", "o2", Activate), event("e4", "o1", Ack),
	}
	checkStates(t, journal[:2], map[string]State{"o1": ClearUnacked})
	checkStates(t, journal[:3], map[string]State{"o1": ClearUnacked, "o2": ActiveUnacked})
	checkStates(t, journal, map[string]State{"o1": ClearAcked, "o2": ActiveUnacked})
}

func TestRedeliveryNormalizesTimeZoneAndDoesNotReopen(t *testing.T) {
	start, clear := event("e1", "o1", Activate), event("e2", "o1", Clear)
	retry := start
	retry.At = retry.At.In(time.FixedZone("different", 1800))
	checkStates(t, []Transition{start, clear, retry, clear}, map[string]State{"o1": ClearUnacked})
}

func TestSameAlarmPathAcrossRuns(t *testing.T) {
	older, newer := event("e1", "o1", Activate), event("e2", "o2", Activate)
	newer.Source.RunID = "run-2"
	checkStates(t, []Transition{older, newer}, map[string]State{"o1": ActiveUnacked, "o2": ActiveUnacked})
}

func TestInvalidJournal(t *testing.T) {
	activate := event("e1", "o1", Activate)
	wrongRun := event("e2", "o1", Clear)
	wrongRun.Source.RunID = "run-2"
	conflict := activate
	conflict.At = conflict.At.Add(time.Second)
	noActor := event("e2", "o1", Ack)
	noActor.Actor = ""
	for _, tc := range []struct {
		name, want string
		journal    []Transition
	}{
		{"wrong run", "no matching occurrence", []Transition{activate, wrongRun}},
		{"missing activation", "no matching occurrence", []Transition{event("e1", "o1", Clear)}},
		{"overlap", "overlaps an active source", []Transition{activate, event("e2", "o2", Activate)}},
		{"conflicting redelivery", "conflicting redelivery", []Transition{activate, conflict}},
		{"missing actor", "missing acknowledgement actor", []Transition{activate, noActor}},
		{"second ack", "repeated acknowledgement", []Transition{activate, event("e2", "o1", Ack), event("e3", "o1", Ack)}},
		{"second clear", "repeated clear", []Transition{activate, event("e2", "o1", Clear), event("e3", "o1", Clear)}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			got, err := Project(tc.journal)
			if got != nil || err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("Project = %v, %v; want no projection and %q", got, err, tc.want)
			}
		})
	}
}
