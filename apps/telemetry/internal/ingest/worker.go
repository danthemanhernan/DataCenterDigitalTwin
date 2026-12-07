package ingest

import (
	"context"
	"fmt"
	"log"
	"time"
)

type Sink interface {
	Insert(context.Context, []Row) error
}
type Worker struct {
	Sink            Sink
	BatchSize       int
	FlushInterval   time.Duration
	RetryInterval   time.Duration
	ShutdownTimeout time.Duration
}

// Run keeps a failed batch in memory and stops consuming the bounded input until it succeeds.
// Input must be closed only after all MQTT callbacks have stopped.
func (w Worker) Run(ctx context.Context, input <-chan Record) error {
	if w.Sink == nil || w.BatchSize < 1 || w.FlushInterval <= 0 || w.RetryInterval <= 0 || w.ShutdownTimeout <= 0 {
		return fmt.Errorf("invalid worker configuration")
	}
	ticker := time.NewTicker(w.FlushInterval)
	defer ticker.Stop()
	records := make([]Record, 0, w.BatchSize)
	var pending []Record
	retry := func(c context.Context, operation func() error) error {
		for {
			if err := c.Err(); err != nil {
				return err
			}
			if err := operation(); err != nil {
				log.Printf("delivery operation failed: %v", err)
				timer := time.NewTimer(w.RetryInterval)
				select {
				case <-c.Done():
					timer.Stop()
					return c.Err()
				case <-timer.C:
				}
			} else {
				return nil
			}
		}
	}
	settle := func(c context.Context) error {
		for len(pending) > 0 {
			if ack := pending[0].Ack; ack != nil {
				if err := retry(c, func() error { return ack(c) }); err != nil {
					return err
				}
			}
			pending = pending[1:]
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
		if err := retry(c, func() error {
			err := w.Sink.Insert(c, rows)
			if err != nil {
				log.Printf("insert failed; retaining %d rows: %v", len(rows), err)
			}
			return err
		}); err != nil {
			return err
		}
		// Keep settlement separate: an acknowledgement failure must not reinsert
		// an already persisted batch. Commit callbacks must themselves be idempotent.
		pending = records
		records = make([]Record, 0, w.BatchSize)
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
			if len(records) >= w.BatchSize {
				if err := flush(ctx); err != nil {
					return drain()
				}
			}
		case <-ticker.C:
			if err := flush(ctx); err != nil {
				return drain()
			}
		}
	}
}
