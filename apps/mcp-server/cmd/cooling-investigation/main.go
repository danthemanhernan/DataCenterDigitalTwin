package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"math"
	"net/url"
	"os"
	"os/signal"
	"sort"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const (
	aggregate = "aggregate_telemetry"
	query     = "query_telemetry"
	supported = "consistent with cooling degradation"
)

// Historical telemetry is stored in UTC. ClickHouse can return UTC timestamps
// without an explicit offset through the existing API.
type utcTime struct{ time.Time }

func (t *utcTime) UnmarshalJSON(data []byte) error {
	var value string
	if err := json.Unmarshal(data, &value); err != nil {
		return err
	}
	parsed, err := time.Parse(time.RFC3339Nano, value)
	if err != nil {
		parsed, err = time.Parse("2006-01-02T15:04:05", value)
	}
	t.Time = parsed.UTC()
	return err
}

type row struct {
	Bucket  utcTime `json:"bucket"`
	Time    utcTime `json:"ts"`
	Asset   string  `json:"asset_id"`
	Unit    string  `json:"unit"`
	Average float64 `json:"average"`
	Maximum float64 `json:"maximum"`
	Samples int     `json:"samples"`
	Value   float64 `json:"value"`
	Status  string  `json:"status"`
}

type interval struct {
	start time.Time
	end   time.Time
}

type phase struct {
	total   float64
	samples int
	buckets int
}

func (p phase) mean() float64 { return p.total / float64(p.samples) }

type evidence struct {
	asset       string
	phases      [3]phase
	peak        float64
	peakBucket  time.Time
	peakSamples int
}

func (e evidence) rise() float64 { return e.phases[1].mean() - e.phases[0].mean() }

func read(ctx context.Context, session *mcp.ClientSession, tool string, span interval, kind, metric, asset string) ([]row, error) {
	args := map[string]any{
		"start_time": span.start, "end_time": span.end, "asset_type": kind,
		"metric": metric, "limit": 500,
	}
	if asset != "" {
		args["asset_id"] = asset
	}
	if tool == aggregate {
		args["bucket_seconds"] = 1
	}
	result, err := session.CallTool(ctx, &mcp.CallToolParams{Name: tool, Arguments: args})
	if err != nil {
		return nil, fmt.Errorf("%s %s: %w", tool, metric, err)
	}
	if result.IsError {
		return nil, fmt.Errorf("%s %s failed: %v", tool, metric, result.Content)
	}
	var output struct {
		Rows      []row `json:"rows"`
		Truncated *bool `json:"truncated"`
	}
	body, err := json.Marshal(result.StructuredContent)
	if err != nil || json.Unmarshal(body, &output) != nil || output.Rows == nil || output.Truncated == nil {
		return nil, fmt.Errorf("%s %s returned invalid structured evidence", tool, metric)
	}
	if *output.Truncated {
		return nil, fmt.Errorf("%s %s returned truncated evidence", tool, metric)
	}
	fmt.Printf("  %s %s %s [%s, %s): %d rows\n", tool, metric, asset, span.start.Format(time.RFC3339), span.end.Format(time.RFC3339), len(output.Rows))
	return output.Rows, nil
}

func rank(rows []row, start time.Time, seconds int, unit string) []evidence {
	byAsset := map[string]*evidence{}
	for _, r := range rows {
		offset := r.Bucket.Sub(start)
		if r.Asset == "" || r.Samples < 1 || r.Unit != unit || offset < 0 || offset >= time.Duration(3*seconds)*time.Second {
			continue
		}
		index := int(offset/time.Second) / seconds
		e := byAsset[r.Asset]
		if e == nil {
			e = &evidence{asset: r.Asset}
			byAsset[r.Asset] = e
		}
		p := &e.phases[index]
		p.total += r.Average * float64(r.Samples)
		p.samples += r.Samples
		p.buckets++
		if index == 1 && (e.peakBucket.IsZero() || r.Maximum > e.peak) {
			e.peak, e.peakBucket, e.peakSamples = r.Maximum, r.Bucket.Time, r.Samples
		}
	}
	var complete []evidence
	for _, e := range byAsset {
		if e.phases[0].buckets == seconds && e.phases[1].buckets == seconds && e.phases[2].buckets == seconds {
			complete = append(complete, *e)
		}
	}
	sort.Slice(complete, func(i, j int) bool {
		if complete[i].rise() == complete[j].rise() {
			return complete[i].asset < complete[j].asset
		}
		return complete[i].rise() > complete[j].rise()
	})
	return complete
}

