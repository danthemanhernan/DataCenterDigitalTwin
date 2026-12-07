"""Production Python normalizer, with the same fixture mix and checksum as Go."""

import argparse
import json
import time
from pathlib import Path

from app.logic import normalize_message, parse_payload

parser = argparse.ArgumentParser()
parser.add_argument("--count", type=int, default=400000)
args = parser.parse_args()
fixtures = json.loads(
    (Path(__file__).resolve().parents[1] / "testdata/normalization.json").read_text()
)
packets = [
    (
        f["topic"],
        json.dumps(f["payload"], separators=(",", ":"), sort_keys=True).encode(),
    )
    for f in fixtures
]


def process(count):
    checksum = 0.0
    for index in range(count):
        topic, payload = packets[index % len(packets)]
        row = normalize_message(topic, parse_payload(payload))
        checksum += row["value"] + row["severity_score"]
    return checksum


process(10000)
start = time.perf_counter()
checksum = process(args.count)
elapsed = time.perf_counter() - start
print(
    json.dumps(
        {
            "language": "python",
            "count": args.count,
            "seconds": elapsed,
            "samples_per_second": args.count / elapsed,
            "checksum": checksum,
        }
    )
)
