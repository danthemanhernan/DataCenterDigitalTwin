"""Runs inside the benchmark network; publishes sequence-tagged, timed samples."""

import argparse
import json
import time
from datetime import UTC, datetime

import clickhouse_connect
import paho.mqtt.client as mqtt

parser = argparse.ArgumentParser()
parser.add_argument("--rate", type=int, required=True)
parser.add_argument("--count", type=int, required=True)
args = parser.parse_args()
ch = clickhouse_connect.get_client(
    host="clickhouse", password="smoke-only", database="dc_twin"
)
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="benchmark-publisher")
client.connect("mqtt", 1883)
client.loop_start()
# Handshake using a full batch, then wait for storage before resetting the test.
# Distinct asset IDs also reveal packet duplication/missing sequences.
for i in range(100):
    client.publish(
        "dc/telemetry/rack/warmup", json.dumps({"metric": "rack_temp_c", "value": 24})
    ).wait_for_publish()
time.sleep(0.3)
client.publish(
    "dc/telemetry/rack/warmup", json.dumps({"metric": "rack_temp_c", "value": 24})
).wait_for_publish()
deadline = time.monotonic() + 60
while (
    ch.query("SELECT count() FROM telemetry_raw WHERE asset_id = 'warmup'").first_row[0]
    < 100
):
    if time.monotonic() > deadline:
        raise RuntimeError("collector readiness timed out")
    time.sleep(0.05)
ch.command("TRUNCATE TABLE telemetry_raw")
start = time.monotonic()
for i in range(args.count):
    if args.rate:
        target = start + i / args.rate
        delay = target - time.monotonic()
        if delay > 0:
            time.sleep(delay)
    client.publish(
        f"dc/telemetry/rack/bench-{i}",
        json.dumps(
            {
                "metric": "rack_temp_c",
                "value": 24 + i % 20,
                "unit": "C",
                "ts": datetime.now(UTC).isoformat(),
            },
            separators=(",", ":"),
        ),
    ).wait_for_publish()
published_seconds = time.monotonic() - start
# A common tail marker after an idle interval makes the existing Python buffer
# flush its final partial batch. Record pre-marker storage separately.
time.sleep(0.5)
before_marker = ch.query(
    "SELECT count() FROM telemetry_raw WHERE startsWith(asset_id, 'bench-')"
).first_row[0]
client.publish(
    "dc/telemetry/rack/drain-marker", json.dumps({"metric": "rack_temp_c", "value": 24})
).wait_for_publish()
deadline = time.monotonic() + 45
persisted = 0
while time.monotonic() < deadline:
    persisted = ch.query(
        "SELECT count() FROM telemetry_raw WHERE startsWith(asset_id, 'bench-')"
    ).first_row[0]
    if persisted >= args.count:
        break
    time.sleep(0.02)
elapsed = time.monotonic() - start
# Source-to-normalization lag is exact to the schema's millisecond precision.
# Commit completion is measured by polling above; ingested_at is NOT commit time.
summary = ch.query("""SELECT count(), uniqExact(asset_id),
    quantilesExact(0.5, 0.95, 0.99)(dateDiff('millisecond', ts, ingested_at))
    FROM telemetry_raw WHERE startsWith(asset_id, 'bench-')""").first_row
client.disconnect()
client.loop_stop()
print(
    json.dumps(
        {
            "rate": args.rate,
            "sent": args.count,
            "stored": summary[0],
            "unique": summary[1],
            "publish_seconds": published_seconds,
            "stored_before_tail_marker": before_marker,
            "completion_seconds": elapsed,
            "stored_per_second": summary[0] / elapsed,
            "receive_lag_ms_p50_p95_p99": summary[2],
        }
    )
)
