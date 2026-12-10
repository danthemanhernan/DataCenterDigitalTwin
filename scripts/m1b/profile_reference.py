"""Generate controlled observations from the unchanged Python model (not its PRNG)."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app import logic

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/testing/m1b/python-profiles.json"
parser = argparse.ArgumentParser()
parser.add_argument("--check", action="store_true")
args = parser.parse_args()
epoch = datetime(2026, 1, 1, tzinfo=UTC)
logic.choice = lambda values: values[2]
rows = []
for scenario in ["normal", *logic.SCENARIO_PROFILES]:
    for tick in [0, 25, 55, 80, 99]:
        logic.utc_now = lambda tick=tick: epoch + timedelta(seconds=tick)
        control = {"activated_at": epoch, "expires_at": epoch + timedelta(seconds=100)}
        points = (
            logic.generate_simulated_points()
            if scenario == "normal"
            else logic.generate_profiled_points(scenario, control)
        )
        for point in points:
            point["ts"] = point["ts"].isoformat().replace("+00:00", "Z")
        rows.append({"scenario": scenario, "tick": tick, "points": points})
text = json.dumps(rows, indent=2) + "\n"
if args.check:
    assert OUT.read_text() == text, "Python reference drift"
else:
    OUT.write_text(text)
print(f"{len(rows) * 26} controlled Python observations")
