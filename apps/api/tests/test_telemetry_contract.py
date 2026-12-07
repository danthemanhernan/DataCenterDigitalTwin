"""Keep the Go migration fixtures tied to the current Python normalizer."""

import json
from datetime import UTC, datetime
from pathlib import Path

from app import logic


def test_shared_normalization_contract(monkeypatch):
    monkeypatch.setattr(logic, "SITE_NAME", "DC-SJC-LAB")
    monkeypatch.setattr(logic, "utc_now", lambda: datetime(2026, 12, 5, 12, 0, 1, tzinfo=UTC))
    fixture_path = Path(__file__).resolve().parents[2] / "telemetry/testdata/normalization.json"
    for fixture in json.loads(fixture_path.read_text()):
        row = logic.normalize_message(fixture["topic"], logic.parse_payload(json.dumps(fixture["payload"]).encode()))
        for key in ("ts", "ingested_at"):
            row[key] = row[key].strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        assert row == fixture["expected"]
