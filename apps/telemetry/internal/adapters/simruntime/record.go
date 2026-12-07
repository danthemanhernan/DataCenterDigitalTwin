// Package simruntime provides filesystem, HTTP, MQTT and event adapters for simulation.
package simruntime

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"syscall"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/simulation"
)

// Lock is a process-lifetime advisory lock on the shared runtime, including rollback.
// Never unlink a lock file: another process could otherwise lock a different inode.
func Lock(root string) (*os.File, error) {
	if err := os.MkdirAll(root, 0755); err != nil {
		return nil, err
	}
	f, err := os.OpenFile(filepath.Join(root, "producer.lock"), os.O_CREATE|os.O_RDWR, 0644)
	if err != nil {
		return nil, err
	}
	if err = syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		f.Close()
		return nil, fmt.Errorf("another simulator owns this runtime: %w", err)
	}
	return f, nil
}

type Record struct {
	Dir              string
	frames, commands *os.File
}

func Create(root string, m simulation.Metadata) (*Record, error) {
	dir := filepath.Join(root, "runs", m.RunID)
	if err := os.MkdirAll(filepath.Dir(dir), 0755); err != nil {
		return nil, err
	}
	if err := os.Mkdir(dir, 0755); err != nil {
		return nil, err
	}
	b, err := json.MarshalIndent(m, "", "  ")
	if err != nil {
		return nil, err
	}
	if err = os.WriteFile(filepath.Join(dir, "metadata.json"), append(b, '\n'), 0644); err != nil {
		return nil, err
	}
	r := &Record{Dir: dir}
	r.frames, err = os.OpenFile(filepath.Join(dir, "frames.ndjson"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0644)
	if err != nil {
		return nil, err
	}
	r.commands, err = os.OpenFile(filepath.Join(dir, "commands.ndjson"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0644)
	if err != nil {
		r.frames.Close()
		return nil, err
	}
	return r, nil
}
func appendJSON(f *os.File, v any) error {
	if err := json.NewEncoder(f).Encode(v); err != nil {
		return err
	}
	return f.Sync()
}
func (r *Record) Frame(f simulation.Frame) error { return appendJSON(r.frames, f) }
func (r *Record) Command(tick uint64, c simulation.Command, origin string) error {
	return appendJSON(r.commands, struct {
		Tick    uint64             `json:"tick"`
		Command simulation.Command `json:"command"`
		Origin  string             `json:"origin"`
		Audit   time.Time          `json:"audit_time"`
	}{tick, c, origin, time.Now().UTC()})
}
func (r *Record) Close(reason string) error {
	a := r.frames.Close()
	b := r.commands.Close()
	c := os.WriteFile(filepath.Join(r.Dir, "end.json"), []byte(fmt.Sprintf("{\"reason\":%q,\"audit_time\":%q}\n", reason, time.Now().UTC().Format(time.RFC3339Nano))), 0644)
	if a != nil {
		return a
	}
	if b != nil {
		return b
	}
	return c
}
