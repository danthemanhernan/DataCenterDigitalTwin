"""Summarize saved trials without rerunning a workload."""

import json
import statistics
import sys
from pathlib import Path


def mib(value):
    amount = value.split(" / ")[0]
    for unit, factor in [
        ("GiB", 1024),
        ("MiB", 1),
        ("KiB", 1 / 1024),
        ("B", 1 / 1024**2),
    ]:
        if amount.endswith(unit):
            return float(amount.removesuffix(unit)) * factor
    raise ValueError(amount)


for filename in sys.argv[1:]:
    data = json.loads(Path(filename).read_text())
    print(filename)
    for language in ["python", "go", "go-sync"]:
        for rate in [1000, 0]:
            trials = [
                r
                for r in data["trials"]
                if r["language"] == language and r["rate"] == rate
            ]
            if not trials:
                continue
            memory = [
                statistics.median(mib(s["MemUsage"]) for s in r["resources"])
                for r in trials
                if r["resources"]
            ]
            print(
                json.dumps(
                    {
                        "language": language,
                        "offered_rate": rate,
                        "trials": len(trials),
                        "completion_seconds_median": statistics.median(
                            r["completion_seconds"] for r in trials
                        ),
                        "completion_seconds_range": [
                            min(r["completion_seconds"] for r in trials),
                            max(r["completion_seconds"] for r in trials),
                        ],
                        "receive_p95_ms_median": statistics.median(
                            r["receive_lag_ms_p50_p95_p99"][1] for r in trials
                        ),
                        "receive_p99_ms_median": statistics.median(
                            r["receive_lag_ms_p50_p95_p99"][2] for r in trials
                        ),
                        "memory_mib_median": statistics.median(memory)
                        if memory
                        else None,
                        "cpu_percent_median": statistics.median(
                            r["sampled_cpu_percent_median"] for r in trials
                        ),
                        "all_samples_stored_once": all(
                            r["stored"] == r["unique"] == r["sent"] for r in trials
                        ),
                        "rows_needing_tail_marker": [
                            r["sent"] - r["stored_before_tail_marker"] for r in trials
                        ],
                    }
                )
            )
