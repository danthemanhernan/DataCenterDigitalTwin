package simruntime

import (
	"context"
	"encoding/json"
	"fmt"
	"log/slog"
	"strings"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/simulation"
	paho "github.com/eclipse/paho.mqtt.golang"
)

type MQTT struct{ Client paho.Client }

func Connect(ctx context.Context, broker, run string) (*MQTT, error) {
	opts := paho.NewClientOptions().AddBroker(broker).SetClientID("dc-simulator-" + run).SetCleanSession(true).SetAutoReconnect(true).SetConnectTimeout(5 * time.Second).SetWriteTimeout(5 * time.Second)
	opts.OnConnectionLost = func(_ paho.Client, e error) {
		slog.Warn("simulator MQTT disconnected; QoS 0 loss possible", "error", e)
	}
	c := paho.NewClient(opts)
	m := &MQTT{c}
	if err := wait(ctx, c.Connect()); err != nil {
		c.Disconnect(0)
		return nil, err
	}
	return m, nil
}
func wait(ctx context.Context, t paho.Token) error {
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-time.After(10 * time.Second):
		return fmt.Errorf("MQTT operation timeout")
	case <-t.Done():
		return t.Error()
	}
}
func (m *MQTT) Publish(ctx context.Context, f simulation.Frame) error {
	if !m.Client.IsConnectionOpen() {
		slog.Warn("simulator frame not published while MQTT disconnected", "tick", f.Tick)
		return nil
	}
	for _, s := range f.Samples {
		b, err := json.Marshal(s)
		if err != nil {
			return err
		}
		topic := strings.TrimSuffix(s.TagPath, "/"+s.Metric)
		if err = wait(ctx, m.Client.Publish(topic, 0, false, b)); err != nil {
			return err
		}
	}
	return nil
}
