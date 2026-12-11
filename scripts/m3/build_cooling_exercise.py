"""Record and verify the published browser exercise from the Go simulator."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "apps/api/app/config"
FIXTURES = ROOT / "apps/operator-console/src/fixtures"
FAULT, REVIEW, RESTORE, FRAMES = 6, 38, 39, 51
START = "2026-01-01T00:00:00Z"
SEED = 42


def run(*command):
    return subprocess.run(
        command, text=True, capture_output=True, check=True, timeout=30
    ).stdout


def record(binary, *, fault):
    with tempfile.TemporaryDirectory(prefix="cooling-exercise-") as temp:
        root = Path(temp)
        schedule = root / "schedule.json"
        schedule.write_text(
            json.dumps(
                [
                    {
                        "tick": FAULT,
                        "command": {
                            "action": "fault",
                            "scenario": "cooling_degradation",
                            "duration_ns": 40_000_000_000,
                        },
                    },
                    {"tick": RESTORE, "command": {"action": "restore"}},
                ]
                if fault
                else []
            ),
            encoding="utf-8",
        )
        runtime = root / "runtime"
        run(
            binary,
            "--config",
            str(CONFIG),
            "--runtime",
            str(runtime),
            "--schedule",
            str(schedule),
            "--listen=",
            "--broker=",
            "--step=1s",
            f"--ticks={FRAMES}",
            f"--start={START}",
            f"--seed={SEED}",
            "--speed=100",
        )
        (saved,) = (runtime / "runs").iterdir()
        replay = [
            json.loads(line)
            for line in run(binary, "--replay", str(saved)).splitlines()
        ]
        original = [
            json.loads(line)
            for line in (saved / "frames.ndjson")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        meta = json.loads((saved / "metadata.json").read_text(encoding="utf-8"))
        if replay != original or len(replay) != FRAMES:
            raise ValueError("Go CLI replay diverged from the completed recording")

    def samples(frame):
        return frame["samples"]

    keys = [(r["asset_id"], r["metric"], r["unit"]) for r in samples(replay[0])]
    frames = [[r["value"] for r in samples(frame)] for frame in replay]
    for frame in replay:
        if [(r["asset_id"], r["metric"], r["unit"]) for r in samples(frame)] != keys:
            raise ValueError("Equipment signal catalogue changed within recording")
    alarms = json.loads((CONFIG / "alarm_rules.json").read_text(encoding="utf-8"))
    rules = alarms["rack_temp_c"]
    supply_warn = alarms["hvac_supply_temp_c"]["warn"]

    def values(asset, metric):
        (index,) = (
            i
            for i, (asset_id, name, _) in enumerate(keys)
            if (asset_id, name) == (asset, metric)
        )
        return [f[index] for f in frames]

    hot, peer = values("rack-a01", "rack_temp_c"), values("rack-b02", "rack_temp_c")
    suspect, standby = (
        values("hvac-1", "hvac_supply_temp_c"),
        values("hvac-2", "hvac_supply_temp_c"),
    )
    if fault and (
        not rules["warn"] <= hot[REVIEW] < rules["crit"]
        or max(hot + peer) >= rules["crit"]
    ):
        raise ValueError("Expected a rack warning, not a rack critical")
    if fault and not (hot[REVIEW] > peer[REVIEW] and suspect[REVIEW] > standby[REVIEW]):
        raise ValueError("Recording no longer shows the intended diagnostic cues")
    if fault and not all(
        hot[i] < rules["warn"] and suspect[i] < supply_warn
        for i in range(RESTORE, RESTORE + 3)
    ):
        raise ValueError(
            "Recorded restoration did not reach the exercise's recovery criterion"
        )
    payload = {
        "schema": 1,
        "modelVersion": meta["model_version"],
        "seed": SEED,
        "sourceStart": START,
        "stepMs": 1000,
        "faultTick": FAULT if fault else None,
        "reviewTick": REVIEW if fault else None,
        "restoreTick": RESTORE if fault else None,
        "warnC": rules["warn"],
        "critC": rules["crit"],
        "supplyWarnC": supply_warn,
        "signals": keys,
        "frames": frames,
    }
    digest = hashlib.sha256(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()
    payload["traceId"] = digest[:12]
    return json.dumps(payload, separators=(",", ":")) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, fault in (("cooling-exercise", True), ("cooling-baseline", False)):
        output = FIXTURES / f"{name}.json"
        payload = record(str(args.binary.resolve()), fault=fault)
        if args.check:
            if payload != output.read_text(encoding="utf-8"):
                parser.exit(
                    1, f"Generated {name} differs from the checked-in fixture\n"
                )
        else:
            output.write_text(payload, encoding="utf-8")
        print(
            f"Verified exact Go replay: {name}, {FRAMES} frames, trace {json.loads(payload)['traceId']}"
        )


if __name__ == "__main__":
    main()
