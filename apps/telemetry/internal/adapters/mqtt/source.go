// Package mqtt adapts the legacy, lossy QoS 0 device stream to the ingest port.
package mqtt

import (
	"context"
	"log/slog"
	"sync"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/ingest"
	paho "github.com/eclipse/paho.mqtt.golang"
)

type Source struct{ Broker, ClientID, Topic string }

func (s Source) Run(ctx context.Context, emit func(context.Context, ingest.Message) error) error {
	var mu sync.Mutex
	var callbacks sync.WaitGroup
	stopping := false
	opts := paho.NewClientOptions().AddBroker(s.Broker).SetClientID(s.ClientID).
		SetAutoReconnect(true).SetConnectRetry(true).SetOrderMatters(true)
	opts.OnConnect = func(c paho.Client) {
		token := c.Subscribe(s.Topic, 0, nil)
		go func() {
			token.Wait()
			if token.Error() != nil {
				slog.Error("MQTT subscribe failed", "error", token.Error())
			} else {
				slog.Info("MQTT subscribed", "topic", s.Topic)
			}
		}()
	}
	opts.OnConnectionLost = func(_ paho.Client, err error) { slog.Warn("MQTT disconnected", "error", err) }
	opts.SetDefaultPublishHandler(func(_ paho.Client, m paho.Message) {
		mu.Lock()
		if stopping {
			mu.Unlock()
			return
		}
		callbacks.Add(1)
		mu.Unlock()
		defer callbacks.Done()
		msg := ingest.Message{Route: m.Topic(), Payload: m.Payload(), ReceivedAt: time.Now(), Source: "mqtt-ingest", Reject: ingest.LogRejected(m.Topic())}
		if err := emit(ctx, msg); err != nil && ctx.Err() == nil {
			slog.Warn("MQTT emit failed", "error", err)
		}
	})
	client := paho.NewClient(opts)
	client.Connect()
	<-ctx.Done()
	mu.Lock()
	stopping = true
	mu.Unlock()
	client.Disconnect(250)
	callbacks.Wait()
	return ctx.Err()
}
