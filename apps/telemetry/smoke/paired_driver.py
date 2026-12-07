"""Real paired M0 storage parity, late/duplicate arrivals and paced lag baseline."""

import json
import math
import threading
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import clickhouse_connect
import paho.mqtt.client as mqtt

from app.logic import parse_timestamp

fixture = json.loads(Path("/fixtures/cooling.json").read_text())
# Later source time is delivered first, followed by older samples and duplicates.
samples = fixture["samples"] + [
    fixture["samples"][0],
    fixture["samples"][26],
    fixture["samples"][0],
]
ch = clickhouse_connect.get_client(
    host="clickhouse", password="smoke-only", database="dc_twin"
)
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="m1-paired-publisher")
ready = threading.Event()
client.on_connect = lambda *args: ready.set()
client.connect("mqtt", 1883)
client.loop_start()
assert ready.wait(10), "publisher readiness"
TABLES = ("telemetry_raw", "telemetry_go_shadow")


def publish(topic, payload):
    token = client.publish(topic, json.dumps(payload), qos=0)
    token.wait_for_publish(timeout=5)
    assert token.is_published(), "publish timeout"


def wait_rows(where, count):
    deadline = time.monotonic() + 30
    observed = {}
    while time.monotonic() < deadline:
        observed = {
            table: list(
                ch.query(
                    f"SELECT * FROM {table} WHERE {where} LIMIT 10000"
                ).named_results()
            )
            for table in TABLES
        }
        if all(len(rows) >= count for rows in observed.values()):
            assert all(len(rows) == count for rows in observed.values()), (
                "extra rows / retry duplicates"
            )
            return observed
        time.sleep(0.05)
    raise AssertionError(
        f"storage deadline: expected {count}, observed { {k: len(v) for k, v in observed.items()} }"
    )


def marker():
    # Deliberately trigger legacy Python's arrival-only final partial flush.
    time.sleep(0.3)
    publish("dc/telemetry/test/paired-marker", {"metric": "marker", "value": 1})


def canonical(row):
    result = {k: v for k, v in row.items() if k != "ingested_at"}
    if isinstance(result["ts"], str):
        result["ts"] = parse_timestamp(result["ts"])
    result["ts"] = parse_timestamp(result["ts"]).isoformat(timespec="milliseconds")
    return result


def compare(actual, expected):
    def key(r):
        return (r["ts"], r["source_topic"], r["metric"], r["value"])

    a = sorted(map(canonical, actual), key=key)
    b = sorted(map(canonical, expected), key=key)
    assert len(a) == len(b)
    for row, target in zip(a, b, strict=True):
        for field in target:
            if field == "value":
                assert math.isclose(
                    row[field], target[field], rel_tol=0, abs_tol=1e-9
                ), (field, row, target)
            else:
                assert row[field] == target[field], (field, row, target)


start = datetime.now(UTC)
start = start.replace(microsecond=start.microsecond // 1000 * 1000)
for sample in samples:
    publish(sample["topic"], sample["payload"])
marker()
rows = wait_rows(
    "ts >= '2026-01-01 12:00:00' AND ts < '2026-01-01 12:01:00'", len(samples)
)
for table, actual in rows.items():
    compare(actual, [s["expected"] for s in samples])
    assert all(
        start <= parse_timestamp(r["ingested_at"]) <= datetime.now(UTC) for r in actual
    ), table
compare(rows[TABLES[0]], rows[TABLES[1]])
# Same current-time stream goes to both collectors, so receive-lag comparisons
# exclude the deliberately old M0 timestamps. This is a short baseline, not a soak.
count, rate = 2000, 1000
started = time.monotonic()
for i in range(count):
    delay = started + i / rate - time.monotonic()
    if delay > 0:
        time.sleep(delay)
    publish(
        f"dc/telemetry/rack/m1-live-{i}",
        {
            "metric": "rack_temp_c",
            "value": 24 + i % 20,
            "unit": "C",
            "quality": "good",
            "ts": datetime.now(UTC).isoformat(),
        },
    )
marker()
live = wait_rows("startsWith(asset_id, 'm1-live-')", count)
completion = time.monotonic() - started
compare(live[TABLES[0]], live[TABLES[1]])
lag = {}
for table, records in live.items():
    values = sorted(
        max(
            0,
            (
                parse_timestamp(r["ingested_at"]) - parse_timestamp(r["ts"])
            ).total_seconds(),
        )
        for r in records
    )
    lag[table] = {
        "p95_ms": values[math.ceil(0.95 * len(values)) - 1] * 1000,
        "p99_ms": values[math.ceil(0.99 * len(values)) - 1] * 1000,
    }
with urllib.request.urlopen("http://ingester:8091/metrics", timeout=5) as response:
    metrics = response.read().decode()
assert "dc_ingest_receive_lag_seconds_bucket" in metrics
assert "dc_ingest_flush_duration_seconds_count" in metrics
client.disconnect()
client.loop_stop()
print(
    json.dumps(
        {
            "status": "PASS",
            "m0_rows_per_collector": len(samples),
            "paced_rows_per_collector": count,
            "offered_rate": rate,
            "completion_seconds": completion,
            "receive_lag": lag,
            "local_latency_target_met": completion <= 10
            and all(v["p95_ms"] <= 50 for v in lag.values()),
            "parity": "all normalized columns except receive time; value abs 1e-9; source UTC milliseconds exact; duplicates retained",
            "late_policy": "append historical rows without rewriting source timestamps; no live alarm projection in this worker",
            "metrics": metrics,
        }
    )
)
