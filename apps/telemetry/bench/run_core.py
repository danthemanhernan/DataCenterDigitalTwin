"""Alternating isolated-process trials; excludes compilation and startup from timings."""

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--count", type=int, default=400000)
parser.add_argument("--trials", type=int, default=5)
parser.add_argument("--output", type=Path, default=ROOT / "bench/core-results.json")
args = parser.parse_args()
binary = Path(os.environ.get("TMPDIR", "/tmp")) / "dc-telemetry-bench"
architecture = {"arm64": "arm64", "x86_64": "amd64"}[platform.machine()]
build_env = {**os.environ, "GOARCH": architecture}
subprocess.run(
    ["go", "build", "-o", str(binary), "./cmd/bench"],
    cwd=ROOT,
    env=build_env,
    check=True,
)
environment = {
    **os.environ,
    "PYTHONPATH": str(REPO / "apps/api"),
    "SITE_NAME": "DC-SJC-LAB",
}
commands = {
    "python": [sys.executable, str(ROOT / "bench/core.py"), "--count", str(args.count)],
    "go": [str(binary), "-count", str(args.count)],
}
results = []
for trial in range(args.trials):
    for language in ["python", "go"] if trial % 2 == 0 else ["go", "python"]:
        result = subprocess.run(
            commands[language],
            cwd=ROOT,
            env=environment,
            text=True,
            capture_output=True,
            check=True,
        )
        sample = json.loads(result.stdout)
        sample["trial"] = trial + 1
        results.append(sample)
        print(json.dumps(sample), flush=True)
assert len({r["checksum"] for r in results}) == 1
summary = {
    language: {
        "median_samples_per_second": statistics.median(
            r["samples_per_second"] for r in results if r["language"] == language
        ),
        "min_samples_per_second": min(
            r["samples_per_second"] for r in results if r["language"] == language
        ),
        "max_samples_per_second": max(
            r["samples_per_second"] for r in results if r["language"] == language
        ),
    }
    for language in commands
}
args.output.write_text(
    json.dumps(
        {
            "environment": {
                "platform": platform.platform(),
                "machine": platform.machine(),
                "go_binary_architecture": architecture,
                "python": sys.version,
                "go": subprocess.check_output(["go", "version"], text=True).strip(),
            },
            "summary": summary,
            "trials": results,
        },
        indent=2,
    )
    + "\n"
)
print(json.dumps(summary, indent=2))
