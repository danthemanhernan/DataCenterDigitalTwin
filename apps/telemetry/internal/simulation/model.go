// Package simulation owns deterministic process time and the legacy profile model.
// There is no transport, wall clock, or physical integration in this package.
package simulation

import (
	"crypto/rand"
	"crypto/sha1"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

const Version = "legacy-profiles-v1/splitmix64-v1"

type Inputs struct {
	Order     [][3]string                        `json:"point_order"`
	Baselines map[string][]float64               `json:"baseline_choices"`
	Profiles  map[string]map[string][][2]float64 `json:"scenario_profiles"`
	Units     map[string]string                  `json:"metric_units"`
}

func Load(dir string) (Inputs, error) {
	var c Inputs
	for name, target := range map[string]any{"point_order.json": &c.Order, "baseline_choices.json": &c.Baselines, "scenario_profiles.json": &c.Profiles, "metric_units.json": &c.Units} {
		b, e := os.ReadFile(filepath.Join(dir, name))
		if e != nil {
			return c, e
		}
		if e = json.Unmarshal(b, target); e != nil {
			return c, e
		}
	}
	return c, c.Validate()
}
func (c Inputs) Validate() error {
	if len(c.Order) == 0 {
		return fmt.Errorf("empty point order")
	}
	seen := map[string]bool{}
	for _, p := range c.Order {
		k := strings.Join(p[:], "|")
		if seen[k] || len(c.Baselines[k]) == 0 || c.Units[p[2]] == "" {
			return fmt.Errorf("invalid/duplicate tag %s", k)
		}
		seen[k] = true
		for _, v := range c.Baselines[k] {
			if math.IsNaN(v) || math.IsInf(v, 0) {
				return fmt.Errorf("nonfinite baseline")
			}
		}
	}
	for _, profile := range c.Profiles {
		for k, knots := range profile {
			if !seen[k] || len(knots) == 0 {
				return fmt.Errorf("unknown/empty profile %s", k)
			}
			last := -1.0
			for _, knot := range knots {
				if math.IsNaN(knot[0]) || math.IsNaN(knot[1]) || math.IsInf(knot[0], 0) || math.IsInf(knot[1], 0) || knot[0] < last || knot[0] < 0 || knot[0] > 1 {
					return fmt.Errorf("invalid knots")
				}
				last = knot[0]
			}
		}
	}
	return nil
}

type Metadata struct {
	RunID        string        `json:"run_id"`
	ModelVersion string        `json:"model_version"`
	Seed         uint64        `json:"seed"`
	Start        time.Time     `json:"source_start"`
	Step         time.Duration `json:"step_ns"`
	Site         string        `json:"site"`
	Root         string        `json:"topic_root"`
	Inputs       Inputs        `json:"inputs"`
	CreatedAt    time.Time     `json:"created_at"`
}
type Sample struct {
	SchemaVersion int       `json:"schema_version"`
	Site          string    `json:"site"`
	AssetType     string    `json:"asset_type"`
	AssetID       string    `json:"asset_id"`
	TagPath       string    `json:"tag_path"`
	Metric        string    `json:"metric"`
	Value         float64   `json:"value"`
	Unit          string    `json:"unit"`
	Quality       string    `json:"quality"`
	TS            time.Time `json:"ts"`
	RunID         string    `json:"run_id"`
	Sequence      uint64    `json:"sequence"`
	SampleID      string    `json:"sample_id"`
}
type Frame struct {
	Tick    uint64   `json:"tick"`
	Samples []Sample `json:"samples"`
}
type Fault struct {
	Name     string        `json:"name"`
	Start    uint64        `json:"start_tick"`
	Duration time.Duration `json:"duration_ns"`
}
type Command struct {
	Action   string        `json:"action"`
	Scenario string        `json:"scenario,omitempty"`
	Duration time.Duration `json:"duration_ns,omitempty"`
	Speed    float64       `json:"speed,omitempty"`
}
type Engine struct {
	Meta            Metadata
	Tick            uint64
	Paused, Stopped bool
	Speed           float64
	Fault           *Fault
	scheduled       map[uint64][]Command
	rng             uint64
}

func New(m Metadata) (*Engine, error) {
	if m.ModelVersion != Version || m.Step < time.Millisecond || m.Step > time.Hour || m.Site == "" || strings.Trim(m.Root, "/") == "" || strings.ContainsAny(m.Root, "+#") || m.Start.IsZero() {
		return nil, fmt.Errorf("invalid run configuration")
	}
	if _, e := uuidBytes(m.RunID); e != nil {
		return nil, e
	}
	if e := m.Inputs.Validate(); e != nil {
		return nil, e
	}
	return &Engine{Meta: m, Speed: 1, rng: m.Seed, scheduled: map[uint64][]Command{}}, nil
}
func (e *Engine) Validate(c Command) error {
	switch c.Action {
	case "pause", "resume", "step", "restore", "stop":
	case "speed":
		if c.Speed <= 0 || c.Speed > 1000 || math.IsNaN(c.Speed) || math.IsInf(c.Speed, 0) || float64(e.Meta.Step)/c.Speed >= float64(time.Duration(1<<63-1)) {
			return fmt.Errorf("speed must be in (0,1000]")
		}
	case "fault":
		if _, ok := e.Meta.Inputs.Profiles[c.Scenario]; !ok || c.Duration < time.Second || c.Duration > 24*time.Hour {
			return fmt.Errorf("unknown scenario or duration outside 1s..24h")
		}
	default:
		return fmt.Errorf("unknown command %q", c.Action)
	}
	if e.Stopped {
		return fmt.Errorf("run stopped")
	}
	if c.Action == "step" && !e.Paused {
		return fmt.Errorf("step requires pause")
	}
	return nil
}
func (e *Engine) Apply(c Command) error {
	if err := e.Validate(c); err != nil {
		return err
	}
	switch c.Action {
	case "pause":
		e.Paused = true
	case "resume":
		e.Paused = false
	case "speed":
		e.Speed = c.Speed
	case "stop":
		e.Stopped = true
	case "restore":
		e.Fault = nil
	case "fault":
		e.Fault = &Fault{c.Scenario, e.Tick, c.Duration}
	}
	return nil
}
func (e *Engine) Schedule(tick uint64, c Command) error {
	if tick < e.Tick || c.Action != "fault" && c.Action != "restore" {
		return fmt.Errorf("schedule accepts future fault/restore only")
	}
	if err := e.Validate(c); err != nil {
		return err
	}
	e.scheduled[tick] = append(e.scheduled[tick], c)
	return nil
}

// SplitMix64 has explicit state and version; Go/Python standard-library PRNGs need not match.
func (e *Engine) next() uint64 {
	e.rng += 0x9e3779b97f4a7c15
	z := e.rng
	z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9
	z = (z ^ (z >> 27)) * 0x94d049bb133111eb
	return z ^ (z >> 31)
}
func (e *Engine) choice(n uint64) uint64 {
	threshold := (-n) % n
	for {
		v := e.next()
		if v >= threshold {
			return v % n
		}
	}
}
func Interpolate(knots [][2]float64, p float64) float64 {
	if p <= knots[0][0] {
		return knots[0][1]
	}
	for i := 1; i < len(knots); i++ {
		if p <= knots[i][0] {
			a, b := knots[i-1], knots[i]
			if b[0] <= a[0] {
				return b[1]
			}
			return a[1] + (b[1]-a[1])*(p-a[0])/(b[0]-a[0])
		}
	}
	return knots[len(knots)-1][1]
}

// FrameAt advances exactly one process step; pacing and pause policy belong to the runner.
func (e *Engine) FrameAt() (Frame, error) {
	if e.Stopped {
		return Frame{}, fmt.Errorf("run stopped")
	}
	for _, c := range e.scheduled[e.Tick] {
		if err := e.Apply(c); err != nil {
			return Frame{}, err
		}
	}
	delete(e.scheduled, e.Tick)
	f := Frame{Tick: e.Tick}
	ts := e.Meta.Start.Add(time.Duration(e.Tick) * e.Meta.Step)
	var profile map[string][][2]float64
	progress := 0.0
	if e.Fault != nil {
		elapsed := time.Duration(e.Tick-e.Fault.Start) * e.Meta.Step
		if elapsed >= e.Fault.Duration {
			e.Fault = nil
		} else {
			profile = e.Meta.Inputs.Profiles[e.Fault.Name]
			progress = float64(elapsed) / float64(e.Fault.Duration)
		}
	}
	for _, p := range e.Meta.Inputs.Order {
		k := strings.Join(p[:], "|")
		var v float64
		if knots := profile[k]; len(knots) > 0 {
			v = Interpolate(knots, progress)
		} else {
			a := e.Meta.Inputs.Baselines[k]
			v = a[e.choice(uint64(len(a)))]
		}
		v, _ = strconv.ParseFloat(strconv.FormatFloat(v, 'f', 1, 64), 64)
		path := strings.TrimRight(e.Meta.Root, "/") + "/" + p[0] + "/" + p[1] + "/" + p[2]
		id, err := SampleID(e.Meta.RunID, e.Meta.Site, path, e.Tick)
		if err != nil {
			return f, err
		}
		f.Samples = append(f.Samples, Sample{2, e.Meta.Site, p[0], p[1], path, p[2], v, e.Meta.Inputs.Units[p[2]], "good", ts, e.Meta.RunID, e.Tick, id})
	}
	e.Tick++
	return f, nil
}
func NewRunID() (string, error) {
	b := make([]byte, 16)
	if _, e := rand.Read(b); e != nil {
		return "", e
	}
	b[6] = (b[6] & 15) | 64
	b[8] = (b[8] & 63) | 128
	return formatUUID(b), nil
}
func uuidBytes(id string) ([]byte, error) {
	if len(id) != 36 || id[8] != '-' || id[13] != '-' || id[18] != '-' || id[23] != '-' {
		return nil, fmt.Errorf("invalid UUID")
	}
	b, e := hex.DecodeString(strings.ReplaceAll(id, "-", ""))
	if e != nil || len(b) != 16 {
		return nil, fmt.Errorf("invalid UUID")
	}
	return b, nil
}
func formatUUID(b []byte) string {
	h := hex.EncodeToString(b)
	return h[:8] + "-" + h[8:12] + "-" + h[12:16] + "-" + h[16:20] + "-" + h[20:]
}
func SampleID(run, site, path string, sequence uint64) (string, error) {
	namespace, err := uuidBytes(run)
	if err != nil {
		return "", err
	}
	// Marshal compact UTF-8 JSON without HTML or Unicode separator escaping.
	// Quote strings ourselves so literal backslash-u text is never mistaken for an escape.
	name := []byte("[" + quoteJSON(site) + "," + quoteJSON(path) + "," + strconv.FormatUint(sequence, 10) + "]")

	h := sha1.New()
	h.Write(namespace)
	h.Write(name)
	b := h.Sum(nil)[:16]
	b[6] = (b[6] & 15) | 80
	b[8] = (b[8] & 63) | 128
	return formatUUID(b), nil
}

func quoteJSON(s string) string {
	var b strings.Builder
	b.WriteByte('"')
	for _, r := range s {
		switch r {
		case '"':
			b.WriteString(`\"`)
		case '\\':
			b.WriteString(`\\`)
		case '\b':
			b.WriteString(`\b`)
		case '\f':
			b.WriteString(`\f`)
		case '\n':
			b.WriteString(`\n`)
		case '\r':
			b.WriteString(`\r`)
		case '\t':
			b.WriteString(`\t`)
		default:
			if r < 32 {
				fmt.Fprintf(&b, `\u%04x`, r)
			} else {
				b.WriteRune(r)
			}
		}
	}
	b.WriteByte('"')
	return b.String()
}
