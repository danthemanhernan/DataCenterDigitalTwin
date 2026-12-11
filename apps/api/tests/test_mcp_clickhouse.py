import os
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import api


@pytest.mark.skipif(os.getenv("MCP_CLICKHOUSE_TEST") != "1", reason="Requires disposable ClickHouse")
def test_real_clickhouse_history():
    start = datetime(2026, 12, 10, tzinfo=UTC)
    client = api.get_client()
    try:
        client.command(
            "CREATE TABLE IF NOT EXISTS telemetry_raw (ts DateTime64(3, 'UTC'), "
            "asset_type String, asset_id String, metric String, value Float64, "
            "unit String, status String) ENGINE=MergeTree ORDER BY (asset_type, asset_id, metric, ts)"
        )
        client.insert(
            "telemetry_raw",
            [
                [start + timedelta(seconds=s), "rack", "mcp-fixture", "temperature", v, "C", "normal"]
                for s, v in [(0, 10), (1, 20), (2, 30), (60, 40)]
            ],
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
