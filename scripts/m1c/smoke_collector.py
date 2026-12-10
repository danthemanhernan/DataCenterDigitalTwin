"""Check Collector health, OTLP metric delivery, and Collector self-metrics."""

import argparse
import json
import re
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


def fetch(url, data=None):
    headers = {"Content-Type": "application/json"} if data is not None else {}
    with urlopen(Request(url, data=data, headers=headers), timeout=2) as response:  # noqa: S310 - local smoke targets
        return response.read().decode()


def wait_until(label, probe, timeout):
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            if probe():
                return
        except (OSError, URLError) as error:
            last_error = error
        time.sleep(0.2)
    raise RuntimeError(f"{label} did not become ready within {timeout}s; last error: {last_error}")


def exercise(host, health_port, otlp_port, metrics_port, self_port):
    root = f"http://{host}"
    wait_until("Collector health", lambda: fetch(f"{root}:{health_port}/"), 45)
    body = {
        "resourceMetrics": [
            {
                "scopeMetrics": [
                    {
                        "metrics": [
                            {
                                "name": "m1c_smoke_value",
                                "gauge": {"dataPoints": [{"timeUnixNano": str(time.time_ns()), "asInt": "42"}]},
                            }
                        ]
                    }
                ]
            }
        ]
    }
    response = json.loads(fetch(f"{root}:{otlp_port}/v1/metrics", json.dumps(body).encode()))
    if response.get("partialSuccess", {}).get("rejectedDataPoints", 0) not in (0, "0"):
        raise RuntimeError(f"Collector rejected the fixture: {response}")
    wait_until(
        "scraped fixture value",
        lambda: re.search(
            r"^m1c_smoke_value(?:\{[^\n]*\})? 42(?:\.0)?$", fetch(f"{root}:{metrics_port}/metrics"), re.M
        ),
        15,
    )
    wait_until(
        "Collector self-metrics",
        lambda: "otelcol_receiver_accepted_metric_points" in fetch(f"{root}:{self_port}/metrics"),
        15,
    )
    print("Collector healthy; OTLP fixture 42 and receiver self-metrics visible")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name, port in (("health", 13133), ("otlp", 4318), ("metrics", 9464), ("self", 8888)):
        parser.add_argument(f"--{name}-port", type=int, default=port)
    args = parser.parse_args()
    exercise("127.0.0.1", args.health_port, args.otlp_port, args.metrics_port, args.self_port)


if __name__ == "__main__":
    main()
