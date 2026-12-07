package ingest

import (
	"fmt"
	"net/http"
	"strings"
	"sync"
	"sync/atomic"
)

// Stats exports bounded-cardinality Prometheus text without importing transport
// SDKs. Counters refer to this process, not deduplicated database rows.
type Stats struct {
	Received, Accepted, Rejected, Persisted atomic.Int64
	InsertFailures, AckFailures, Retries    atomic.Int64
	Pending                                 atomic.Int64
	mu                                      sync.RWMutex
	queue                                   <-chan Record
	flush                                   histogram
	lag                                     histogram
}
type histogram struct {
	mu      sync.Mutex
	count   uint64
	sum     float64
	buckets [8]uint64
}

var bounds = [8]float64{0.001, 0.01, 0.05, 0.1, 0.5, 1, 5, 30}

func (h *histogram) observe(value float64) {
	if value < 0 {
		value = 0
	}
	h.mu.Lock()
	defer h.mu.Unlock()
	h.count++
	h.sum += value
	for i, b := range bounds {
		if value <= b {
			h.buckets[i]++
		}
	}
}
func (h *histogram) write(b *strings.Builder, name string) {
	h.mu.Lock()
	defer h.mu.Unlock()
	fmt.Fprintf(b, "# TYPE %s histogram\n", name)
	for i, v := range bounds {
		fmt.Fprintf(b, "%s_bucket{le=\"%g\"} %d\n", name, v, h.buckets[i])
	}
	fmt.Fprintf(b, "%s_bucket{le=\"+Inf\"} %d\n%s_count %d\n%s_sum %g\n", name, h.count, name, h.count, name, h.sum)
}
func (s *Stats) setQueue(queue <-chan Record) {
	if s == nil {
		return
	}
	s.mu.Lock()
	s.queue = queue
	s.mu.Unlock()
}
func (s *Stats) QueueDepth() int { s.mu.RLock(); defer s.mu.RUnlock(); return len(s.queue) }
func (s *Stats) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	var b strings.Builder
	for _, c := range []struct {
		name  string
		value int64
	}{
		{"received_total", s.Received.Load()}, {"accepted_total", s.Accepted.Load()}, {"rejected_total", s.Rejected.Load()},
		{"persisted_total", s.Persisted.Load()}, {"insert_failures_total", s.InsertFailures.Load()}, {"ack_failures_total", s.AckFailures.Load()}, {"retries_total", s.Retries.Load()},
	} {
		fmt.Fprintf(&b, "# TYPE dc_ingest_%s counter\ndc_ingest_%s %d\n", c.name, c.name, c.value)
	}
	fmt.Fprintf(&b, "# TYPE dc_ingest_queue_depth gauge\ndc_ingest_queue_depth %d\n# TYPE dc_ingest_pending_rows gauge\ndc_ingest_pending_rows %d\n", s.QueueDepth(), s.Pending.Load())
	s.flush.write(&b, "dc_ingest_flush_duration_seconds")
	s.lag.write(&b, "dc_ingest_receive_lag_seconds")
	w.Header().Set("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
	fmt.Fprint(w, b.String())
}
