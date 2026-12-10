import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from app.http_tracing import configure_http_tracing
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from google.protobuf.json_format import MessageToJson
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest


@pytest.fixture
def sink():
    posts = []
    entered = threading.Event()
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - standard library HTTP method hook
            posts.append((self.path, dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
            entered.set()
            release.wait(3)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1/traces", posts, entered, release
        finally:
            release.set()
            server.shutdown()
            worker.join(timeout=2)


def make_app(monkeypatch, endpoint):
    monkeypatch.setenv("DC_TRACE_ENDPOINT", endpoint)
    monkeypatch.setenv("DC_TRACE_SAMPLE_RATE", "1")
    app = FastAPI()
    provider = configure_http_tracing(app)

    @app.post("/items/{item_id}")
    async def item(item_id: str, request: Request):
        return await request.json()

    @app.get("/failure")
    async def failure():
        raise ValueError("do-not-capture-exception")

    return app, provider


def decoded(posts):
    requests = [ExportTraceServiceRequest.FromString(body) for _, _, body in posts]
    return [
        span
        for request in requests
        for resource in request.resource_spans
        for scope in resource.scope_spans
        for span in scope.spans
    ]


def test_wire_redaction_and_route_template(sink, monkeypatch):
    endpoint, posts, _, release = sink
    release.set()
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "authorization=do-not-capture-exporter-env")
    app, provider = make_app(monkeypatch, endpoint)
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/items/do-not-capture-ID?q=do-not-capture-query",
                json={"value": "do-not-capture-body"},
                headers={
                    "Authorization": "Bearer do-not-capture-auth",
                    "Cookie": "s=do-not-capture-cookie",
                    "baggage": "secret=do-not-capture-baggage",
                    "traceparent": "00-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-bbbbbbbbbbbbbbbb-01",
                },
            )
            assert response.status_code == 200
            assert client.get("/no-match-do-not-capture-ID").status_code == 404
            assert client.get("/failure").status_code == 500
        assert provider.force_flush()
        spans = decoded(posts)
        assert {s.name for s in spans} == {"POST /items/{item_id}", "GET", "GET /failure"}
        assert all(not s.parent_span_id for s in spans)
        assert all(not s.events for s in spans)
        assert all(
            {a.key for a in span.attributes} <= {"http.request.method", "http.route", "http.response.status_code"}
            for span in spans
        )
        assert next(s for s in spans if s.name == "GET /failure").status.code == 2
        for path, headers, body in posts:
            assert path == "/v1/traces"
            assert not any(k.lower() in {"authorization", "cookie"} for k in headers)
            wire = MessageToJson(ExportTraceServiceRequest.FromString(body))
            assert "do-not-capture" not in wire
    finally:
        provider.shutdown()


def test_export_stall_does_not_block_request(sink, monkeypatch):
    endpoint, _, entered, release = sink
    app, provider = make_app(monkeypatch, endpoint)
    try:
        with TestClient(app) as client, ThreadPoolExecutor(max_workers=1) as pool:
            assert client.get("/first").status_code == 404
            flushing = pool.submit(provider.force_flush)
            assert entered.wait(2), "exporter never attempted delivery"
            try:
                assert client.get("/second").status_code == 404
                assert not release.is_set()
            finally:
                release.set()
            assert flushing.result(timeout=3)
    finally:
        provider.shutdown()


def test_disabled_by_default_and_external_receiver_rejected(monkeypatch):
    monkeypatch.delenv("DC_TRACE_ENDPOINT", raising=False)
    app = FastAPI()
    assert configure_http_tracing(app) is None
    assert not app.user_middleware
    for endpoint in (
        "https://example.org/v1/traces",
        "http://localhost:4318/v1/traces?q=private",
        "http://user:pass@localhost:4318/v1/traces",
        "http://localhost:4318/v1/metrics",
    ):
        monkeypatch.setenv("DC_TRACE_ENDPOINT", endpoint)
        with pytest.raises(ValueError, match="local Collector"):
            configure_http_tracing(app)
