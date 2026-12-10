"""Compare separate simulator processes, pacing, fresh-run identity and saved replay."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser()
parser.add_argument("--binary", type=Path, required=True)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
binary = str(args.binary.resolve())


def run(command):
    result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return result.stdout


with tempfile.TemporaryDirectory(prefix="dc-m1b-repro-") as temp:
    root = Path(temp)
    schedule = root / "schedule.json"
    schedule.write_text(
        json.dumps(
            [
                {
                    "tick": 4,
                    "command": {
                        "action": "fault",
                        "scenario": "cooling_degradation",
                        "duration_ns": 1000000000,
                    },
                },
                {"tick": 16, "command": {"action": "restore"}},
            ]
        )
    )
    results = []
    for index, (seed, speed) in enumerate([(42, 1), (42, 100), (43, 100)]):
        runtime = root / str(index)
        run(
            [
                binary,
                "--config",
                str(ROOT / "apps/api/app/config"),
                "--runtime",
                str(runtime),
                "--broker=",
                "--listen=",
                "--ticks=25",
                "--step=1ms",
                f"--seed={seed}",
                f"--speed={speed}",
                "--start=2026-01-01T00:00:00Z",
                "--schedule",
                str(schedule),
            ]
        )
        (directory,) = (runtime / "runs").iterdir()
        original = [
            json.loads(line)
            for line in (directory / "frames.ndjson").read_text().splitlines()
        ]
        replay = [
            json.loads(line)
            for line in run([binary, "--replay", str(directory)]).splitlines()
        ]
        assert replay == original
        meta = json.loads((directory / "metadata.json").read_text())
        assert meta["seed"] == seed and len(meta["inputs"]["point_order"]) == 26
        results.append((meta, original))

    def process(frames):
        return [
            {
                "tick": frame["tick"],
                "samples": [
                    {
                        k: v
                        for k, v in sample.items()
                        if k not in {"run_id", "sample_id"}
                    }
                    for sample in frame["samples"]
                ],
            }
            for frame in frames
        ]

    assert process(results[0][1]) == process(results[1][1]), (
        "speed changed seeded process trace"
    )
    assert process(results[0][1]) != process(results[2][1]), "seed had no effect"
    ids = [meta["run_id"] for meta, _ in results]
    assert len(set(ids)) == 3
    assert (
        results[0][1][0]["samples"][0]["sample_id"]
        != results[1][1][0]["samples"][0]["sample_id"]
    )
    evidence = {
        "status": "PASS",
        "processes": 3,
        "frames_each": 25,
        "tags_per_frame": 26,
        "same_seed_different_speed_equal_process_trace": True,
        "different_seed_changes_trace": True,
        "distinct_run_ids": ids,
        "original_recording_equals_replay": True,
        "scope": "separate CLI processes; offline, same epoch/step/snapshot/tick-scheduled fault inputs",
    }
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(evidence, indent=2) + "\n")
print(args.output.read_text())
