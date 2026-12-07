package ingest

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"time"
)

var ErrRetryExhausted = errors.New("retry attempts exhausted")

type RetryPolicy struct {
	Initial, Maximum time.Duration
	// Zero retries until cancellation; positive values cap total attempts.
	Attempts int
}

func (p RetryPolicy) delay(failures int) time.Duration {
	delay := p.Initial
	for i := 1; i < failures && delay < p.Maximum; i++ {
		if delay > p.Maximum/2 {
			return p.Maximum
		}
		delay *= 2
	}
	if delay > p.Maximum {
		return p.Maximum
	}
	return delay
}
func (p RetryPolicy) run(ctx context.Context, operation string, stats *Stats, fn func() error) error {
	for attempt := 1; ; attempt++ {
		if err := ctx.Err(); err != nil {
			return err
		}
		err := fn()
		if err == nil {
			return nil
		}
		if p.Attempts > 0 && attempt >= p.Attempts {
			return fmt.Errorf("%w: %s after %d attempts: %v", ErrRetryExhausted, operation, attempt, err)
		}
		delay := p.delay(attempt)
		if stats != nil {
			stats.Retries.Add(1)
		}
		slog.Warn("delivery retry scheduled", "operation", operation, "attempt", attempt, "delay_seconds", delay.Seconds(), "error", err)
		timer := time.NewTimer(delay)
		select {
		case <-ctx.Done():
			timer.Stop()
			return ctx.Err()
		case <-timer.C:
		}
	}
}
