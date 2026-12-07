"""Run from any directory. Requires Docker Compose; owns only its unique test project."""

import json
import subprocess
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
COMMAND = [
    "docker",
    "compose",
    "-p",
    f"dc-go-smoke-{uuid4().hex[:8]}",
    "-f",
    str(ROOT / "compose.yaml"),
]
FIXTURES = json.loads((ROOT.parent / "testdata/normalization.json").read_text())


def compose(*args, **kwargs):
    return subprocess.run(
        COMMAND + list(args), check=True, text=True, capture_output=True, **kwargs
    ).stdout


def wait_for(check, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except subprocess.CalledProcessError:
            pass
        time.sleep(0.5)
    raise AssertionError("smoke condition timed out")


def rows():
    output = compose(
        "exec",
        "-T",
        "clickhouse",
        "clickhouse-client",
        "--password",
        "smoke-only",
        "--query",
        "SELECT * FROM dc_twin.telemetry_go_shadow FORMAT JSONEachRow",
    )
    return [json.loads(line) for line in output.splitlines()]


def publish():
    for fixture in FIXTURES:
        compose(
            "exec",
            "-T",
            "mqtt",
            "mosquitto_pub",
            "-t",
            fixture["topic"],
            "-m",
            json.dumps(fixture["payload"]),
        )


try:
    compose("up", "-d", "--build", timeout=300)
    wait_for(lambda: "MQTT subscribed" in compose("logs", "ingester"))
    publish()
    wait_for(lambda: len(rows()) == len(FIXTURES))

    # Compare the full multiset, retaining duplicate packets. Ingestion time is a wall-clock field.
    def canonical(row):
        values = {k: v for k, v in row.items() if k != "ingested_at"}
        # ClickHouse emits integral Float64 values as JSON integers. Compare
        # numeric values rather than their incidental JSON spelling.
        values["value"] = float(values["value"])
        return json.dumps(values, sort_keys=True)

    actual = sorted(map(canonical, rows()))
    expected = sorted(canonical(f["expected"]) for f in FIXTURES)
    assert actual == expected, {"actual": actual, "expected": expected}
    # Restart broker, wait for the new subscription, then send another copy of every packet.
    before = compose("logs", "ingester").count("MQTT subscribed")
    compose("restart", "mqtt")
    wait_for(lambda: compose("logs", "ingester").count("MQTT subscribed") > before)
    compose("stop", "clickhouse")
    publish()
    wait_for(lambda: "insert failed; retaining" in compose("logs", "ingester"))
    compose("start", "clickhouse")
    wait_for(lambda: len(rows()) == 2 * len(FIXTURES))
    compose("stop", "ingester")
    state = json.loads(compose("ps", "-a", "--format", "json", "ingester"))
    assert state["ExitCode"] == 0, state
    print(
        "PASS: fixture parity, idle flush, duplicate preservation, broker reconnect, database recovery, shutdown"
    )
except BaseException:
    print(compose("logs", "--no-color"))
    raise
finally:
    compose("down", "--volumes", "--remove-orphans")
