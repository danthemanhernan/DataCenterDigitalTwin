from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app import api


def test_history_query_contract(monkeypatch):
    backend = MagicMock()
    backend.query.return_value.named_results.return_value = [{"value": 1}, {"value": 2}]
    monkeypatch.setattr(api, "get_client", lambda: backend)
    response = TestClient(api.app).get(
        "/telemetry/query",
        params={
            "start_time": "2026-12-10T00:00:00Z",
            "end_time": "2026-12-10T01:00:00Z",
            "asset_id": "rack' OR 1=1",
            "limit": 1,
        },
    )
    assert response.status_code == 200
    assert response.json() == {"rows": [{"value": 1}], "truncated": True}
    args, kwargs = backend.query.call_args
    assert "rack' OR 1=1" not in args[0]
    assert kwargs["parameters"]["asset_id"] == "rack' OR 1=1"
    backend.close.assert_called_once()


def test_invalid_bucket():
    response = TestClient(api.app).get(
        "/telemetry/aggregate",
        params={
            "start_time": "2026-12-10T00:00:00Z",
            "end_time": "2026-12-10T01:00:00Z",
            "bucket_seconds": 7,
        },
    )
    assert response.status_code == 400


def test_naive_timestamp():
    response = TestClient(api.app).get(
        "/telemetry/query",
        params={
            "start_time": "2026-12-10T00:00:00",
            "end_time": "2026-12-10T01:00:00Z",
        },
    )
    assert response.status_code == 400
