"""Regenerate fixed Python-path fixtures; clock and baseline choice are test inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from unittest.mock import patch

from app import logic

ROOT = Path(__file__).resolve().parents[2]
DESTINATION = ROOT / "docs/contracts/fixtures/cooling.json"
START = datetime(2026, 1, 1, 12, tzinfo=UTC)
CONTROL = {
    "scenario": "cooling_degradation",
    "scenario_id": "cooling_degradation-00000000-0000-0000-0000-000000000001",
    "correlation_id": "00000000-0000-0000-0000-000000000002",
    "activated_at": START.isoformat(),
    "expires_at": (START + timedelta(seconds=30)).isoformat(),
    "duration_seconds": 30,
    "parameters": {},
}


def timestamp(value):
    return value.astimezone(UTC).isoformat(timespec="milliseconds")


def generate():
    fixtures = []
    for phase, seconds in [("normal", 0), ("degraded", 24), ("restored", 31)]:
        now = START + timedelta(seconds=seconds)
        rng = Random(20261206)
        with (
            patch.object(logic, "utc_now", return_value=now),
            patch.object(logic, "choice", rng.choice),
        ):
            points = (
                logic.generate_cooling_degradation_points(CONTROL)
                if phase == "degraded"
                else logic.generate_simulated_points()
            )
            for point in points:
                topic = logic.topic_for(point["asset_type"], point["asset_id"])
                # Same fields and serialization as simulator.main's MQTT publish block.
                payload = {
                    "metric": point["metric"],
                    "value": point["value"],
                    "unit": point["unit"],
                    "ts": logic.serialize_timestamp(point["ts"]),
                    "quality": "good",
                }
                row = logic.normalize_message(
                    topic, logic.parse_payload(json.dumps(payload).encode())
                )
                for key in ("ts", "ingested_at"):
                    row[key] = timestamp(row[key])
                fixtures.append(
                    {
                        "phase": phase,
                        "topic": topic,
                        "payload": payload,
                        "expected": row,
                    }
                )
    hashes = {}
    for name in [
        "logic.py",
        "simulator.py",
        "ingest.py",
        "config/point_order.json",
        "config/alarm_rules.json",
        "config/metric_units.json",
        "config/zone_by_asset.json",
        "config/baseline_choices.json",
        "config/scenario_profiles.json",
    ]:
        hashes[name] = hashlib.sha256(
            (ROOT / "apps/api/app" / name).read_bytes()
        ).hexdigest()
    return {
        "fixture_version": 1,
        "site": "DC-SJC-LAB",
        "baseline_commit": "de19073cb56a9aab541216adb2e5c79a2642c1a7",
        "provenance": "Generated from the Python model and normalizer with injected clock and seeded choice; not live or Ignition capture.",
        "choice_seed": 20261206,
        "source_sha256": hashes,
        "scenario_control": CONTROL,
        "samples": fixtures,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    # Environment-specific site configuration must not change a portable fixture.
    with patch.object(logic, "SITE_NAME", "DC-SJC-LAB"):
        result = generate()
    if args.check:
        assert result == json.loads(DESTINATION.read_text()), (
            "Fixture drift; review before regenerating"
        )
        print("PASS: 78 fixed Python-path wire/storage fixtures match")
    else:
        DESTINATION.write_text(json.dumps(result, indent=2) + "\n")
