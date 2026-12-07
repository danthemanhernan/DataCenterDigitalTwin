package simruntime

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/url"
	"os"
	"strings"
	"time"

	"github.com/danthemanhernan/DataCenterDigitalTwin/apps/telemetry/internal/simulation"
	"github.com/lib/pq"
)

type PostgresEvents struct{ db *sql.DB }

func setting(k, v string) string {
	if x := os.Getenv(k); x != "" {
		return x
	}
	return v
}
func OpenEvents(ctx context.Context) (*PostgresEvents, error) {
	switch strings.ToLower(os.Getenv("EVENT_STORE_ENABLED")) {
	case "1", "true", "yes", "on":
	default:
		return nil, nil
	}
	u := url.URL{Scheme: "postgres", Host: net.JoinHostPort(setting("EVENT_STORE_HOST", "localhost"), setting("EVENT_STORE_PORT", "5432")), Path: "/" + setting("EVENT_STORE_DATABASE", "dc_twin_events"), User: url.UserPassword(setting("EVENT_STORE_USER", "dc_twin"), os.Getenv("EVENT_STORE_PASSWORD"))}
	q := u.Query()
	q.Set("sslmode", setting("EVENT_STORE_SSLMODE", "disable"))
	q.Set("connect_timeout", "5")
	u.RawQuery = q.Encode()
	db, err := sql.Open("postgres", u.String())
	if err != nil {
		return nil, fmt.Errorf("event store open failed")
	}
	db.SetMaxOpenConns(1)
	c, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	if err = db.PingContext(c); err != nil {
		db.Close()
		return nil, fmt.Errorf("event store unavailable")
	}
	return &PostgresEvents{db}, nil
}
func (p *PostgresEvents) Close() error { return p.db.Close() }
func (p *PostgresEvents) append(ctx context.Context, c *Control, event, stream, asset, kind, key string, payload map[string]any) error {
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	for attempt := 0; attempt < 3; attempt++ {
		err := p.appendOnce(ctx, c, event, stream, asset, kind, key, payload)
		var conflict *pq.Error
		if !errors.As(err, &conflict) || conflict.Code != "23505" {
			return err
		}
	}
	return fmt.Errorf("event stream contention after three attempts")
}
func (p *PostgresEvents) appendOnce(ctx context.Context, c *Control, event, stream, asset, kind, key string, payload map[string]any) error {
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	tx, err := p.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	// API uses the scenario stream too. Lock existing table briefly so MAX+1 and
	// append remain atomic even against the transitional Python writer.
	if _, err = tx.ExecContext(ctx, "LOCK TABLE event_store.events IN SHARE ROW EXCLUSIVE MODE"); err != nil {
		return err
	}
	id, err := simulation.NewRunID()
	if err != nil {
		return err
	}
	b, _ := json.Marshal(payload)
	_, err = tx.ExecContext(ctx, `INSERT INTO event_store.events(event_id,event_type,event_version,stream_id,stream_version,asset_id,asset_type,occurred_at,recorded_at,correlation_id,scenario_id,source,payload,metadata,idempotency_key)
 SELECT $1,$2,1,$3,COALESCE(MAX(stream_version),0)+1,NULLIF($4,''),NULLIF($5,''),$6,$6,$7,$8,'simulator',$9::jsonb,'{}'::jsonb,$10 FROM event_store.events WHERE stream_id=$3
 ON CONFLICT(idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING`, id, event, stream, asset, kind, time.Now().UTC(), c.Correlation, c.ID, string(b), key)
	if err != nil {
		return err
	}
	return tx.Commit()
}
func (p *PostgresEvents) Transition(ctx context.Context, old, next *Control, reason string) error {
	assets := map[string][2]string{"power_outage": {"utility-grid", "utility"}, "cooling_degradation": {"cooling-loop-a", "cooling"}, "load_transfer": {"gpu-cluster-a", "compute"}, "demand_response": {"gpu-cluster-a", "compute"}}
	if old != nil {
		a := assets[old.Scenario]
		if err := p.append(ctx, old, "ScenarioCompleted", "scenario:"+old.ID, "", "", old.ID+":scenario-completed", map[string]any{"scenario": old.Scenario, "reason": reason}); err != nil {
			return err
		}
		if err := p.append(ctx, old, "EquipmentRecovered", "asset:scenario:"+old.ID, a[0], a[1], old.ID+":equipment-recovered", map[string]any{"scenario": old.Scenario, "state": "recovered"}); err != nil {
			return err
		}
	}
	if next != nil {
		a, ok := assets[next.Scenario]
		if !ok {
			return fmt.Errorf("unknown event asset")
		}
		return p.append(ctx, next, "EquipmentStateChanged", "asset:scenario:"+next.ID, a[0], a[1], next.ID+":equipment-state-active", map[string]any{"scenario": next.Scenario, "state": "active"})
	}
	return nil
}
