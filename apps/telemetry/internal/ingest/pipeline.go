package ingest

import (
	"context"
	"errors"
	"fmt"
	"io"
	"log"
	"time"
)

// Message is the protocol-neutral input contract. Route identifies the telemetry
// asset (currently a slash-separated path); it need not be a broker topic.
// Ack runs only after the batch has persisted. Reject handles invalid payloads.
// Adapters own delivery IDs, offset ordering, retries and dead-letter policies.
type Message struct {
	Route      string
	Payload    []byte
	ReceivedAt time.Time
	Source     string
	Ack        func(context.Context) error
	Reject     func(context.Context, error) error
}

// Source must stop all Emit calls before Run returns. Emit returning nil means
// queued, not persisted: durable adapters must use Message.Ack for commits.
// Emit may block for backpressure. On cancellation, unacknowledged messages must
// be left for redelivery by protocols that support it.
type Source interface {
	Run(context.Context, func(context.Context, Message) error) error
}

type Record struct {
	Row Row
	Ack func(context.Context) error
}

// Decoder isolates the wire schema from both the transport and storage adapters.
type Decoder interface{ Decode(Message) (Row, error) }
type TelemetryJSONDecoder struct{ Normalizer Normalizer }

func (d TelemetryJSONDecoder) Decode(m Message) (Row, error) {
	now := m.ReceivedAt
	if now.IsZero() {
		now = time.Now()
	}
	row, err := d.Normalizer.Normalize(m.Route, m.Payload, now)
	if m.Source != "" {
		row.Source = m.Source
	}
	return row, err
}

type Pipeline struct {
	Source    Source
	Decoder   Decoder
	Worker    Worker
	QueueSize int
}

func (p Pipeline) Run(ctx context.Context) (runErr error) {
	if p.Source == nil || p.Decoder == nil || p.Worker.Sink == nil || p.QueueSize < 1 {
		return fmt.Errorf("source, decoder, sink and positive queue size are required")
	}
	// Sources with durable settlement should implement io.Closer, keep their
	// commit connection open when Run stops fetching, and close it only here.
	if closer, ok := p.Source.(io.Closer); ok {
		defer func() { runErr = errors.Join(runErr, closer.Close()) }()
	}
	sourceCtx, cancel := context.WithCancel(ctx)
	defer cancel()
	input := make(chan Record, p.QueueSize)
	sourceDone := make(chan error, 1)
	go func() {
		defer close(input)
		sourceDone <- p.Source.Run(sourceCtx, func(c context.Context, m Message) error {
			row, err := p.Decoder.Decode(m)
			if err != nil {
				if m.Reject != nil {
					return m.Reject(c, err)
				}
				// No rejection policy means fail the source, leaving durable messages unacked.
				return fmt.Errorf("invalid message on %s: %w", m.Route, err)
			}
			select {
			case input <- Record{Row: row, Ack: m.Ack}:
				return nil
			case <-c.Done():
				return c.Err()
			}
		})
	}()
	workerErr := p.Worker.Run(ctx, input)
	cancel()
	sourceErr := <-sourceDone
	if workerErr != nil {
		return workerErr
	}
	if sourceErr != nil && !errors.Is(sourceErr, context.Canceled) {
		return sourceErr
	}
	return nil
}

// LogRejected is appropriate for lossy inputs, such as the legacy QoS 0 MQTT
// stream. Durable adapters should provide an explicit reject/dead-letter policy.
func LogRejected(route string) func(context.Context, error) error {
	return func(_ context.Context, err error) error {
		log.Printf("rejected packet on %s: %v", route, err)
		return nil
	}
}
