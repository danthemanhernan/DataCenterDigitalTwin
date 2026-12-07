package ingest

import (
	"context"
	"errors"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestRetryBackoffBounds(t *testing.T) {
	p := RetryPolicy{Initial: time.Second, Maximum: 5 * time.Second}
	for i, want := range []time.Duration{time.Second, 2 * time.Second, 4 * time.Second, 5 * time.Second, 5 * time.Second} {
		if got := p.delay(i + 1); got != want {
			t.Fatalf("%d: %s want %s", i, got, want)
		}
	}
}
func TestRetryAttemptLimitAndCancellation(t *testing.T) {
	calls := 0
	p := RetryPolicy{Initial: time.Millisecond, Maximum: 2 * time.Millisecond, Attempts: 3}
	err := p.run(context.Background(), "test", nil, func() error { calls++; return errors.New("offline") })
	if !errors.Is(err, ErrRetryExhausted) || calls != 3 {
		t.Fatalf("%v calls=%d", err, calls)
	}
	ctx, cancel := context.WithCancel(context.Background())
	p.Attempts = 0
	p.Initial = time.Hour
	p.Maximum = time.Hour
	started := time.Now()
	err = p.run(ctx, "test", nil, func() error { cancel(); return errors.New("offline") })
	if !errors.Is(err, context.Canceled) || time.Since(started) > time.Second {
		t.Fatal(err)
	}
}
func TestMetricsAreBoundedAndConcurrent(t *testing.T) {
	s := &Stats{}
	queue := make(chan Record, 2)
	queue <- Record{}
	s.setQueue(queue)
	done := make(chan struct{})
	go func() {
		for i := 0; i < 100; i++ {
			s.Received.Add(1)
			s.flush.observe(0.02)
			s.lag.observe(0.001)
		}
		close(done)
	}()
	for i := 0; i < 100; i++ {
		r := httptest.NewRecorder()
		s.ServeHTTP(r, httptest.NewRequest("GET", "/metrics", nil))
		if !strings.Contains(r.Body.String(), "dc_ingest_queue_depth 1") {
			t.Fatal(r.Body.String())
		}
	}
	<-done
	r := httptest.NewRecorder()
	s.ServeHTTP(r, httptest.NewRequest("GET", "/metrics", nil))
	if !strings.Contains(r.Body.String(), "dc_ingest_received_total 100") || !strings.Contains(r.Body.String(), "dc_ingest_flush_duration_seconds_count 100") {
		t.Fatal(r.Body.String())
	}
}
func TestRetryExhaustionIsExplicitAndDoesNotAck(t *testing.T) {
	s := &fakeSink{fail: 10, inserted: make(chan []Row, 1)}
	w := worker(s)
	w.BatchSize = 1
	w.RetryMaxAttempts = 2
	acked := false
	input := make(chan Record, 1)
	input <- Record{Ack: func(context.Context) error { acked = true; return nil }}
	close(input)
	err := w.Run(context.Background(), input)
	if !errors.Is(err, ErrRetryExhausted) || acked || len(s.attempts) != 2 {
		t.Fatalf("%v ack=%v attempts=%d", err, acked, len(s.attempts))
	}
}
