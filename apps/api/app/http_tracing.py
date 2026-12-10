"""Allowlisted, opt-in HTTP server spans for the digital twin API."""

import os
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Receive, Scope, Send

_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "DELETE", "CONNECT", "OPTIONS", "TRACE", "PATCH"})


def configure_http_tracing(app):
    endpoint = os.environ.get("DC_TRACE_ENDPOINT")
    if not endpoint:
        return
    url = urlsplit(endpoint)
    if (
        url.scheme != "http"
        or url.hostname not in {"localhost", "127.0.0.1", "::1", "otel-collector"}
        or not url.port
        or url.username is not None
        or url.password is not None
        or url.path != "/v1/traces"
        or url.query
        or url.fragment
    ):
        raise ValueError("DC_TRACE_ENDPOINT must be a local Collector HTTP OTLP traces endpoint")
    rate = float(os.environ.get("DC_TRACE_SAMPLE_RATE", "0.05"))
    if not 0 <= rate <= 1:
        raise ValueError("DC_TRACE_SAMPLE_RATE must be between 0 and 1")

    # Keep the SDK out of default and rollback images. Enabling the endpoint
    # without installing the extra is a startup configuration error.
    from opentelemetry.exporter.otlp.proto.http import Compression
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.sdk.trace.sampling import TraceIdRatioBased
    from requests import Session

    class LocalOTLPSession(Session):
        def request(self, method, url, **kwargs):
            # The exporter combines explicit headers with OTEL_* headers.
            # Replace the whole transport header set, not just the span attrs.
            kwargs["headers"] = {"Content-Type": "application/x-protobuf"}
            kwargs["allow_redirects"] = False
            return super().request(method, url, **kwargs)

    session = LocalOTLPSession()
    session.trust_env = False  # No ambient proxy, netrc credentials, or redirects to another receiver.
    session.max_redirects = 0
    provider = TracerProvider(
        sampler=TraceIdRatioBased(rate),
        resource=Resource({"service.name": "dc-api", "service.version": app.version}),
    )
    provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(
                endpoint=endpoint,
                headers={"Content-Type": "application/x-protobuf"},
                compression=Compression.NoCompression,
                max_request_size=64 * 1024,
                timeout=1,
                session=session,
            ),
            max_queue_size=256,
            max_export_batch_size=32,
            schedule_delay_millis=1000,
            export_timeout_millis=1000,
        )
    )
    app.add_middleware(TraceHTTP, tracer=provider.get_tracer(__name__))
    return provider


class TraceHTTP:
    def __init__(self, app: ASGIApp, tracer):
        self.app = app
        self.tracer = tracer

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope["path"] == "/metrics":
            await self.app(scope, receive, send)
            return

        from opentelemetry.context import Context
        from opentelemetry.trace import SpanKind, Status, StatusCode

        method = scope["method"] if scope["method"] in _METHODS else "_OTHER"
        status_code = None

        async def capture_status(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        # No automatic HTTP instrumentation or inbound propagation in this
        # slice: headers, baggage, remote address and request/response content
        # never become attributes. Joining trusted proxy traces comes later.
        with self.tracer.start_as_current_span(
            method,
            context=Context(),
            kind=SpanKind.SERVER,
            attributes={"http.request.method": method},
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                await self.app(scope, receive, capture_status)
            except Exception:
                if status_code is None:
                    status_code = 500
                span.set_status(Status(StatusCode.ERROR))
                raise
            finally:
                template = getattr(scope.get("route"), "path_format", None)
                if template is not None:
                    span.update_name(f"{method} {template}")
                    span.set_attribute("http.route", template)
                if status_code is not None:
                    span.set_attribute("http.response.status_code", status_code)
                    if status_code >= 500:
                        span.set_status(Status(StatusCode.ERROR))
