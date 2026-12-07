package main

import (
	"context"
	"fmt"
	"log"
	"math"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/adapters/clickhouse"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/adapters/mqtt"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/adapters/replay"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/ingest"
)

func env(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}
func positive(k, d string) float64 {
	v, e := strconv.ParseFloat(env(k, d), 64)
	if e != nil || v <= 0 || math.IsNaN(v) || math.IsInf(v, 0) {
		log.Fatalf("%s must be positive", k)
	}
	return v
}
func count(k, d string) int {
	v := positive(k, d)
	if v < 1 || v > 1000000 || math.Trunc(v) != v {
		log.Fatalf("%s must be an integer between 1 and 1000000", k)
	}
	return int(v)
}
func main() {
	if err := run(); err != nil {
		log.Fatal(err)
	}
}
func run() error {
	n, err := ingest.LoadNormalizer(env("TELEMETRY_CONFIG_DIR", "../api/app/config"), env("SITE_NAME", "DC-SJC-LAB"))
	if err != nil {
		return err
	}
	async, err := strconv.ParseBool(env("CLICKHOUSE_ASYNC_INSERT", "true"))
	if err != nil {
		return fmt.Errorf("CLICKHOUSE_ASYNC_INSERT: %w", err)
	}
	sink := clickhouse.Sink{AsyncInsert: async, URL: fmt.Sprintf("http://%s:%s", env("CLICKHOUSE_HOST", "localhost"), env("CLICKHOUSE_PORT", "8123")), Database: env("CLICKHOUSE_DATABASE", "dc_twin"), Table: env("CLICKHOUSE_TABLE", "telemetry_go_shadow"), User: env("CLICKHOUSE_USER", "default"), Password: os.Getenv("CLICKHOUSE_PASSWORD"), Client: &http.Client{Timeout: 15 * time.Second}}
	// Shadow setup never alters the production table. Production cutover uses the pre-existing schema.
	if sink.Table != "telemetry_raw" {
		if err = sink.EnsureShadow(context.Background()); err != nil {
			return err
		}
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	var source ingest.Source
	switch protocol := env("INGEST_PROTOCOL", "mqtt"); protocol {
	case "mqtt":
		source = mqtt.Source{Broker: fmt.Sprintf("tcp://%s:%s", env("MQTT_HOST", "localhost"), env("MQTT_PORT", "1883")), ClientID: env("MQTT_CLIENT_ID", "dc-ingest-go-shadow"), Topic: env("MQTT_TOPIC_ROOT", "dc/telemetry") + "/#"}
	case "replay":
		source = replay.Source{Path: env("INGEST_REPLAY_PATH", "")}
	default:
		return fmt.Errorf("unsupported INGEST_PROTOCOL %q (supported: mqtt, replay)", protocol)
	}
	w := ingest.Worker{Sink: sink, BatchSize: count("INGEST_BATCH_SIZE", "100"), FlushInterval: time.Duration(positive("INGEST_FLUSH_SECONDS", "5") * float64(time.Second)), RetryInterval: time.Second, ShutdownTimeout: 20 * time.Second}
	return (ingest.Pipeline{Source: source, Decoder: ingest.TelemetryJSONDecoder{Normalizer: n}, Worker: w, QueueSize: count("INGEST_QUEUE_SIZE", "1000")}).Run(ctx)
}
