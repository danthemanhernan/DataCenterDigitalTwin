package ingest

import (
	"context"
	"errors"
	"reflect"
	"sync"
	"testing"
	"time"
)

type fakeSink struct {
	mu       sync.Mutex
	fail     int
	attempts [][]Row
	inserted chan []Row
}

func (s *fakeSink) Insert(ctx context.Context, r []Row) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.attempts = append(s.attempts, append([]Row(nil), r...))
	if s.fail > 0 {
		s.fail--
		return errors.New("offline")
	}
	select {
	case s.inserted <- append([]Row(nil), r...):
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}
func worker(s Sink) Worker {
	return Worker{Sink: s, BatchSize: 2, FlushInterval: 20 * time.Millisecond, RetryInterval: time.Millisecond, ShutdownTimeout: time.Second}
}
func receive(t *testing.T, ch <-chan []Row) []Row {
	t.Helper()
	select {
	case r := <-ch:
		return r
	case <-time.After(2 * time.Second):
		t.Fatal("flush timed out")
		return nil
	}
}
func TestIdleFlushAndRecovery(t *testing.T) {
	s := &fakeSink{fail: 2, inserted: make(chan []Row, 4)}
	ch := make(chan Record, 2)
	done := make(chan error, 1)
	go func() { done <- worker(s).Run(context.Background(), ch) }()
	ch <- Record{Row: Row{Value: 1}}
	got := receive(t, s.inserted)
	if len(got) != 1 || got[0].Value != 1 {
		t.Fatal(got)
	}
	close(ch)
	if e := <-done; e != nil {
		t.Fatal(e)
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if len(s.attempts) != 3 || !reflect.DeepEqual(s.attempts[0], s.attempts[2]) {
		t.Fatal(s.attempts)
	}
}
func TestBatchAndShutdownDrain(t *testing.T) {
	s := &fakeSink{inserted: make(chan []Row, 4)}
	ch := make(chan Record, 4)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	w := worker(s)
	w.FlushInterval = time.Hour
	go func() { done <- w.Run(ctx, ch) }()
	ch <- Record{Row: Row{Value: 1}}
	ch <- Record{Row: Row{Value: 2}}
	if got := receive(t, s.inserted); len(got) != 2 {
		t.Fatal(got)
	}
	ch <- Record{Row: Row{Value: 3}}
	close(ch)
	cancel()
	if e := <-done; e != nil {
		t.Fatal(e)
	}
	if got := receive(t, s.inserted); len(got) != 1 || got[0].Value != 3 {
		t.Fatal(got)
	}
}

type blockedSink struct{}

func (blockedSink) Insert(ctx context.Context, _ []Row) error { <-ctx.Done(); return ctx.Err() }
func TestBoundedBackpressureAndShutdownDeadline(t *testing.T) {
	ch := make(chan Record, 1)
	ctx, cancel := context.WithCancel(context.Background())
	w := worker(blockedSink{})
	w.BatchSize = 1
	w.ShutdownTimeout = 20 * time.Millisecond
	done := make(chan error, 1)
	go func() { done <- w.Run(ctx, ch) }()
	ch <- Record{}
	ch <- Record{}
	select {
	case ch <- Record{}:
		t.Fatal("queue exceeded bound")
	default:
	}
	close(ch)
	cancel()
	select {
	case e := <-done:
		if e == nil {
			t.Fatal("expected unflushed shutdown error")
		}
	case <-time.After(time.Second):
		t.Fatal("shutdown hung")
	}
}

func TestShutdownRetriesAckWithoutReinserting(t *testing.T) {
	s := &fakeSink{inserted: make(chan []Row, 4)}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	ch := make(chan Record, 1)
	acknowledgements := 0
	ch <- Record{Row: Row{Value: 1}, Ack: func(c context.Context) error {
		acknowledgements++
		if acknowledgements == 1 {
			cancel()
			return c.Err()
		}
		if c.Err() != nil {
			t.Error("shutdown settlement used canceled context")
		}
		return nil
	}}
	close(ch)
	w := worker(s)
	w.BatchSize = 1
	if err := w.Run(ctx, ch); err != nil {
		t.Fatal(err)
	}
	if len(s.attempts) != 1 || acknowledgements != 2 {
		t.Fatalf("inserts %d acks %d", len(s.attempts), acknowledgements)
	}
}
