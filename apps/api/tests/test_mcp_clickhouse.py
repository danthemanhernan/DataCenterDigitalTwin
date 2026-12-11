import os
from datetime import UTC, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import api


@pytest.mark.skipif(os.getenv("MCP_CLICKHOUSE_TEST") != "1", reason="Requires disposable ClickHouse")
def test_real_clickhouse_history(monkeypatch):
    start = datetime(2026, 12, 10, tzinfo=UTC)
    client = api.get_client()
    try:
        client.command(
            "CREATE TABLE IF NOT EXISTS telemetry_raw (ts DateTime64(3, 'UTC'), "
            "asset_type String, asset_id String, metric String, value Float64, "
            "unit String, status String) ENGINE=MergeTree ORDER BY (asset_type, asset_id, metric, ts) "
            "SETTINGS index_granularity=2"
        )
        client.insert(
            "telemetry_raw",
            [
                [start + timedelta(seconds=s), "rack", "mcp-fixture", "temperature", v, "C", "normal"]
                for s, v in [(0, 10), (1, 20), (2, 30), (60, 40)]
            ]
            + [
                [start + timedelta(milliseconds=ms), "rack", "mcp-boundary", "temperature", v, "C", "normal"]
                for ms, v in [(249, 10), (250, 20), (749, 30), (750, 40)]
            ]
            + [[start, "rack", f"mcp-wide-{i:03}", "temperature", i, "C", "normal"] for i in range(200)],
            column_names=["ts", "asset_type", "asset_id", "metric", "value", "unit", "status"],
        )
    finally:
        client.close()
    http = TestClient(api.app)
    params = {
        "start_time": start.isoformat(),
        "end_time": (start + timedelta(seconds=60)).isoformat(),
        "asset_id": "mcp-fixture",
        "metric": "temperature",
    }
    response = http.get("/telemetry/aggregate", params={**params, "bucket_seconds": 60})
    assert response.status_code == 200, response.text
    row = response.json()["rows"][0]
    assert row["samples"] == 3
    assert row["average"] == 20
    assert row["minimum"] == 10
    assert row["maximum"] == 30
    assert row["stddev"] == pytest.approx((200 / 3) ** 0.5)
    raw = http.get("/telemetry/query", params={**params, "limit": 2})
    assert raw.status_code == 200, raw.text
    assert raw.json()["truncated"] is True
    assert [row["value"] for row in raw.json()["rows"]] == [30, 20]
    empty = http.get("/telemetry/query", params={**params, "asset_id": "absent"})
    assert empty.json() == {"rows": [], "truncated": False}

    # Different offsets represent the same UTC interval. Both endpoints must
    # include the exact start and exclude the exact end at storage precision.
    offset = timezone(timedelta(hours=-8))
    bounds = {
        "start_time": (start + timedelta(milliseconds=250)).astimezone(offset).isoformat(),
        "end_time": (start + timedelta(milliseconds=750)).isoformat(),
        "asset_type": "rack",
        "asset_id": "mcp-boundary",
        "metric": "temperature",
    }
    raw = http.get("/telemetry/query", params=bounds)
    assert raw.status_code == 200, raw.text
    assert [r["value"] for r in raw.json()["rows"]] == [30, 20]
    aggregate = http.get("/telemetry/aggregate", params={**bounds, "bucket_seconds": 1})
    assert aggregate.status_code == 200, aggregate.text
    (row,) = aggregate.json()["rows"]
    assert (row["samples"], row["minimum"], row["maximum"], row["average"]) == (2, 20, 30, 25)

    # A small test budget exercises the actual production guard without
    # inserting millions of rows. A response limit cannot bound scanned rows.
    monkeypatch.setattr(api, "HISTORICAL_MAX_ROWS_TO_READ", 50)
    broad = {key: params[key] for key in ("start_time", "end_time")}
    for path in ("/telemetry/query", "/telemetry/aggregate"):
        targeted = http.get(path, params={**params, "asset_type": "rack"})
        assert targeted.status_code == 200, targeted.text
        rejected = http.get(path, params={**broad, "limit": 1})
        assert rejected.status_code == 422, rejected.text
        assert "History scan limit exceeded" in rejected.json()["detail"]
