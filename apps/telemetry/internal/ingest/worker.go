package ingest

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"time"
)

type Sink interface {
	Insert(context.Context, []Row) error
}
type Worker struct {
	Sink             Sink
	BatchSize        int
	FlushInterval    time.Duration
	RetryInterval    time.Duration
	RetryMaxInterval time.Duration
	RetryMaxAttempts int
	Stats            *Stats
	ShutdownTimeout  time.Duration
}

func (w Worker) Validate() error {
	if w.Sink == nil || w.BatchSize < 1 || w.FlushInterval <= 0 || w.RetryInterval <= 0 || w.ShutdownTimeout <= 0 {
		return fmt.Errorf("invalid worker configuration")
	}
	if w.RetryMaxInterval != 0 && w.RetryMaxInterval < w.RetryInterval || w.RetryMaxAttempts < 0 {
		return fmt.Errorf("invalid retry policy")
	}
	return nil
}

// Run keeps a failed batch in memory and stops consuming the bounded input until it succeeds.
// Input must be closed only after all MQTT callbacks have stopped.
func (w Worker) Run(ctx context.Context, input <-chan Record) error {
	if err := w.Validate(); err != nil {
		return err
	}
	ticker := time.NewTicker(w.FlushInterval)
	defer ticker.Stop()
	records := make([]Record, 0, w.BatchSize)
	var pending []Record
	maximum := w.RetryMaxInterval
	if maximum == 0 {
		maximum = w.RetryInterval
	}
	policy := RetryPolicy{Initial: w.RetryInterval, Maximum: maximum, Attempts: w.RetryMaxAttempts}
	retry := func(c context.Context, operation string, fn func() error) error {
		return policy.run(c, operation, w.Stats, fn)
	}
	updatePending := func() {
		if w.Stats != nil {
			w.Stats.Pending.Store(int64(len(records) + len(pending)))
		}
	}
	defer func() {
		if len(records)+len(pending) > 0 {
			slog.Error("worker stopped with unsettled rows", "unsettled_rows", len(records)+len(pending), "queued_rows", len(input))
		}
	}()
	settle := func(c context.Context) error {
		for len(pending) > 0 {
			if ack := pending[0].Ack; ack != nil {
				if err := retry(c, "ack", func() error {
					err := ack(c)
					if err != nil && w.Stats != nil {
						w.Stats.AckFailures.Add(1)
					}
					return err
				}); err != nil {
					return err
				}
			}
			pending = pending[1:]
			updatePending()
		}
		return nil
	}
	flush := func(c context.Context) error {
		if err := settle(c); err != nil {
			return err
		}
		if len(records) == 0 {
			return nil
		}
		rows := make([]Row, len(records))
		for i, r := range records {
			rows[i] = r.Row
		}
		if err := retry(c, "insert", func() error {
			started := time.Now()
			err := w.Sink.Insert(c, rows)
			if w.Stats != nil {
				w.Stats.flush.observe(time.Since(started).Seconds())
				if err != nil {
					w.Stats.InsertFailures.Add(1)
				}
			}
			if err != nil {
				slog.Warn("insert failed; retaining batch", "rows", len(rows), "error", err)
			}
			return err
		}); err != nil {
			return err
		}
		// Keep settlement separate: an acknowledgement failure must not reinsert
		// an already persisted batch. Commit callbacks must themselves be idempotent.
		if w.Stats != nil {
			w.Stats.Persisted.Add(int64(len(rows)))
		}
		slog.Info("batch persisted", "rows", len(rows))
		pending = records
		records = make([]Record, 0, w.BatchSize)
		updatePending()
		return settle(c)
	}
	drain := func() error {
		shutdown, cancel := context.WithTimeout(context.Background(), w.ShutdownTimeout)
		defer cancel()
		// Callback producers have been stopped by the caller before input closes.
		for {
			select {
			case row, ok := <-input:
				if !ok {
					return flush(shutdown)
				}
				records = append(records, row)
				updatePending()
				if len(records) >= w.BatchSize {
					if err := flush(shutdown); err != nil {
						return err
					}
				}
			case <-shutdown.Done():
				return shutdown.Err()
			}
		}
	}
	for {
		select {
		case <-ctx.Done():
			return drain()
		case row, ok := <-input:
			if !ok {
				return drain()
			}
			records = append(records, row)
			updatePending()
			if len(records) >= w.BatchSize {
				if err := flush(ctx); err != nil {
					if errors.Is(err, ErrRetryExhausted) {
						return err
					}
					return drain()
				}
			}
		case <-ticker.C:
			if err := flush(ctx); err != nil {
				if errors.Is(err, ErrRetryExhausted) {
					return err
				}
				return drain()
			}
		}
	}
}
