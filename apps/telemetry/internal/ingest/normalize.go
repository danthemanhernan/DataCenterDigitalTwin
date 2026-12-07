package ingest

import (
	"encoding/json"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

type Rule struct {
	Warn    float64 `json:"warn"`
	Crit    float64 `json:"crit"`
	Message string  `json:"message"`
	Inverse bool    `json:"inverse"`
}
type Normalizer struct {
	Site  string
	Zones map[string]string
	Rules map[string]Rule
}
type Row struct {
	TS          string  `json:"ts"`
	IngestedAt  string  `json:"ingested_at"`
	Site        string  `json:"site"`
	Zone        string  `json:"zone"`
	AssetType   string  `json:"asset_type"`
	AssetID     string  `json:"asset_id"`
	Metric      string  `json:"metric"`
	Value       float64 `json:"value"`
	Unit        string  `json:"unit"`
	Status      string  `json:"status"`
	AlarmText   string  `json:"alarm_text"`
	Severity    int     `json:"severity_score"`
	Quality     string  `json:"quality"`
	Source      string  `json:"source"`
	SourceTopic string  `json:"source_topic"`
}

func LoadNormalizer(dir, site string) (Normalizer, error) {
	n := Normalizer{Site: site}
	for name, target := range map[string]any{"zone_by_asset.json": &n.Zones, "alarm_rules.json": &n.Rules} {
		b, err := os.ReadFile(filepath.Join(dir, name))
		if err != nil {
			return n, err
		}
		if err = json.Unmarshal(b, target); err != nil {
			return n, err
		}
	}
	return n, nil
}
func timestamp(t time.Time) string { return t.UTC().Format("2006-01-02 15:04:05.000") }
func (n Normalizer) Normalize(topic string, data []byte, now time.Time) (Row, error) {
	var p struct {
		TS      *string         `json:"ts"`
		Metric  string          `json:"metric"`
		Value   json.RawMessage `json:"value"`
		Unit    *string         `json:"unit"`
		Quality *string         `json:"quality"`
	}
	var r Row
	if err := json.Unmarshal(data, &p); err != nil {
		return r, err
	}
	parts := strings.Split(topic, "/")
	if len(parts) < 2 || parts[len(parts)-1] == "" || parts[len(parts)-2] == "" || p.Metric == "" {
		return r, fmt.Errorf("missing topic asset or metric")
	}
	var v float64
	if len(p.Value) == 0 || string(p.Value) == "null" {
		return r, fmt.Errorf("missing value")
	}
	if err := json.Unmarshal(p.Value, &v); err != nil {
		var s string
		if err = json.Unmarshal(p.Value, &s); err != nil {
			return r, err
		}
		var e error
		v, e = strconv.ParseFloat(s, 64)
		if e != nil {
			return r, e
		}
	}
	if math.IsNaN(v) || math.IsInf(v, 0) {
		return r, fmt.Errorf("nonfinite value")
	}
	ts := now
	if p.TS != nil && *p.TS != "" {
		var err error
		for _, layout := range []string{time.RFC3339Nano, "2006-01-02T15:04:05.999999999", "2006-01-02 15:04:05.999999999", "2006-01-02"} {
			ts, err = time.Parse(layout, *p.TS)
			if err == nil {
				break
			}
		}
		if err != nil {
			return r, err
		}
	}
	zone := n.Zones[parts[len(parts)-1]]
	if zone == "" {
		zone = "unknown"
	}
	r = Row{TS: timestamp(ts), IngestedAt: timestamp(now), Site: n.Site, Zone: zone, AssetType: parts[len(parts)-2], AssetID: parts[len(parts)-1], Metric: p.Metric, Value: v, Status: "normal", Quality: "good", Source: "mqtt-ingest", SourceTopic: topic}
	if p.Unit != nil {
		r.Unit = *p.Unit
	}
	if p.Quality != nil {
		r.Quality = *p.Quality
	}
	if rule, ok := n.Rules[p.Metric]; ok {
		if (!rule.Inverse && v >= rule.Crit) || (rule.Inverse && v <= rule.Crit) {
			r.Status = "critical"
			r.Severity = 100
		} else if (!rule.Inverse && v >= rule.Warn) || (rule.Inverse && v <= rule.Warn) {
			r.Status = "warning"
			r.Severity = 50
		}
		if r.Severity > 0 {
			r.AlarmText = rule.Message
		}
	}
	return r, nil
}
