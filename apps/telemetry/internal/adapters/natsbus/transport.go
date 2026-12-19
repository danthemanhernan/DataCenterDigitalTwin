// Package natsbus carries the existing telemetry envelope over Core NATS.
package natsbus

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"strings"
	"time"
	"unicode"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/ingest"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/simulation"
	"github.com/nats-io/nats.go"
)

func subject(route string) (string, error) {
	for _, part := range strings.Split(route, "/") {
		if part == "" || strings.ContainsAny(part, ".*>") || strings.ContainsFunc(part, unicode.IsSpace) {
			return "", fmt.Errorf("invalid Core NATS route %q", route)
		}
	}
	return strings.ReplaceAll(route, "/", "."), nil
}

func connect(broker, name string) (*nats.Conn, error) {
	return nats.Connect(broker, nats.Name(name), nats.Timeout(3*time.Second),
		nats.MaxReconnects(-1), nats.ReconnectWait(500*time.Millisecond), nats.ReconnectBufSize(-1),
		nats.DisconnectErrHandler(func(_ *nats.Conn, err error) {
			slog.Warn("NATS disconnected", "client", name, "error", err)
		}),
		nats.ReconnectHandler(func(_ *nats.Conn) {
			slog.Info("NATS reconnected", "client", name)
		}),
		nats.ErrorHandler(func(_ *nats.Conn, _ *nats.Subscription, err error) {
			slog.Warn("NATS delivery error", "client", name, "error", err)
		}))
}

type Source struct{ Broker, Root string }

func (s Source) Run(ctx context.Context, emit func(context.Context, ingest.Message) error) error {
	prefix, err := subject(s.Root)
	if err != nil {
		return err
	}
	conn, err := connect(s.Broker, "ingest")
	if err != nil {
		return err
	}
	defer conn.Close()
	sub, err := conn.SubscribeSync(prefix + ".*.*")
	if err != nil {
		return err
	}
	if err := sub.SetPendingLimits(4096, 8<<20); err != nil {
		return err
	}
	ready, stop := context.WithTimeout(ctx, 3*time.Second)
	err = conn.FlushWithContext(ready)
	stop()
	if err != nil {
		return err
	}
	slog.Info("NATS subscribed", "subject", prefix+".*.*")
	for {
		msg, err := sub.NextMsgWithContext(ctx)
		if err != nil {
			// The client reports dropped deliveries through its error handler.
			if errors.Is(err, nats.ErrSlowConsumer) {
				continue
			}
			return err
		}
		route := strings.ReplaceAll(msg.Subject, ".", "/")
		if err := emit(ctx, ingest.Message{
			Route: route, Payload: msg.Data, ReceivedAt: time.Now(), Source: "nats-ingest", Reject: ingest.LogRejected(route),
		}); err != nil {
			return err
		}
	}
}

type Publisher struct{ conn *nats.Conn }

func NewPublisher(broker, root string) (*Publisher, error) {
	if _, err := subject(root); err != nil {
		return nil, err
	}
	conn, err := connect(broker, "simulator")
	if err != nil {
		return nil, err
	}
	return &Publisher{conn: conn}, nil
}

func (p *Publisher) Close() { p.conn.Close() }

func (p *Publisher) Publish(ctx context.Context, frame simulation.Frame) error {
	if !p.conn.IsConnected() {
		// Core NATS deliberately does not queue simulator frames during outages.
		return nil
	}
	for _, sample := range frame.Samples {
		name, err := subject(strings.TrimSuffix(sample.TagPath, "/"+sample.Metric))
		if err != nil {
			return err
		}
		body, err := json.Marshal(sample)
		if err != nil {
			return err
		}
		if err := p.conn.Publish(name, body); err != nil {
			if !p.conn.IsConnected() || errors.Is(err, nats.ErrReconnectBufExceeded) {
				return nil
			}
			return err
		}
	}
	// Bound the wait for the broker. A flush confirms socket progress, not
	// subscriber delivery or a ClickHouse write.
	flush, stop := context.WithTimeout(ctx, time.Second)
	defer stop()
	if err := p.conn.FlushWithContext(flush); err != nil && ctx.Err() == nil {
		slog.Warn("NATS frame flush outcome unknown", "tick", frame.Tick, "error", err)
	}
	return ctx.Err()
}
