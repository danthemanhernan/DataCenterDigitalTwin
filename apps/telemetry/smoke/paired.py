"""Bounded isolated paired-collector runner. Use --output to preserve evidence."""

import argparse
import json
import subprocess
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument(
    "--enforce-performance",
    action="store_true",
    help="Enforce local short-workload review targets",
)
parser.add_argument(
    "--output", type=Path, default=ROOT.parents[2] / "docs/testing/m1/paired.json"
)
args = parser.parse_args()
command = [
    "docker",
    "compose",
    "-p",
    "dc-m1-pair-" + uuid4().hex[:8],
    "-f",
    str(ROOT / "paired.yaml"),
]


def compose(*items, timeout=45):
    result = subprocess.run(
        command + list(items), capture_output=True, text=True, timeout=timeout
    )
    if result.returncode:
        raise RuntimeError(f"{' '.join(items)}\n{result.stdout}\n{result.stderr}")
    return result.stdout


try:
    compose("build", timeout=600)
    compose(
        "up",
        "-d",
        "--wait",
        "--wait-timeout",
        "90",
        "mqtt",
        "clickhouse",
        "ingester",
        "python",
        timeout=120,
    )
    deadline = time.monotonic() + 45
    while "MQTT subscribed" not in compose(
        "logs", "ingester"
    ) or "Subscribed to" not in compose("logs", "python"):
        if time.monotonic() > deadline:
            raise AssertionError("subscription readiness timeout")
        time.sleep(0.2)
    # Restart repeats versioned idempotent shadow migration against an existing table.
    previous = compose("logs", "ingester").count("MQTT subscribed")
    compose("restart", "ingester")
    deadline = time.monotonic() + 30
    while compose("logs", "ingester").count("MQTT subscribed") <= previous:
        if time.monotonic() > deadline:
            raise AssertionError("repeat migration/restart timeout")
        time.sleep(0.2)
    output = compose("run", "--rm", "-T", "--no-deps", "driver", timeout=90)
    data = json.loads(output.splitlines()[-1])
    compose("stop", "ingester")
    compose(
        "exec",
        "-T",
        "mqtt",
        "mosquitto_pub",
        "-t",
        "dc/telemetry/test/m1-disconnected",
        "-m",
        '{"metric":"probe","value":1}',
    )
    previous = compose("logs", "ingester").count("MQTT subscribed")
    compose("start", "ingester")
    deadline = time.monotonic() + 30
    while compose("logs", "ingester").count("MQTT subscribed") <= previous:
        if time.monotonic() > deadline:
            raise AssertionError("QoS0 gap restart timeout")
        time.sleep(0.2)
    time.sleep(0.5)
    gap = compose(
        "exec",
        "-T",
        "clickhouse",
        "clickhouse-client",
        "--password",
        "smoke-only",
        "--query",
        "SELECT count() FROM dc_twin.telemetry_go_shadow WHERE asset_id = 'm1-disconnected'",
    )
    assert int(gap.strip()) == 0, "QoS0 disconnected packet unexpectedly replayed"
    data["qos0_disconnected_rows_recovered"] = 0
    data["migration_reapplied"] = True
    events = [
        json.loads(line)
        for line in compose("logs", "--no-log-prefix", "ingester").splitlines()
        if line.strip()
    ]
    assert events and all("level" in e and "msg" in e for e in events), (
        "unstructured Go log"
    )
    data["structured_log_events"] = len(events)
    if args.enforce_performance:
        assert data["local_latency_target_met"], data
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps({k: v for k, v in data.items() if k != "metrics"}, indent=2))
except BaseException:
    print(compose("logs", "--no-color", "--tail", "50"))
    raise
finally:
    compose("down", "--volumes", "--remove-orphans", timeout=90)
