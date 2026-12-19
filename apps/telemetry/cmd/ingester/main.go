package main

import (
	"context"
	"fmt"
	"log/slog"
	"math"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/adapters/clickhouse"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/adapters/mqtt"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/adapters/natsbus"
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
		slog.Error("invalid configuration", "key", k, "requirement", "positive finite number")
		os.Exit(1)
	}
	return v
}
func count(k, d string) int {
	v := positive(k, d)
	if v < 1 || v > 1000000 || math.Trunc(v) != v {
		slog.Error("invalid configuration", "key", k, "requirement", "integer between 1 and 1000000")
		os.Exit(1)
	}
	return int(v)
}
func nonnegative(k, d string) int {
	v, err := strconv.Atoi(env(k, d))
	if err != nil || v < 0 {
		slog.Error("invalid configuration", "key", k, "requirement", "nonnegative integer")
		os.Exit(1)
	}
	return v
}
func main() {
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, nil)))
	if err := run(); err != nil {
		slog.Error("ingester stopped", "error", err)
		os.Exit(1)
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
	stats := &ingest.Stats{}
	listener, err := net.Listen("tcp", env("INGEST_METRICS_ADDR", ":8091"))
	if err != nil {
		return err
	}
	mux := http.NewServeMux()
	mux.Handle("/metrics", stats)
	server := &http.Server{Handler: mux, ReadHeaderTimeout: 5 * time.Second}
	defer server.Close()
	serverErrors := make(chan error, 1)
	go func() {
		if e := server.Serve(listener); e != nil && e != http.ErrServerClosed {
			slog.Error("metrics server failed", "error", e)
			serverErrors <- e
			stop()
		}
	}()
	var source ingest.Source
	switch protocol := env("INGEST_PROTOCOL", "mqtt"); protocol {
	case "mqtt":
		source = mqtt.Source{Broker: fmt.Sprintf("tcp://%s:%s", env("MQTT_HOST", "localhost"), env("MQTT_PORT", "1883")), ClientID: env("MQTT_CLIENT_ID", "dc-ingest-go-shadow"), Topic: env("MQTT_TOPIC_ROOT", "dc/telemetry") + "/#"}
	case "nats":
		source = natsbus.Source{Broker: env("NATS_URL", "nats://localhost:4222"), Root: env("MQTT_TOPIC_ROOT", "dc/telemetry")}
	case "replay":
		source = replay.Source{Path: env("INGEST_REPLAY_PATH", "")}
	default:
		return fmt.Errorf("unsupported INGEST_PROTOCOL %q (supported: mqtt, nats, replay)", protocol)
	}
	w := ingest.Worker{Sink: sink, BatchSize: count("INGEST_BATCH_SIZE", "1000"), FlushInterval: time.Duration(positive("INGEST_FLUSH_SECONDS", "0.2") * float64(time.Second)), Stats: stats, RetryInterval: time.Duration(positive("INGEST_RETRY_INITIAL_SECONDS", "1") * float64(time.Second)), RetryMaxInterval: time.Duration(positive("INGEST_RETRY_MAX_SECONDS", "30") * float64(time.Second)), RetryMaxAttempts: nonnegative("INGEST_RETRY_MAX_ATTEMPTS", "0"), ShutdownTimeout: 20 * time.Second}
	err = (ingest.Pipeline{Source: source, Decoder: ingest.TelemetryJSONDecoder{Normalizer: n}, Worker: w, QueueSize: count("INGEST_QUEUE_SIZE", "1000")}).Run(ctx)
	slog.Info("ingester settlement summary", "accepted", stats.Accepted.Load(), "persisted", stats.Persisted.Load(), "unpersisted", stats.Accepted.Load()-stats.Persisted.Load())
	select {
	case serverErr := <-serverErrors:
		return fmt.Errorf("metrics server: %w", serverErr)
	default:
		return err
	}
}
