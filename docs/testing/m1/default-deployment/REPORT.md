# Default Go deployment verification

The user explicitly approved Go as the deployment collector default after the
ADR, parity/recovery work and tested rollback. The base Compose ingest service
now builds/runs Go, writes the existing telemetry_raw contract, uses a distinct
MQTT client ID and allows a 30-second stop grace period. No Go override or profile
is required. New examples/defaults use 1,000 rows / 0.2 seconds; existing `.env`
overrides remain untouched. Direct CLI runs still use a shadow table by default.

## Local evidence

- All 11 normal services started on fresh namespaced resources using the real
  base file. `compose-inventory.json` records the Go image/entrypoint and the
  original service dependencies/ports before test-only isolation changes.
- The actual Go default stored 78 M0 golden rows plus two duplicate/late rows,
  comparing all normalized fields and receive-time bounds. Its final partial
  batch flushed without any subsequent packet. See python-compose-smoke.txt
  (the historical filename is retained by the shared harness).
- Prometheus scraped ingest:8091 successfully: collector-metrics-target.json.
- ../default-rollback.json records default Go → explicit Python rollback → default
  Go with real probes and one ingest container, without a Go override.
  Monitoring was verified in every phase: collector/API targets up in Go,
  collector target absent and API up in Python, then both up after restoring Go.
- Python: 172 tests passed. Go race tests (23 named tests plus M0 subcases), vet,
  lint and formatting passed. CI adds a dedicated default full-stack job while
  retaining the explicit Python rollback contract job.

The legacy Python rollback check initially saw 75/80 rows after one marker: the
last five remained buffered because a slow preceding insert moved last_flush
past that marker's intended window. The failure is retained in
legacy-marker-failure.txt. The harness now sends bounded marker heartbeats while
waiting, never resending fixture samples; actual loss/extra rows still fails.
This characterizes the existing Python arrival-triggered flush, not a fix to it.

## Scope and compatibility

Python remains the API/simulator/alarm/maintenance implementation and an explicit
collector rollback. The rollback override keeps its own 100-row/5-second defaults
and selects API-only Prometheus configuration; the default Go path restores
collector scraping. The Go compatibility override remains for existing commands
but is redundant for a new deployment. Build shared app images once before the
full stack to avoid the previously recorded concurrent-image-export collision.

This is a deployment configuration change tested using isolated resources; it
does not restart an already-running local stack, migrate existing data volumes,
change the 15-column legacy contract or introduce a stronger delivery guarantee.
M1A-17's v2 identity/idempotent-storage decision remains open. M1A-34 records the
approved default plus full-stack/rollback evidence on this branch, not an
unobserved external-host deployment.

Reproduce:

```sh
python3 scripts/m0/compose_smoke.py --collector default --output /tmp/default-go-evidence-new
python3 scripts/m0/compose_smoke.py --collector python --output /tmp/python-rollback-evidence-new
python3 apps/telemetry/smoke/rollback.py --output /tmp/default-go-rollback-new.json
```
