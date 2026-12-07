package ingest_test

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/adapters/replay"
	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/ingest"
)

type sourceFunc func(context.Context, func(context.Context, ingest.Message) error) error

func (s sourceFunc) Run(c context.Context, e func(context.Context, ingest.Message) error) error {
	return s(c, e)
}

type sinkFunc func(context.Context, []ingest.Row) error

func (s sinkFunc) Insert(c context.Context, r []ingest.Row) error { return s(c, r) }
func pipeline(source ingest.Source, sink ingest.Sink) ingest.Pipeline {
	return ingest.Pipeline{Source: source, Decoder: ingest.TelemetryJSONDecoder{}, QueueSize: 2, Worker: ingest.Worker{Sink: sink, BatchSize: 2, FlushInterval: time.Hour, RetryInterval: time.Millisecond, ShutdownTimeout: time.Second}}
}
func TestReplayDrainsSamePipeline(t *testing.T) {
	var got []ingest.Row
	src := sourceFunc(func(c context.Context, emit func(context.Context, ingest.Message) error) error {
		return replay.Read(c, strings.NewReader("{\"route\":\"dc/rack/a\",\"payload\":{\"metric\":\"temp\",\"value\":24}}\n"), emit)
	})
	p := pipeline(src, sinkFunc(func(_ context.Context, r []ingest.Row) error { got = append(got, r...); return nil }))
	if err := p.Run(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(got) != 1 || got[0].Source != "replay-ingest" || got[0].AssetID != "a" {
		t.Fatal(got)
	}
}
func TestAckAfterPersistenceAndAckRetryDoesNotReinsert(t *testing.T) {
	attempts, inserts, commits := 0, 0, 0
	source := sourceFunc(func(c context.Context, emit func(context.Context, ingest.Message) error) error {
		return emit(c, ingest.Message{Route: "dc/rack/a", Payload: []byte(`{"metric":"temp","value":24}`), Ack: func(context.Context) error {
			if inserts != 1 {
				t.Errorf("ack before successful insert")
			}
			commits++
			if commits == 1 {
				return errors.New("commit unavailable")
			}
			return nil
		}})
	})
	sink := sinkFunc(func(_ context.Context, rows []ingest.Row) error {
		attempts++
		if attempts == 1 {
			return errors.New("database unavailable")
		}
		inserts++
		return nil
	})
	if err := pipeline(source, sink).Run(context.Background()); err != nil {
		t.Fatal(err)
	}
	if attempts != 2 || inserts != 1 || commits != 2 {
		t.Fatalf("attempts %d inserts %d commits %d", attempts, inserts, commits)
	}
}
func TestInvalidDurableMessageIsNotAcknowledged(t *testing.T) {
	acked := false
	src := sourceFunc(func(c context.Context, emit func(context.Context, ingest.Message) error) error {
		return emit(c, ingest.Message{Route: "dc/rack/a", Payload: []byte(`invalid`), Ack: func(context.Context) error { acked = true; return nil }})
	})
	err := pipeline(src, sinkFunc(func(context.Context, []ingest.Row) error { t.Error("inserted invalid packet"); return nil })).Run(context.Background())
	if err == nil || acked {
		t.Fatalf("error %v acked %v", err, acked)
	}
}
func TestExplicitRejectPolicy(t *testing.T) {
	rejected := false
	src := sourceFunc(func(c context.Context, emit func(context.Context, ingest.Message) error) error {
		return emit(c, ingest.Message{Payload: []byte(`invalid`), Reject: func(context.Context, error) error { rejected = true; return nil }})
	})
	if err := pipeline(src, sinkFunc(func(context.Context, []ingest.Row) error { return nil })).Run(context.Background()); err != nil || !rejected {
		t.Fatalf("error %v rejected %v", err, rejected)
	}
}
func TestReplayMalformedLine(t *testing.T) {
	if err := replay.Read(context.Background(), strings.NewReader("{\n"), func(context.Context, ingest.Message) error { return nil }); err == nil {
		t.Fatal("accepted invalid replay")
	}
}

type closingSource struct {
	sourceFunc
	closed bool
}

func (s *closingSource) Close() error { s.closed = true; return nil }
func TestSourceClosesAfterAcknowledgement(t *testing.T) {
	s := &closingSource{}
	acked := false
	s.sourceFunc = func(c context.Context, emit func(context.Context, ingest.Message) error) error {
		return emit(c, ingest.Message{Route: "dc/rack/a", Payload: []byte(`{"metric":"temp","value":24}`), Ack: func(context.Context) error {
			if s.closed {
				t.Error("source closed before settlement")
			}
			acked = true
			return nil
		}})
	}
	if err := pipeline(s, sinkFunc(func(context.Context, []ingest.Row) error { return nil })).Run(context.Background()); err != nil {
		t.Fatal(err)
	}
	if !acked || !s.closed {
		t.Fatalf("acked %v closed %v", acked, s.closed)
	}
}

type decoderFunc func(ingest.Message) (ingest.Row, error)

func (d decoderFunc) Decode(m ingest.Message) (ingest.Row, error) { return d(m) }
func TestDecoderIsIndependentOfTransport(t *testing.T) {
	src := sourceFunc(func(c context.Context, e func(context.Context, ingest.Message) error) error {
		return e(c, ingest.Message{Payload: []byte{42}})
	})
	inserted := false
	p := pipeline(src, sinkFunc(func(_ context.Context, rows []ingest.Row) error {
		inserted = true
		if rows[0].Value != 42 {
			t.Error(rows)
		}
		return nil
	}))
	p.Decoder = decoderFunc(func(m ingest.Message) (ingest.Row, error) { return ingest.Row{Value: float64(m.Payload[0])}, nil })
	if err := p.Run(context.Background()); err != nil || !inserted {
		t.Fatalf("error %v inserted %v", err, inserted)
	}
}

func TestPipelineCountsPersistenceRetriesAndRejections(t *testing.T) {
	stats := &ingest.Stats{}
	failures, acks := 0, 0
	src := sourceFunc(func(c context.Context, e func(context.Context, ingest.Message) error) error {
		if err := e(c, ingest.Message{Route: "dc/rack/a", Payload: []byte(`{"metric":"m","value":1}`), Ack: func(context.Context) error {
			acks++
			if acks == 1 {
				return errors.New("ack offline")
			}
			return nil
		}}); err != nil {
			return err
		}
		return e(c, ingest.Message{Payload: []byte("invalid"), Reject: func(context.Context, error) error { return nil }})
	})
	p := pipeline(src, sinkFunc(func(context.Context, []ingest.Row) error {
		failures++
		if failures <= 2 {
			return errors.New("offline")
		}
		return nil
	}))
	p.Worker.Stats = stats
	if err := p.Run(context.Background()); err != nil {
		t.Fatal(err)
	}
	if stats.Received.Load() != 2 || stats.Accepted.Load() != 1 || stats.Rejected.Load() != 1 || stats.Persisted.Load() != 1 || stats.InsertFailures.Load() != 2 || stats.AckFailures.Load() != 1 || stats.Retries.Load() != 3 || stats.Pending.Load() != 0 || stats.QueueDepth() != 0 {
		t.Fatalf("incorrect metrics: received=%d accepted=%d rejected=%d persisted=%d failures=%d acks=%d retries=%d pending=%d", stats.Received.Load(), stats.Accepted.Load(), stats.Rejected.Load(), stats.Persisted.Load(), stats.InsertFailures.Load(), stats.AckFailures.Load(), stats.Retries.Load(), stats.Pending.Load())
	}
}

func TestInvalidRetryConfigDoesNotStartSource(t *testing.T) {
	started := false
	p := pipeline(sourceFunc(func(context.Context, func(context.Context, ingest.Message) error) error { started = true; return nil }), sinkFunc(func(context.Context, []ingest.Row) error { return nil }))
	p.Worker.RetryMaxInterval = time.Nanosecond
	if err := p.Run(context.Background()); err == nil || started {
		t.Fatalf("error=%v started=%v", err, started)
	}
}
