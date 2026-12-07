// bench measures the production normalizer without brokers or storage.
package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/ingest"
	"os"
	"runtime"
	"time"
)

func main() {
	count := flag.Int("count", 400000, "samples")
	flag.Parse()
	n, err := ingest.LoadNormalizer("../api/app/config", "DC-SJC-LAB")
	if err != nil {
		panic(err)
	}
	b, err := os.ReadFile("testdata/normalization.json")
	if err != nil {
		panic(err)
	}
	var fixtures []struct {
		Topic   string
		Payload json.RawMessage
	}
	if err = json.Unmarshal(b, &fixtures); err != nil {
		panic(err)
	}
	for i := range fixtures {
		var value any
		if err = json.Unmarshal(fixtures[i].Payload, &value); err != nil {
			panic(err)
		}
		fixtures[i].Payload, _ = json.Marshal(value)
	}
	process := func(count int) float64 {
		sum := 0.0
		for i := 0; i < count; i++ {
			f := fixtures[i%len(fixtures)]
			row, err := n.Normalize(f.Topic, f.Payload, time.Now())
			if err != nil {
				panic(err)
			}
			sum += row.Value + float64(row.Severity)
		}
		return sum
	}
	process(10000)
	runtime.GC()
	var before, after runtime.MemStats
	runtime.ReadMemStats(&before)
	start := time.Now()
	sum := process(*count)
	elapsed := time.Since(start).Seconds()
	runtime.ReadMemStats(&after)
	fmt.Printf("{\"language\":\"go\",\"count\":%d,\"seconds\":%f,\"samples_per_second\":%f,\"checksum\":%f,\"allocated_bytes_per_sample\":%f}\n", *count, elapsed, float64(*count)/elapsed, sum, float64(after.TotalAlloc-before.TotalAlloc)/float64(*count))
}
