// Package alarmjournal folds committed alarm facts into occurrence state. It
// does not evaluate samples, decide who can acknowledge, or persist transitions.
package alarmjournal

import (
	"fmt"
	"strings"
	"time"
)

type Kind string

const (
	Activate Kind = "active"
	Clear    Kind = "clear"
	Ack      Kind = "ack"
)

type State string

const (
	ActiveUnacked State = "ActiveUnacked"
	ActiveAcked   State = "ActiveAcked"
	ClearUnacked  State = "ClearUnacked"
	ClearAcked    State = "ClearAcked"
)

// SourceKey distinguishes alarm definitions across sites/runs. Path includes
// the alarm name as well as the tag path; it is not a display label.
type SourceKey struct {
	Site  string
	RunID string
	Path  string
}

type Transition struct {
	ID           string
	OccurrenceID string
	Source       SourceKey
	Kind         Kind
	At           time.Time
	Actor        string // Required on ack, empty on activation and clear.
	Notes        string // Ack notes only; authorization and required-note rules are upstream.
}

type Occurrence struct {
	ID          string
	Source      SourceKey
	ActivatedAt time.Time
	ClearedAt   time.Time
	AckedAt     time.Time
	AckActor    string
	AckNotes    string
}

// State separates acknowledgement from the process condition. It has no
// implicit filtering or shelving policy.
func (o Occurrence) State() State {
	switch {
	case o.ClearedAt.IsZero() && o.AckedAt.IsZero():
		return ActiveUnacked
	case o.ClearedAt.IsZero():
		return ActiveAcked
	case o.AckedAt.IsZero():
		return ClearUnacked
	default:
		return ClearAcked
	}
}

// Project rebuilds occurrence state from transitions ordered by journal
// commit sequence, not by event timestamps. Exact redelivery of a transition
// ID is ignored; conflicting redelivery is an error. It returns no partial
// state on an invalid log. It does not append/persist/deduplicate writes.
func Project(journal []Transition) (map[string]Occurrence, error) {
	result := make(map[string]Occurrence)
	seen := make(map[string]Transition)
	active := make(map[SourceKey]string)
	for i, e := range journal {
		if err := e.validate(); err != nil {
			return nil, fmt.Errorf("transition %d: %w", i, err)
		}
		if previous, ok := seen[e.ID]; ok {
			if previous.equal(e) {
				continue
			}
			return nil, fmt.Errorf("transition %d: conflicting redelivery of %q", i, e.ID)
		}
		seen[e.ID] = e

		o, exists := result[e.OccurrenceID]
		if e.Kind == Activate {
			if exists || active[e.Source] != "" {
				return nil, fmt.Errorf("transition %d: activation reuses an occurrence or overlaps an active source", i)
			}
			active[e.Source] = e.OccurrenceID
			result[e.OccurrenceID] = Occurrence{ID: e.OccurrenceID, Source: e.Source, ActivatedAt: e.At}
			continue
		}
		if !exists || o.Source != e.Source {
			return nil, fmt.Errorf("transition %d: no matching occurrence for source and run", i)
		}
		switch e.Kind {
		case Clear:
			if !o.ClearedAt.IsZero() {
				return nil, fmt.Errorf("transition %d: repeated clear with a different transition ID", i)
			}
			o.ClearedAt = e.At
			delete(active, o.Source)
		case Ack:
			if !o.AckedAt.IsZero() {
				return nil, fmt.Errorf("transition %d: repeated acknowledgement with a different transition ID", i)
			}
			o.AckedAt, o.AckActor, o.AckNotes = e.At, e.Actor, e.Notes
		}
		result[e.OccurrenceID] = o
	}
	return result, nil
}

func (e Transition) validate() error {
	for _, value := range []string{e.ID, e.OccurrenceID, e.Source.Site, e.Source.RunID, e.Source.Path} {
		if strings.TrimSpace(value) == "" {
			return fmt.Errorf("missing transition, occurrence, site, run or definition identity")
		}
	}
	if e.At.IsZero() {
		return fmt.Errorf("missing transition timestamp")
	}
	switch e.Kind {
	case Activate, Clear:
		if e.Actor != "" || e.Notes != "" {
			return fmt.Errorf("ack fields are not valid on %s", e.Kind)
		}
	case Ack:
		if strings.TrimSpace(e.Actor) == "" {
			return fmt.Errorf("missing acknowledgement actor")
		}
	default:
		return fmt.Errorf("unknown transition kind %q", e.Kind)
	}
	return nil
}

func (e Transition) equal(other Transition) bool {
	t1, t2 := e.At, other.At
	e.At, other.At = time.Time{}, time.Time{}
	return e == other && t1.Equal(t2)
}
