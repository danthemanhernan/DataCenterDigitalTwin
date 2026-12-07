"""Run inside API after simulator stops; use unmodified Python ingest worker."""

from __future__ import annotations

import json
import math
import os
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import clickhouse_connect
import paho.mqtt.client as mqtt

from app.logic import parse_timestamp

fixture = json.loads(Path("/m0/docs/contracts/fixtures/cooling.json").read_text())
ch = clickhouse_connect.get_client(
    host=os.environ["CLICKHOUSE_HOST"],
    port=int(os.environ["CLICKHOUSE_PORT"]),
    username=os.environ["CLICKHOUSE_USER"],
    password=os.environ["CLICKHOUSE_PASSWORD"],
    database=os.environ["CLICKHOUSE_DATABASE"],
)
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="m0-fixture-publisher")
connected = threading.Event()
client.on_connect = lambda *args: connected.set()
client.connect(os.environ["MQTT_HOST"], int(os.environ["MQTT_PORT"]))
client.loop_start()
assert connected.wait(10), "publisher connect timed out"
# Replay one old sample after recovery, and another duplicate: append behavior is intentional baseline.
samples = fixture["samples"] + [fixture["samples"][0], fixture["samples"][26]]
start = datetime.now(UTC)
# Compare at the same millisecond precision as DateTime64(3).
start = start.replace(microsecond=(start.microsecond // 1000) * 1000)
for sample in samples:
    client.publish(
        sample["topic"], json.dumps(sample["payload"]), qos=0
    ).wait_for_publish(timeout=5)
# Current Python only flushes on arrival. A marker after the time threshold
# triggers its final partial batch; this test does NOT claim idle-timer flushing.
time.sleep(float(os.environ.get("INGEST_FLUSH_SECONDS", "5")) + 0.2)
client.publish(
    "dc/telemetry/test/m0-marker", json.dumps({"metric": "m0_marker", "value": 1})
).wait_for_publish(timeout=5)
query = "SELECT * FROM telemetry_raw WHERE ts >= '2026-01-01 12:00:00' AND ts < '2026-01-01 12:01:00' LIMIT 1000"
deadline = time.monotonic() + 30
while time.monotonic() < deadline:
    rows = list(ch.query(query).named_results())
    if len(rows) >= len(samples):
        break
    time.sleep(0.25)
client.disconnect()
client.loop_stop()
assert len(rows) == len(samples), f"expected {len(samples)} rows, saw {len(rows)}"


def key(row):
    return (row["ts"], row["source_topic"], row["metric"], row["value"])


expected = [s["expected"] for s in samples]
for row in rows:
    for column in ("ts", "ingested_at"):
        row[column] = parse_timestamp(row[column])
    assert start <= row["ingested_at"] <= datetime.now(UTC), {
        "error": "receive time outside smoke window",
        "start": str(start),
        "ingested_at": str(row["ingested_at"]),
        "now": str(datetime.now(UTC)),
        "topic": row["source_topic"],
    }
    for name in ("ts", "ingested_at"):
        row[name] = row[name].astimezone(UTC).isoformat(timespec="milliseconds")
for actual, wanted in zip(
    sorted(rows, key=key), sorted(expected, key=key), strict=True
):
    for column, value in wanted.items():
        if column == "ingested_at":
            continue
        if column == "value":
            assert math.isclose(actual[column], value, rel_tol=0, abs_tol=1e-9), (
                column,
                actual,
                wanted,
            )
        else:
            assert actual[column] == value, (column, actual, wanted)
print(
    "PASS: existing Python MQTT -> ClickHouse: 78 cooling rows + 2 duplicate/late rows, full column parity, runtime receive-time bounds"
)
print(
    "NOTE: final partial batch flushed with a post-threshold marker; no Python idle-flush fix or runtime cutover"
)