func investigate(ctx context.Context, session *mcp.ClientSession, start time.Time, seconds int) (string, error) {
	width := time.Duration(seconds) * time.Second
	all := interval{start, start.Add(3 * width)}
	fmt.Printf("Baseline starts %s; suspected fault %s; recovery %s (%ds each, UTC)\n",
		start.Format(time.RFC3339), start.Add(width).Format(time.RFC3339), start.Add(2*width).Format(time.RFC3339), seconds)
	var selected []evidence
	thresholds := 0
	for _, signal := range []struct{ kind, metric string }{{"rack", "rack_temp_c"}, {"hvac", "hvac_supply_temp_c"}} {
		buckets, err := read(ctx, session, aggregate, all, signal.kind, signal.metric, "")
		if err != nil {
			return "", err
		}
		candidates := rank(buckets, start, seconds, "C")
		observed := map[string]bool{}
		for _, bucket := range buckets {
			observed[bucket.Asset] = true
		}
		if len(candidates) == 0 || len(candidates) != len(observed) {
			return "inconclusive: missing one-second " + signal.metric + " coverage", nil
		}
		fmt.Printf("  %s candidates with complete coverage (baseline / fault / recovery):\n", signal.metric)
		for _, c := range candidates {
			fmt.Printf("    %s %.2f / %.2f / %.2f C (%d / %d / %d samples)\n", c.asset,
				c.phases[0].mean(), c.phases[1].mean(), c.phases[2].mean(),
				c.phases[0].samples, c.phases[1].samples, c.phases[2].samples)
		}
		best := candidates[0]
		raw, err := read(ctx, session, query, interval{best.peakBucket, best.peakBucket.Add(time.Second)}, signal.kind, signal.metric, best.asset)
		if err != nil {
			return "", err
		}
		var peak row
		for _, sample := range raw {
			if sample.Asset == best.asset && sample.Unit == "C" && (peak.Time.IsZero() || sample.Value > peak.Value) {
				peak = sample
			}
		}
		if len(raw) != best.peakSamples || peak.Time.IsZero() || peak.Value != best.peak {
			return "inconclusive: raw peak does not corroborate aggregate", nil
		}
		fmt.Printf("    raw peak %s %s %.2f C, threshold status %s\n", best.asset, peak.Time.UTC().Format(time.RFC3339Nano), peak.Value, peak.Status)
		if peak.Status == "warning" || peak.Status == "critical" {
			thresholds++
		}
		selected = append(selected, best)
	}
	rack, hvac := selected[0], selected[1]
	power, err := read(ctx, session, aggregate, all, "rack", "rack_kw", rack.asset)
	if err != nil {
		return "", err
	}
	if loads := rank(power, start, seconds, "kW"); len(loads) > 0 {
		fmt.Printf("  %s power baseline / fault %.2f / %.2f kW\n", rack.asset, loads[0].phases[0].mean(), loads[0].phases[1].mean())
	} else {
		fmt.Println("  Rack power comparison unavailable.")
	}
	if rack.rise() < 2 || hvac.rise() < 2 || thresholds != 2 {
		return "inconclusive: rack and HVAC did not both warm by 2 C with warning/critical peaks", nil
	}
	for _, e := range selected {
		if math.Abs(e.phases[2].mean()-e.phases[0].mean()) > 2 || e.phases[2].mean() >= e.phases[1].mean() {
			return supported + "; temperature recovery unconfirmed", nil
		}
	}
	return supported + "; temperatures returned within 2 C of baseline", nil
}

func run(ctx context.Context) error {
	endpoint := flag.String("endpoint", "http://127.0.0.1:8093/mcp", "local MCP Streamable HTTP endpoint")
	startFlag := flag.String("start", "", "baseline start, whole-second RFC3339 (default: last completed three phases)")
	seconds := flag.Int("phase-seconds", 30, "duration of each phase, 5–60 seconds")
	expect := flag.Bool("expect-recovery", false, "exit nonzero unless the seeded cooling fault and temperature recovery are supported")
	flag.Parse()
	target, err := url.Parse(*endpoint)
	if err != nil || target.Scheme != "http" || (target.Hostname() != "127.0.0.1" && target.Hostname() != "localhost") || target.User != nil || target.Path != "/mcp" || target.RawQuery != "" || target.Fragment != "" {
		return fmt.Errorf("endpoint must be a local HTTP /mcp URL")
	}
	if *seconds < 5 || *seconds > 60 {
		return fmt.Errorf("phase-seconds must be between 5 and 60")
	}
	start := time.Now().Add(-2 * time.Second).UTC().Truncate(time.Second).Add(-time.Duration(3**seconds) * time.Second)
	if *startFlag != "" {
		start, err = time.Parse(time.RFC3339, *startFlag)
		if err != nil || start.Nanosecond() != 0 {
			return fmt.Errorf("start must be a whole-second RFC3339 time")
		}
	}
	client := mcp.NewClient(&mcp.Implementation{Name: "cooling-investigation", Version: "0.1.0"}, nil)
	session, err := client.Connect(ctx, &mcp.StreamableClientTransport{Endpoint: target.String()}, nil)
	if err != nil {
		return fmt.Errorf("connect to MCP: %w", err)
	}
	defer session.Close()
	tools, err := session.ListTools(ctx, nil)
	if err != nil {
		return fmt.Errorf("discover tools: %w", err)
	}
	readOnly := map[string]bool{}
	for _, tool := range tools.Tools {
		readOnly[tool.Name] = tool.Annotations != nil && tool.Annotations.ReadOnlyHint
	}
	if !readOnly[aggregate] || !readOnly[query] {
		return fmt.Errorf("required read-only telemetry tools were not discovered")
	}
	fmt.Printf("Discovered %s and %s via MCP tools/list.\n", aggregate, query)
	conclusion, err := investigate(ctx, session, start.UTC(), *seconds)
	if err != nil {
		return fmt.Errorf("inconclusive: %w", err)
	}
	fmt.Printf("Assessment: %s.\n", conclusion)
	fmt.Println("Threshold status is telemetry evidence. Root cause, alarm lifecycle and run identity require separate evidence.")
	if *expect && conclusion != supported+"; temperatures returned within 2 C of baseline" {
		return fmt.Errorf("expected seeded cooling fault and temperature recovery")
	}
	return nil
}

func main() {
	ctx, interrupt := signal.NotifyContext(context.Background(), os.Interrupt)
	defer interrupt()
	ctx, cancel := context.WithTimeout(ctx, time.Minute)
	defer cancel()
	if err := run(ctx); err != nil {
		log.Fatal(err)
	}
}
