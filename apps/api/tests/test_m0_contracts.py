from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from random import Random

import pytest

from app import ingest, logic, simulator

FIXTURE = json.loads((Path(__file__).resolve().parents[3] / "docs/contracts/fixtures/cooling.json").read_text())


def ts(value):
    return value.astimezone(UTC).isoformat(timespec="milliseconds")


@pytest.mark.parametrize(
    "sample", FIXTURE["samples"], ids=lambda s: f"{s['phase']}:{s['topic']}:{s['payload']['metric']}"
)
def test_fixed_python_normalization(sample, monkeypatch):
    monkeypatch.setattr(logic, "SITE_NAME", FIXTURE["site"])
    monkeypatch.setattr(logic, "utc_now", lambda: logic.parse_timestamp(sample["expected"]["ingested_at"]))
    row = logic.normalize_message(sample["topic"], logic.parse_payload(json.dumps(sample["payload"]).encode()))
    row["ts"], row["ingested_at"] = ts(row["ts"]), ts(row["ingested_at"])
    assert row == sample["expected"]
    assert list(row) == ingest.TELEMETRY_COLUMNS


@pytest.mark.parametrize("phase", ["normal", "degraded", "restored"])
def test_actual_simulator_publish_block_matches_fixture(phase, monkeypatch):
    expected = [s for s in FIXTURE["samples"] if s["phase"] == phase]
    published = []

    class TickComplete(Exception):
        pass

    class Client:
        def connect(self, *args, **kwargs):
            pass

        def publish(self, topic, payload, qos):
            assert qos == 0
            published.append({"topic": topic, "payload": json.loads(payload)})

    def finish_tick(seconds):
        raise TickComplete

    rng = Random(FIXTURE["choice_seed"])
    monkeypatch.setattr(simulator.mqtt, "Client", lambda *args, **kwargs: Client())
    monkeypatch.setattr(simulator, "MQTT_TOPIC_ROOT", "dc/telemetry")
    monkeypatch.setattr(
        simulator, "get_active_simulator_scenario", lambda: FIXTURE["scenario_control"] if phase == "degraded" else None
    )
    monkeypatch.setattr(simulator, "emit_domain_event", lambda **kwargs: None)
    monkeypatch.setattr(simulator.time, "sleep", finish_tick)
    monkeypatch.setattr(logic, "utc_now", lambda: logic.parse_timestamp(expected[0]["payload"]["ts"]))
    monkeypatch.setattr(logic, "choice", rng.choice)
    with pytest.raises(TickComplete):
        simulator.main()
    assert published == [{"topic": s["topic"], "payload": s["payload"]} for s in expected]


def test_fixture_source_provenance():
    root = Path(__file__).resolve().parents[1] / "app"
    for name, digest in FIXTURE["source_sha256"].items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, f"Review contract drift in {name}"


@pytest.mark.parametrize("value,status", [(31.9, "normal"), (32, "warning"), (38, "critical")])
def test_inclusive_rack_thresholds(value, status):
    assert logic.determine_alarm("rack_temp_c", value)[0] == status


@pytest.mark.parametrize("value,status", [(30.1, "normal"), (30, "warning"), (20, "critical")])
def test_inverse_ups_thresholds(value, status):
    assert logic.determine_alarm("ups_battery_pct", value)[0] == status


def test_missing_unit_quality_and_topic_identity(monkeypatch):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(logic, "utc_now", lambda: now)
    row = logic.normalize_message(
        "custom/root/other/unknown", {"metric": "unmapped", "value": "1.25", "asset_id": "ignored"}
    )
    assert (row["asset_type"], row["asset_id"], row["zone"]) == ("other", "unknown", "unknown")
    assert (row["unit"], row["quality"], row["status"], row["value"]) == ("", "good", "normal", 1.25)
    assert row["ts"] == row["ingested_at"] == now
    explicit_null = logic.normalize_message("x/rack/a", {"metric": "m", "value": 1, "unit": None, "quality": None})
    assert explicit_null["unit"] is None and explicit_null["quality"] is None


@pytest.mark.parametrize("payload,error", [(b"{", ValueError), (b"[]", AttributeError), (b'{"ts":1}', TypeError)])
def test_parser_rejects_current_invalid_forms(payload, error):
    with pytest.raises(error):
        logic.parse_payload(payload)


def test_missing_source_time_uses_receive_clock_window():
    before = datetime.now(UTC)
    payload = logic.parse_payload(b'{"metric":"m","value":1}')
    assert before <= payload["ts"] <= datetime.now(UTC)


def test_known_python_idle_and_failed_batch_behavior(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(ingest.time, "monotonic", lambda: clock[0])
    row = FIXTURE["samples"][0]["expected"]

    class Client:
        def insert(self, **kwargs):
            raise RuntimeError("database unavailable")

    buffer = ingest.TelemetryBuffer(Client(), batch_size=100, flush_seconds=5)
    buffer.add(row)
    clock[0] = 6
    # Advancing time does not run a timer: a new arrival is required.
    assert len(buffer.rows) == 1
    with pytest.raises(RuntimeError, match="database unavailable"):
        buffer.add(row)
    # Characterization of the bug, not desired future worker behavior.
    assert buffer.rows == []
