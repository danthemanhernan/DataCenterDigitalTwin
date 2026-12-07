"""Isolated, alternating collector trials against the same MQTT/ClickHouse services."""

import argparse
import json
import os
import platform
import statistics
import subprocess
import threading
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--trials", type=int, default=3)
parser.add_argument("--output", type=Path, default=ROOT / "stack-results.json")
parser.add_argument("--batch-size", type=int, default=100)
args = parser.parse_args()
environment = {**os.environ, "BENCH_BATCH_SIZE": str(args.batch_size)}
metadata = {
    "host": platform.platform(),
    "batch_size": args.batch_size,
    "flush_seconds": 0.2,
    "trials_per_case": args.trials,
    "images": {},
}
command = [
    "docker",
    "compose",
    "-p",
    f"dc-bench-{uuid4().hex[:8]}",
    "-f",
    str(ROOT / "compose.yaml"),
    "--profile",
    "bench",
]


def compose(*args, **kwargs):
    return subprocess.run(
        command + list(args),
        check=True,
        capture_output=True,
        text=True,
        env=environment,
        **kwargs,
    ).stdout


def monitor(container, stop, samples):
    while not stop.is_set():
        result = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{json .}}", container],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0 and result.stdout.strip():
            samples.append(json.loads(result.stdout))
        stop.wait(0.2)


results = []
try:
    compose("build", timeout=600)
    compose("up", "-d", "mqtt", "clickhouse", timeout=120)
    for trial in range(args.trials):
        languages = ["python", "go", "go-sync"]
        languages = (
            languages[trial % len(languages) :] + languages[: trial % len(languages)]
        )
        for rate, count in [(1000, 2000), (0, 10000)]:
            for language in languages:
                compose("up", "-d", language, timeout=120)
                deadline = time.monotonic() + 45
                marker = "Subscribed to" if language == "python" else "MQTT subscribed"
                while marker not in compose("logs", language):
                    if time.monotonic() > deadline:
                        raise RuntimeError("subscription readiness timed out")
                    time.sleep(0.2)
                container = compose("ps", "-q", language).strip()
                image_id = subprocess.check_output(
                    ["docker", "inspect", "--format", "{{.Image}}", container],
                    text=True,
                ).strip()
                image_info = json.loads(
                    subprocess.check_output(
                        ["docker", "image", "inspect", image_id], text=True
                    )
                )[0]
                metadata["images"][language] = {
                    "id": image_id,
                    "architecture": image_info["Architecture"],
                }
                stopped = threading.Event()
                samples = []
                thread = threading.Thread(
                    target=monitor, args=(container, stopped, samples), daemon=True
                )
                thread.start()
                try:
                    output = compose(
                        "run",
                        "--rm",
                        "-T",
                        "--no-deps",
                        "driver",
                        "python",
                        "/bench/driver.py",
                        "--rate",
                        str(rate),
                        "--count",
                        str(count),
                        timeout=120,
                    )
                    result = json.loads(output.splitlines()[-1])
                    result.update(language=language, trial=trial + 1, resources=samples)
                    cpu = [float(s["CPUPerc"].rstrip("%")) for s in samples]
                    result["sampled_cpu_percent_median"] = (
                        statistics.median(cpu) if cpu else None
                    )
                    results.append(result)
                    args.output.write_text(
                        json.dumps(
                            {"environment": metadata, "trials": results}, indent=2
                        )
                        + "\n"
                    )
                    print(
                        json.dumps(
                            {k: v for k, v in result.items() if k != "resources"}
                        ),
                        flush=True,
                    )
                finally:
                    stopped.set()
                    thread.join(timeout=5)
                    compose("stop", language, timeout=60)
                    compose("rm", "-f", language)
except subprocess.CalledProcessError as error:
    print(error.stdout, error.stderr)
    print(compose("logs", "--no-color", "--tail", "100"))
    raise
except BaseException:
    print(compose("logs", "--no-color", "--tail", "100"))
    raise
finally:
    compose("down", "--volumes", "--remove-orphans")
