package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/adapters/natsbus"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/adapters/simruntime"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/simulation"
)

func env(k, v string) string {
	if s := os.Getenv(k); s != "" {
		return s
	}
	return v
}
func main() {
	if err := run(); err != nil {
		slog.Error("simulator failed", "error", err)
		os.Exit(1)
	}
}
func run() (result error) {
	defaultStep, err := time.ParseDuration(env("SIM_STEP", "100ms"))
	if err != nil {
		return err
	}
	defaultSeed, err := strconv.ParseUint(env("SIM_SEED", "1"), 10, 64)
	if err != nil {
		return err
	}
	defaultSpeed, err := strconv.ParseFloat(env("SIM_SPEED", "1"), 64)
	if err != nil {
		return err
	}
	config := flag.String("config", env("TELEMETRY_CONFIG_DIR", "../api/app/config"), "model config directory")
	root := flag.String("runtime", env("SIMULATOR_RUNTIME_DIR", "./runtime"), "shared producer lock and recordings")
	natsURL := flag.String("nats-url", env("NATS_URL", ""), "Core NATS URL")
	broker := flag.String("broker", env("MQTT_BROKER", "tcp://"+env("MQTT_HOST", "localhost")+":"+env("MQTT_PORT", "1883")), "MQTT URL; empty disables publication")
	listen := flag.String("listen", env("SIMULATOR_LISTEN", "127.0.0.1:8092"), "run-control HTTP address; empty disables")
	control := flag.String("control", env("SIMULATOR_CONTROL_PATH", ""), "legacy API control file")
	site := flag.String("site", env("SITE_NAME", "DC-SJC-LAB"), "site")
	topic := flag.String("topic-root", env("MQTT_TOPIC_ROOT", "dc/telemetry"), "legacy topic root")
	seed := flag.Uint64("seed", defaultSeed, "SplitMix64 seed")
	step := flag.Duration("step", defaultStep, "fixed simulation step")
	ticks := flag.Uint64("ticks", 0, "stop after N frames; 0 until stopped")
	speed := flag.Float64("speed", defaultSpeed, "wall-clock pacing multiplier (does not affect process trace)")
	start := flag.String("start", "", "source epoch RFC3339; default fresh wall-clock start")
	paused := flag.Bool("paused", false, "start paused")
	schedule := flag.String("schedule", "", "JSON array of {tick,command} deterministic faults/restores")
	replay := flag.String("replay", "", "recorded run directory; validates and writes original frames to stdout without publishing")
	flag.Parse()
	if *replay != "" {
		return replayRun(*replay, os.Stdout)
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	lock, err := simruntime.Lock(*root)
	if err != nil {
		return err
	}
	defer lock.Close()
	inputs, err := simulation.Load(*config)
	if err != nil {
		return err
	}
	id, err := simulation.NewRunID()
	if err != nil {
		return err
	}
	epoch := time.Now().UTC()
	if *start != "" {
		epoch, err = time.Parse(time.RFC3339Nano, *start)
		if err != nil {
			return err
		}
	}
	m := simulation.Metadata{RunID: id, ModelVersion: simulation.Version, Seed: *seed, Start: epoch, Step: *step, Site: *site, Root: *topic, Inputs: inputs, CreatedAt: time.Now().UTC()}
	engine, err := simulation.New(m)
	if err != nil {
		return err
	}
	if err = engine.Apply(simulation.Command{Action: "speed", Speed: *speed}); err != nil {
		return err
	}
	engine.Paused = *paused
	var scheduled []struct {
		Tick    uint64             `json:"tick"`
		Command simulation.Command `json:"command"`
	}
	if *schedule != "" {
		b, e := os.ReadFile(*schedule)
		if e != nil {
			return e
		}
		if e = json.Unmarshal(b, &scheduled); e != nil {
			return e
		}
		for _, s := range scheduled {
			if e = engine.Schedule(s.Tick, s.Command); e != nil {
				return e
			}
		}
	}
	record, err := simruntime.Create(*root, m)
	if err != nil {
		return err
	}
	reason := "completed"
	defer func() {
		if result != nil {
			reason = "failed"
		}
		if e := record.Close(reason); e != nil {
			if result == nil {
				result = e
			}
			slog.Error("record close failed", "error", e)
		}
	}()
	for _, s := range scheduled {
		if err = record.Command(s.Tick, s.Command, "schedule"); err != nil {
			return err
		}
	}
	r := &simruntime.Runner{Engine: engine, Record: record, ControlPath: *control, MaxTicks: *ticks}
	if *natsURL != "" {
		pub, err := natsbus.NewPublisher(*natsURL, *topic)
		if err != nil {
			return err
		}
		defer pub.Close()
		r.Publisher = pub
	} else if *broker != "" {
		mqtt, e := simruntime.Connect(ctx, *broker, id)
		if e != nil {
			return e
		}
		defer mqtt.Client.Disconnect(250)
		r.Publisher = mqtt
	}
	events, err := simruntime.OpenEvents(ctx)
	if err != nil {
		return err
	}
	if events != nil {
		defer events.Close()
		r.Events = events
	}
	var server *http.Server
	if *listen != "" {
		listener, e := net.Listen("tcp", *listen)
		if e != nil {
			return e
		}
		server = &http.Server{Handler: r.Handler(), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 20 * time.Second, IdleTimeout: 30 * time.Second}
		go func() {
			if e := server.Serve(listener); e != nil && !errors.Is(e, http.ErrServerClosed) {
				slog.Error("control server failed", "error", e)
				cancel()
			}
		}()
		defer func() {
			c, stop := context.WithTimeout(context.Background(), 5*time.Second)
			defer stop()
			server.Shutdown(c)
		}()
	}
	slog.Info("simulator ready", "run_id", id, "recording", record.Dir, "listen", *listen, "model", simulation.Version)
	err = r.Run(ctx)
	if err != nil {
		reason = "failed"
		if errors.Is(err, context.Canceled) {
			reason = "stopped"
			return nil
		}
	}
	return err
}
func replayRun(dir string, out io.Writer) error {
	if _, err := os.Stat(filepath.Join(dir, "end.json")); err != nil {
		return fmt.Errorf("recording not finalized: %w", err)
	}
	b, err := os.ReadFile(filepath.Join(dir, "metadata.json"))
	if err != nil {
		return err
	}
	var m simulation.Metadata
	if err = json.Unmarshal(b, &m); err != nil {
		return err
	}
	if _, err = simulation.New(m); err != nil {
		return err
	}
	f, err := os.Open(filepath.Join(dir, "frames.ndjson"))
	if err != nil {
		return err
	}
	defer f.Close()
	d := json.NewDecoder(f)
	tick := uint64(0)
	for {
		var frame simulation.Frame
		if err = d.Decode(&frame); err == io.EOF {
			return nil
		} else if err != nil {
			return fmt.Errorf("incomplete/corrupt recording at tick %d: %w", tick, err)
		}
		if frame.Tick != tick || len(frame.Samples) != len(m.Inputs.Order) {
			return fmt.Errorf("invalid frame %d", tick)
		}
		for i, s := range frame.Samples {
			p := m.Inputs.Order[i]
			path := strings.TrimRight(m.Root, "/") + "/" + p[0] + "/" + p[1] + "/" + p[2]
			id, e := simulation.SampleID(m.RunID, m.Site, path, tick)
			if e != nil || s.SampleID != id || s.RunID != m.RunID || s.Site != m.Site || s.TagPath != path || s.AssetType != p[0] || s.AssetID != p[1] || s.Metric != p[2] || s.Unit != m.Inputs.Units[p[2]] || s.Quality != "good" || s.Sequence != tick || !s.TS.Equal(m.Start.Add(time.Duration(tick)*m.Step)) {
				return fmt.Errorf("invalid sample identity/time")
			}
		}
		if err = json.NewEncoder(out).Encode(frame); err != nil {
			return err
		}
		tick++
	}
}
