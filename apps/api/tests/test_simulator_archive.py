from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.api import app

CLIENT = TestClient(app)
RUN = "8e6cf322-6143-4d10-a279-11824d04b142"
START = "2026-01-01T00:00:00Z"


def put_header(path, name, value):
    (path / name).write_text(json.dumps(value) + "\n", encoding="utf-8")


def sample(tick, run=RUN, metric="rack_temp_c", value=29.4):
    return {
        "asset_id": "rack-a01",
        "metric": metric,
        "unit": "C",
        "quality": "good",
        "value": value,
        "run_id": run,
        "sequence": tick,
        "ts": f"2026-01-01T00:00:{tick:02}Z",
    }


@pytest.fixture
def recording(tmp_path, monkeypatch):
    monkeypatch.setenv("SIMULATOR_RECORDINGS_ROOT", str(tmp_path))
    archive = tmp_path / "runs" / RUN
    archive.mkdir(parents=True)
    put_header(
        archive,
        "metadata.json",
        {
            "source_start": START,
            "seed": 2**63,
            "step_ns": 1_000_000_000,
            "run_id": RUN,
            "model_version": "test-model",
        },
    )
    put_header(archive, "end.json", {"audit_time": START, "reason": "complete"})
    (archive / "frames.ndjson").write_text(
        "".join(json.dumps({"tick": tick, "samples": [sample(tick)]}) + "\n" for tick in range(4)),
        encoding="utf-8",
    )
    return archive


def test_archive_disabled_by_default(monkeypatch):
    monkeypatch.delenv("SIMULATOR_RECORDINGS_ROOT", raising=False)
    assert CLIENT.get("/simulator/runs").json() == {"enabled": False, "runs": []}
    assert CLIENT.get(f"/simulator/runs/{RUN}").status_code == 404


def test_read_only_archive_preserves_identity_quality_and_window(recording):
    listing = CLIENT.get("/simulator/runs")
    assert listing.headers["cache-control"] == "no-store"
    assert listing.json()["runs"][0]["seed"] == str(2**63)
    response = CLIENT.get(f"/simulator/runs/{RUN}?start_tick=1&limit=2")
    assert response.status_code == 200
    body = response.json()
    assert body["signals"] == [["rack-a01", "rack_temp_c", "C"]]
    assert [frame["tick"] for frame in body["frames"]] == [1, 2]
    assert body["frames"][0]["quality"] == ["good"]
    assert body["has_more"]
    assert not CLIENT.get(f"/simulator/runs/{RUN}?start_tick=3").json()["has_more"]
    assert CLIENT.get(f"/simulator/runs/{RUN}?limit=301").status_code == 422
    assert CLIENT.get(f"/simulator/runs/{RUN}?start_tick=3600").status_code == 422
    assert CLIENT.delete(f"/simulator/runs/{RUN}").status_code == 405


def test_incomplete_and_incompatible_recordings_are_not_served(recording):
    (recording / "frames.ndjson").write_text(
        json.dumps({"tick": 0, "samples": [sample(0, str(UUID(int=1)))]}) + "\n",
        encoding="utf-8",
    )
    assert CLIENT.get(f"/simulator/runs/{RUN}").status_code == 409
    (recording / "end.json").unlink()
    assert CLIENT.get("/simulator/runs").json()["runs"] == []
    assert CLIENT.get(f"/simulator/runs/{RUN}").status_code == 404


def test_archive_rejects_symlink_files_and_directories(recording, tmp_path):
    frame_path = recording / "frames.ndjson"
    outside = tmp_path / "outside.ndjson"
    frame_path.rename(outside)
    frame_path.symlink_to(outside)
    assert CLIENT.get(f"/simulator/runs/{RUN}").status_code == 409
    outside_dir = tmp_path / "other"
    recording.rename(outside_dir)
    recording.symlink_to(outside_dir, target_is_directory=True)
    assert CLIENT.get("/simulator/runs").json()["runs"] == []
    assert CLIENT.get(f"/simulator/runs/{RUN}").status_code == 404


def test_archive_matches_exact_frames_from_real_go_cli(tmp_path, monkeypatch):
    binary = os.getenv("M3_TEST_SIMULATOR")
    if not binary:
        pytest.skip("Set M3_TEST_SIMULATOR to a built Go simulator")
    monkeypatch.setenv("SIMULATOR_RECORDINGS_ROOT", str(tmp_path))
    config = Path(__file__).resolve().parents[1] / "app" / "config"
    subprocess.run(
        [
            binary,
            "--runtime",
            str(tmp_path),
            "--config",
            str(config),
            "--listen=",
            "--broker=",
            "--ticks=8",
            "--step=1s",
            "--speed=100",
            "--seed=81",
            f"--start={START}",
        ],
        timeout=15,
        check=True,
    )
    (saved,) = (tmp_path / "runs").iterdir()
    replay = subprocess.run([binary, "--replay", str(saved)], capture_output=True, text=True, timeout=15, check=True)
    expected = [json.loads(line) for line in replay.stdout.splitlines()]
    runs = CLIENT.get("/simulator/runs").json()["runs"]
    assert [r["run_id"] for r in runs] == [saved.name]
    payload = CLIENT.get(f"/simulator/runs/{saved.name}").json()
    assert len(payload["frames"]) == 8
    assert len(payload["signals"]) == 26
    for actual, original in zip(payload["frames"], expected, strict=True):
        assert actual["tick"] == original["tick"]
        assert actual["ts"] == original["samples"][0]["ts"]
        assert actual["values"] == [sample["value"] for sample in original["samples"]]
        assert actual["quality"] == [sample["quality"] for sample in original["samples"]]
