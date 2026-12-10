"""Exercise the running FastAPI app and confirm the real Collector received a span."""

import re

from smoke_collector import fetch, wait_until

METRICS = "http://127.0.0.1:8888/metrics"
HEALTH = "http://127.0.0.1:18080/health"


def accepted_spans():
    total = 0.0
    for value in re.findall(
        r"^otelcol_receiver_accepted_spans(?:_total)?(?:\{[^\n]*\})? ([0-9.eE+\-]+)$",
        fetch(METRICS),
        re.M,
    ):
        total += float(value)
    return total


if __name__ == "__main__":
    before = accepted_spans()
    wait_until("actual API health", lambda: '"status":"ok"' in fetch(HEALTH), 30)
    wait_until("Collector accepted a real API span", lambda: accepted_spans() > before, 20)
    print("API health request reached Collector as an OTLP span")
