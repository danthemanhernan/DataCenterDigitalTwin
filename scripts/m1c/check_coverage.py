"""Fail if the rendered product service or app set drifts from the M1C inventory."""

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / "docs/testing/m1c/coverage.csv"
FIELDS = ("metrics today", "traces today", "logs today", "next source")


def check(rendered, matrix, browser_apps):
    expected = {("compose", name) for name in rendered["services"]}
    expected.update(("browser", name) for name in browser_apps)
    seen = set()
    for row in matrix:
        key = row["kind"], row["name"]
        if key in seen or not all(row[field].strip() for field in FIELDS):
            raise ValueError(f"duplicate or incomplete inventory entry: {key}")
        seen.add(key)
    if expected != seen:
        raise ValueError(f"missing: {sorted(expected - seen)}; obsolete: {sorted(seen - expected)}")
    return len(seen)


def main():
    apps = [p.parent.relative_to(ROOT).as_posix() for p in ROOT.glob("apps/*/package.json")]
    with MATRIX.open(encoding="utf-8", newline="") as stream:
        total = check(json.load(sys.stdin), csv.DictReader(stream), apps)
    print(f"Observability inventory covers {total} services/browser entry points")


if __name__ == "__main__":
    main()
