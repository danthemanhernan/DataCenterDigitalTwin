package simruntime

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"math"
	"net/http"
	"os"
	"sync"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/simulation"
)

type Publisher interface {
	Publish(context.Context, simulation.Frame) error
}
type Events interface {
	Transition(context.Context, *Control, *Control, string) error
}
type Control struct {
	Scenario    string    `json:"scenario"`
	ID          string    `json:"scenario_id"`
	Correlation string    `json:"correlation_id"`
	Duration    float64   `json:"duration_seconds"`
	Activated   time.Time `json:"activated_at"`
	Expires     time.Time `json:"expires_at"`
}
type Runner struct {
	mu          sync.Mutex
	Engine      *simulation.Engine
	Record      *Record
	Publisher   Publisher
	Events      Events
	ControlPath string
	MaxTicks    uint64
	active      *Control
	lastControl string
	lastPresent bool
	Fatal       error
}

func (r *Runner) command(c simulation.Command, origin string) error {
	if err := r.Engine.Validate(c); err != nil {
		return err
	}
	if err := r.Record.Command(r.Engine.Tick, c, origin); err != nil {
		r.Fatal = err
		return err
	}
	return r.Engine.Apply(c)
}
func (r *Runner) frame(ctx context.Context) error {
	f, err := r.Engine.FrameAt()
	if err != nil {
		return err
	}
	if err = r.Record.Frame(f); err != nil {
		return err
	}
	if r.Publisher != nil {
		if err = r.Publisher.Publish(ctx, f); err != nil {
			return err
		}
	}
	return nil
}
func (r *Runner) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /state", func(w http.ResponseWriter, q *http.Request) {
		r.mu.Lock()
		defer r.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]any{"run_id": r.Engine.Meta.RunID, "tick": r.Engine.Tick, "source_time": r.Engine.Meta.Start.Add(time.Duration(r.Engine.Tick) * r.Engine.Meta.Step), "paused": r.Engine.Paused, "stopped": r.Engine.Stopped, "speed": r.Engine.Speed, "fault": r.Engine.Fault, "model_version": simulation.Version})
	})
	mux.HandleFunc("POST /commands", func(w http.ResponseWriter, q *http.Request) {
		r.mu.Lock()
		defer r.mu.Unlock()
		var c simulation.Command
		d := json.NewDecoder(http.MaxBytesReader(w, q.Body, 4096))
		d.DisallowUnknownFields()
		if err := d.Decode(&c); err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		if err := d.Decode(new(any)); err != io.EOF {
			http.Error(w, "one command required", 400)
			return
		}
		if err := r.command(c, "http"); err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		if c.Action == "step" {
			if err := r.frame(q.Context()); err != nil {
				r.Fatal = err
				http.Error(w, err.Error(), 500)
				return
			}
		}
		w.WriteHeader(http.StatusNoContent)
	})
	return mux
}

// Legacy wall timestamps are only an input adapter. Once accepted, fault progression
// is driven by ticks. API removal/reset becomes a recorded restore command.
func (r *Runner) control(ctx context.Context) error {
	if r.ControlPath == "" {
		return nil
	}
	b, err := os.ReadFile(r.ControlPath)
	var next *Control
	if err == nil {
		var c Control
		if err = json.Unmarshal(b, &c); err != nil {
			return fmt.Errorf("control file: %w", err)
		}
		if c.ID == "" || c.Correlation == "" || c.Activated.IsZero() || c.Expires.IsZero() || math.IsNaN(c.Duration) || c.Duration < 1 || c.Duration > 86400 {
			return fmt.Errorf("invalid control file")
		}
		next = &c
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if next != nil && (!r.lastPresent || next.ID != r.lastControl) {
		// An already expired command at startup must not restart an old scenario.
		if !next.Expires.After(time.Now()) {
			return nil
		}
		c := simulation.Command{Action: "fault", Scenario: next.Scenario, Duration: time.Duration(next.Duration * float64(time.Second))}
		if err = r.command(c, "legacy-control:"+next.ID); err != nil {
			return err
		}
		if r.Events != nil {
			if err = r.Events.Transition(ctx, r.active, next, "replaced"); err != nil {
				return err
			}
		}
		r.active = next
		r.lastControl = next.ID
		r.lastPresent = true
	} else if next == nil && r.lastPresent {
		if err = r.command(simulation.Command{Action: "restore"}, "legacy-control-removed"); err != nil {
			return err
		}
		if r.Events != nil {
			if err = r.Events.Transition(ctx, r.active, nil, "operator_reset"); err != nil {
				return err
			}
		}
		r.active = nil
		r.lastPresent = false
	}
	if r.active != nil && r.Engine.Fault == nil {
		if r.Events != nil {
			if err = r.Events.Transition(ctx, r.active, nil, "natural_expiry"); err != nil {
				return err
			}
		}
		r.active = nil
	}
	return nil
}
func (r *Runner) Run(ctx context.Context) error {
	for {
		r.mu.Lock()
		if r.Fatal != nil {
			err := r.Fatal
			r.mu.Unlock()
			return err
		}
		if r.Engine.Stopped || r.MaxTicks > 0 && r.Engine.Tick >= r.MaxTicks {
			r.mu.Unlock()
			return nil
		}
		err := r.control(ctx)
		if err == nil && !r.Engine.Paused {
			err = r.frame(ctx)
		}
		delay := time.Duration(float64(r.Engine.Meta.Step) / r.Engine.Speed)
		if r.Engine.Paused {
			delay = 20 * time.Millisecond
		}
		r.mu.Unlock()
		if err != nil {
			return err
		}
		timer := time.NewTimer(delay)
		select {
		case <-ctx.Done():
			timer.Stop()
			slog.Info("simulator stopping")
			return ctx.Err()
		case <-timer.C:
		}
	}
}
