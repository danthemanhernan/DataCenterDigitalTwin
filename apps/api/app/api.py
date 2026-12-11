import os
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import clickhouse_connect
from clickhouse_connect.driver.exceptions import DatabaseError
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field

from .alerting import (
    ALERT_METRIC_ASSET_TYPES,
    ALERT_RULES,
    ensure_alerting_schema,
    get_alert_state,
    record_alert_action,
)
from .domain_events import emit_domain_event
from .event_store import EVENT_STORE_ENABLED, EventEnvelope, append_event, list_recent_events
from .http_tracing import configure_http_tracing
from .logic import (
    SCENARIOS,
    clear_simulator_control,
    get_active_simulator_scenario,
    serialize_timestamp,
    trigger_scenario,
)
from .simulator_archive import router as simulator_archive_router

load_dotenv()

CLICKHOUSE_HOST = os.getenv("CLICKHOUSE_HOST", "localhost")
CLICKHOUSE_PORT = int(os.getenv("CLICKHOUSE_PORT", "8123"))
CLICKHOUSE_USER = os.getenv("CLICKHOUSE_USER", "default")
CLICKHOUSE_PASSWORD = os.getenv("CLICKHOUSE_PASSWORD", "")
CLICKHOUSE_DATABASE = os.getenv("CLICKHOUSE_DATABASE", "dc_twin")
FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
    ).split(",")
    if origin.strip()
]

app = FastAPI(title="Mini DC Digital Twin API", version="0.1.0")
configure_http_tracing(app)
app.include_router(simulator_archive_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

REQUEST_COUNT = Counter(
    "dc_api_requests_total",
    "Total HTTP requests handled by the API",
    ["method", "path", "status_code"],
)
REQUEST_LATENCY = Histogram(
    "dc_api_request_latency_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
EXCEPTIONS_TOTAL = Counter(
    "dc_api_exceptions_total",
    "Unhandled exceptions raised by the API",
    ["method", "path"],
)
APP_INFO = Gauge(
    "dc_api_app_info",
    "Static app info marker for dashboarding",
    ["app_name", "version"],
)

APP_INFO.labels(app_name=app.title, version=app.version).set(1)


class PowerOutageRequest(BaseModel):
    duration_seconds: int = Field(default=30, ge=5, le=600)


class DemandResponseRequest(PowerOutageRequest):
    price_spike_usd_mwh: float = Field(default=650.0, ge=0.0, le=5000.0)
    shed_target_pct: float = Field(default=35.0, ge=0.0, le=100.0)
    recovery_target_minutes: int = Field(default=15, ge=1, le=240)


class AlertActionRequest(BaseModel):
    actor: str = Field(default="api")
    note: str = Field(default="", max_length=500)


class AlertMuteRequest(AlertActionRequest):
    duration_minutes: int = Field(default=30, ge=1, le=1440)


class AlertShelveRequest(AlertActionRequest):
    duration_minutes: int = Field(default=120, ge=1, le=10080)


def serialize_scenario_state(scenario: dict[str, Any] | None) -> dict[str, Any]:
    if not scenario:
        return {"active": False, "scenario": None}

    return {
        "active": True,
        "scenario": scenario["scenario"],
        "scenario_id": scenario.get("scenario_id"),
        "correlation_id": scenario.get("correlation_id"),
        "activated_at": serialize_timestamp(scenario["activated_at"]),
        "expires_at": serialize_timestamp(scenario["expires_at"]),
        "duration_seconds": scenario["duration_seconds"],
        "parameters": scenario.get("parameters", {}),
    }


def emit_scenario_started_events(scenario: dict[str, Any]) -> list[EventEnvelope]:
    if not EVENT_STORE_ENABLED:
        return []

    correlation_id = UUID(scenario["correlation_id"])
    scenario_id = scenario["scenario_id"]
    stream_id = f"scenario:{scenario_id}"
    common = {
        "stream_id": stream_id,
        "source": "api",
        "correlation_id": correlation_id,
        "scenario_id": scenario_id,
        "metadata": {"scenario": scenario["scenario"]},
    }
    started = append_event(
        EventEnvelope(
            event_type="ScenarioStarted",
            payload={
                "scenario": scenario["scenario"],
                "duration_seconds": scenario["duration_seconds"],
                "activated_at": serialize_timestamp(scenario["activated_at"]),
                "expires_at": serialize_timestamp(scenario["expires_at"]),
                "parameters": scenario.get("parameters", {}),
            },
            idempotency_key=f"{scenario_id}:scenario-started",
            **common,
        ),
        expected_stream_version=0,
    )

    if scenario["scenario"] != "demand_response":
        return [started]

    parameters = scenario.get("parameters", {})
    price_spike = append_event(
        EventEnvelope(
            event_type="UtilityPriceSpikeDetected",
            asset_type="utility",
            asset_id="utility-grid",
            causation_id=started.event_id,
            payload={
                "price_spike_usd_mwh": parameters.get("price_spike_usd_mwh"),
                "trigger": "operator_requested_scenario",
            },
            idempotency_key=f"{scenario_id}:utility-price-spike-detected",
            **common,
        ),
        expected_stream_version=1,
    )
    policy = append_event(
        EventEnvelope(
            event_type="DemandResponsePolicyEvaluated",
            asset_type="compute",
            asset_id="gpu-cluster-a",
            causation_id=price_spike.event_id,
            payload={
                "shed_target_pct": parameters.get("shed_target_pct"),
                "recovery_target_minutes": parameters.get("recovery_target_minutes"),
                "decision": "shed_noncritical_gpu_load",
            },
            idempotency_key=f"{scenario_id}:demand-response-policy-evaluated",
            **common,
        ),
        expected_stream_version=2,
    )
    load_shed = append_event(
        EventEnvelope(
            event_type="LoadSheddingRequested",
            asset_type="compute",
            asset_id="gpu-cluster-a",
            causation_id=policy.event_id,
            payload={
                "shed_target_pct": parameters.get("shed_target_pct"),
                "reason": "utility_price_spike",
            },
            idempotency_key=f"{scenario_id}:load-shedding-requested",
            **common,
        ),
        expected_stream_version=3,
    )
    command = append_event(
        EventEnvelope(
            event_type="EquipmentCommandIssued",
            asset_type="compute",
            asset_id="gpu-cluster-a",
            causation_id=load_shed.event_id,
            payload={
                "command": "reduce_gpu_load",
                "shed_target_pct": parameters.get("shed_target_pct"),
            },
            idempotency_key=f"{scenario_id}:equipment-command-issued",
            **common,
        ),
        expected_stream_version=4,
    )
    return [started, price_spike, policy, load_shed, command]


def emit_scenario_completed_event(scenario: dict[str, Any], reason: str) -> EventEnvelope | None:
    return emit_domain_event(
        event_type="ScenarioCompleted",
        stream_id=f"scenario:{scenario['scenario_id']}",
        source="api",
        scenario_id=scenario["scenario_id"],
        correlation_id=UUID(scenario["correlation_id"]),
        payload={"scenario": scenario["scenario"], "reason": reason},
        metadata={"scenario": scenario["scenario"]},
        idempotency_key=f"{scenario['scenario_id']}:scenario-completed",
    )


def emit_alert_action_event(action: dict[str, Any]) -> EventEnvelope | None:
    event_type = "AlertAcknowledged" if action["action"] == "acknowledge" else "OperatorActionRecorded"

    return emit_domain_event(
        event_type=event_type,
        stream_id=f"alert:{action['alert_key']}",
        source="api",
        asset_id=action["alert_key"],
        asset_type="alert",
        payload={
            "alert_key": action["alert_key"],
            "action": action["action"],
            "actor": action["actor"],
            "note": action["note"],
        },
        metadata={"operator_action": True},
        idempotency_key=f"alert-action:{action['alert_key']}:{action['ts']}:{action['action']}",
    )


def serialize_alert_state(alert_state: dict[str, Any]) -> dict[str, Any]:
    muted_until = alert_state.get("muted_until")
    shelved_until = alert_state.get("shelved_until")
    return {
        "alert_key": alert_state["alert_key"],
        "acknowledged": alert_state["acknowledged"],
        "muted": alert_state["muted"],
        "muted_until": serialize_timestamp(muted_until) if muted_until else None,
        "shelved": alert_state["shelved"],
        "shelved_until": serialize_timestamp(shelved_until) if shelved_until else None,
        "last_action": alert_state["last_action"],
    }


def get_latest_telemetry_by_pair(client: Any, pairs: set[tuple[str, str]]) -> dict[tuple[str, str], dict[str, Any]]:
    if not pairs:
        return {}

    result = client.query(
        """
        SELECT
            asset_id,
            metric,
            max(ts) AS latest_ts,
            argMax(value, ts) AS value,
            argMax(unit, ts) AS unit,
            argMax(status, ts) AS status
        FROM telemetry_raw
        WHERE
            ts >= now() - INTERVAL 15 MINUTE
        GROUP BY asset_id, metric
        """
    )
    return {
        (row["asset_id"], row["metric"]): {
            **row,
            "ts": row["latest_ts"],
        }
        for row in result.named_results()
        if (row["asset_id"], row["metric"]) in pairs
    }


def get_alert_lifecycle_by_key(client: Any, alert_keys: set[str]) -> dict[str, dict[str, Any]]:
    if not alert_keys:
        return {}

    result = client.query(
        """
        SELECT
            alert_key,
            min(ts) AS start_ts,
            max(ts) AS last_event_ts
        FROM dc_twin.alert_events
        GROUP BY alert_key
        """
    )
    return {row["alert_key"]: row for row in result.named_results() if row["alert_key"] in alert_keys}


def get_latest_acknowledgement(client: Any, alert_key: str) -> dict[str, Any] | None:
    result = client.query(
        """
        SELECT ts, actor, note
        FROM dc_twin.alert_actions
        WHERE
            alert_key = %(alert_key)s
            AND action = 'acknowledge'
        ORDER BY ts DESC
        LIMIT 1
        """,
        parameters={"alert_key": alert_key},
    )
    rows = list(result.named_results())
    return rows[0] if rows else None


def valid_alert_metric_clause() -> str:
    return " OR ".join(
        f"(metric = '{metric}' AND asset_type = '{asset_type}')"
        for metric, asset_type in ALERT_METRIC_ASSET_TYPES.items()
    )


def seconds_between(start: Any, end: Any) -> int | None:
    if not start or not end:
        return None
    return max(int((end - start).total_seconds()), 0)


def get_client():
    return clickhouse_connect.get_client(
        host=CLICKHOUSE_HOST,
        port=CLICKHOUSE_PORT,
        username=CLICKHOUSE_USER,
        password=CLICKHOUSE_PASSWORD,
        database=CLICKHOUSE_DATABASE,
    )


@app.middleware("http")
async def record_metrics(request: Request, call_next):
    started = time.perf_counter()
    path = request.url.path
    method = request.method

    if path == "/metrics":
        return await call_next(request)

    try:
        response = await call_next(request)
    except Exception:
        EXCEPTIONS_TOTAL.labels(method=method, path=path).inc()
        REQUEST_COUNT.labels(method=method, path=path, status_code="500").inc()
        REQUEST_LATENCY.labels(method=method, path=path).observe(time.perf_counter() - started)
        raise

    REQUEST_COUNT.labels(method=method, path=path, status_code=str(response.status_code)).inc()
    REQUEST_LATENCY.labels(method=method, path=path).observe(time.perf_counter() - started)
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics")
def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/simulator/scenario")
def simulator_scenario() -> dict[str, Any]:
    return serialize_scenario_state(get_active_simulator_scenario())


@app.delete("/simulator/scenario")
def reset_simulator_scenario() -> dict[str, Any]:
    scenario = get_active_simulator_scenario()
    clear_simulator_control()
    if scenario:
        emit_scenario_completed_event(scenario, reason="operator_reset")
    return serialize_scenario_state(None)


@app.get("/simulator/scenarios")
def list_simulator_scenarios() -> dict[str, Any]:
    return {"scenarios": SCENARIOS}


@app.post("/simulator/scenarios/power-outage")
def trigger_power_outage_scenario(payload: PowerOutageRequest) -> dict[str, Any]:
    scenario = trigger_scenario("power_outage", duration_seconds=payload.duration_seconds)
    emit_scenario_started_events(scenario)
    return serialize_scenario_state(scenario)


@app.post("/simulator/scenarios/cooling-degradation")
def trigger_cooling_degradation_scenario(payload: PowerOutageRequest) -> dict[str, Any]:
    scenario = trigger_scenario("cooling_degradation", duration_seconds=payload.duration_seconds)
    emit_scenario_started_events(scenario)
    return serialize_scenario_state(scenario)


@app.post("/simulator/scenarios/load-transfer")
def trigger_load_transfer_scenario(payload: PowerOutageRequest) -> dict[str, Any]:
    scenario = trigger_scenario("load_transfer", duration_seconds=payload.duration_seconds)
    emit_scenario_started_events(scenario)
    return serialize_scenario_state(scenario)


@app.post("/simulator/scenarios/demand-response")
def trigger_demand_response_scenario(payload: DemandResponseRequest) -> dict[str, Any]:
    scenario = trigger_scenario(
        "demand_response",
        duration_seconds=payload.duration_seconds,
        parameters={
            "price_spike_usd_mwh": payload.price_spike_usd_mwh,
            "shed_target_pct": payload.shed_target_pct,
            "recovery_target_minutes": payload.recovery_target_minutes,
        },
    )
    emit_scenario_started_events(scenario)
    return serialize_scenario_state(scenario)


@app.get("/events/recent")
def recent_events(limit: int = 50) -> dict[str, Any]:
    bounded_limit = min(max(limit, 1), 250)
    return {"rows": [event.as_response() for event in list_recent_events(limit=bounded_limit)]}


@app.get("/alarms/active")
def active_alarms(limit: int = 25):
    client = get_client()
    result = client.query(
        """
        SELECT ts, site, zone, asset_id, metric, value, unit, status, alarm_text
        FROM v_active_alarms
        ORDER BY ts DESC
        LIMIT %(limit)s
        """,
        parameters={"limit": limit},
    )
    return {"rows": list(result.named_results())}


@app.get("/alerts/recent")
def recent_alerts(limit: int = 50):
    client = get_client()
    ensure_alerting_schema(client)
    result = client.query(
        f"""
        SELECT
            ts,
            alert_key,
            latest_rule_name AS rule_name,
            latest_asset_id AS asset_id,
            latest_severity AS severity,
            latest_metric AS metric,
            latest_current_value AS current_value,
            latest_threshold_value AS threshold_value,
            observation_count,
            latest_message AS message
        FROM (
            SELECT
                max(event_ts) AS ts,
                alert_key,
                argMax(rule_name, event_ts) AS latest_rule_name,
                argMax(asset_id, event_ts) AS latest_asset_id,
                argMax(severity, event_ts) AS latest_severity,
                argMax(metric, event_ts) AS latest_metric,
                argMax(current_value, event_ts) AS latest_current_value,
                argMax(threshold_value, event_ts) AS latest_threshold_value,
                max(observation_count) AS observation_count,
                argMax(message, event_ts) AS latest_message
            FROM (
                SELECT
                    ts AS event_ts,
                    alert_key,
                    rule_name,
                    asset_id,
                    severity,
                    metric,
                    current_value,
                    threshold_value,
                    observation_count,
                    message
                FROM dc_twin.v_recent_alerts
                WHERE {valid_alert_metric_clause()}
            )
            GROUP BY alert_key
        )
        ORDER BY ts DESC
        LIMIT %(limit)s
        """,
        parameters={"limit": limit},
    )
    rows = list(result.named_results())
    latest_telemetry = get_latest_telemetry_by_pair(client, {(row["asset_id"], row["metric"]) for row in rows})
    lifecycle_by_key = get_alert_lifecycle_by_key(client, {row["alert_key"] for row in rows})
    now_row = next(client.query("SELECT now64(3) AS ts").named_results())
    current_ts = now_row["ts"]
    enriched_rows = []
    for row in rows:
        state = get_alert_state(client, row["alert_key"])
        live_point = latest_telemetry.get((row["asset_id"], row["metric"]))
        lifecycle = lifecycle_by_key.get(row["alert_key"], {})
        start_ts = lifecycle.get("start_ts") or row["ts"]
        active_condition = bool(live_point and live_point["status"] in {"warning", "critical"})
        end_ts = None if active_condition else live_point["ts"] if live_point else lifecycle.get("last_event_ts")
        ack = get_latest_acknowledgement(client, row["alert_key"])
        row["acknowledged"] = state["acknowledged"]
        row["muted"] = state["muted"]
        row["muted_until"] = serialize_timestamp(state["muted_until"]) if state["muted_until"] else None
        row["shelved"] = state["shelved"]
        row["shelved_until"] = serialize_timestamp(state["shelved_until"]) if state["shelved_until"] else None
        row["active_condition"] = active_condition
        row["condition_status"] = live_point["status"] if live_point else "unknown"
        row["latest_value"] = live_point["value"] if live_point else None
        row["latest_unit"] = live_point["unit"] if live_point else None
        row["latest_ts"] = serialize_timestamp(live_point["ts"]) if live_point else None
        row["start_ts"] = serialize_timestamp(start_ts)
        row["end_ts"] = serialize_timestamp(end_ts) if end_ts else None
        row["duration_seconds"] = seconds_between(start_ts, end_ts or current_ts)
        row["acknowledgement"] = (
            {
                "ts": serialize_timestamp(ack["ts"]),
                "actor": ack["actor"],
                "note": ack["note"],
            }
            if ack
            else None
        )
        enriched_rows.append(row)
    return {"rows": enriched_rows}


@app.get("/alerts/rules")
def alert_rules():
    return {
        "rules": [
            {
                "name": rule.name,
                "description": rule.description,
                "window_minutes": rule.window_minutes,
            }
            for rule in ALERT_RULES
        ]
    }


@app.get("/alerts/{alert_key}/state")
def alert_state(alert_key: str):
    client = get_client()
    return serialize_alert_state(get_alert_state(client, alert_key))


@app.post("/alerts/{alert_key}/acknowledge")
def acknowledge_alert(alert_key: str, payload: AlertActionRequest):
    client = get_client()
    action = record_alert_action(
        client,
        alert_key=alert_key,
        action="acknowledge",
        actor=payload.actor,
        note=payload.note,
    )
    emit_alert_action_event(action)
    return {
        "action": {
            **action,
            "ts": serialize_timestamp(action["ts"]),
            "muted_until": None,
            "shelved_until": None,
        },
        "state": serialize_alert_state(get_alert_state(client, alert_key)),
    }


@app.post("/alerts/{alert_key}/mute")
def mute_alert(alert_key: str, payload: AlertMuteRequest):
    client = get_client()
    muted_until = datetime.now(UTC) + timedelta(minutes=payload.duration_minutes)
    action = record_alert_action(
        client,
        alert_key=alert_key,
        action="mute",
        actor=payload.actor,
        note=payload.note,
        muted_until=muted_until,
    )
    emit_alert_action_event(action)
    return {
        "action": {
            **action,
            "ts": serialize_timestamp(action["ts"]),
            "muted_until": serialize_timestamp(muted_until),
            "shelved_until": None,
        },
        "state": serialize_alert_state(get_alert_state(client, alert_key)),
    }


@app.post("/alerts/{alert_key}/unmute")
def unmute_alert(alert_key: str, payload: AlertActionRequest):
    client = get_client()
    action = record_alert_action(
        client,
        alert_key=alert_key,
        action="unmute",
        actor=payload.actor,
        note=payload.note,
        muted_until=None,
    )
    emit_alert_action_event(action)
    return {
        "action": {
            **action,
            "ts": serialize_timestamp(action["ts"]),
            "muted_until": None,
            "shelved_until": None,
        },
        "state": serialize_alert_state(get_alert_state(client, alert_key)),
    }


@app.post("/alerts/{alert_key}/shelve")
def shelve_alert(alert_key: str, payload: AlertShelveRequest):
    client = get_client()
    shelved_until = datetime.now(UTC) + timedelta(minutes=payload.duration_minutes)
    action = record_alert_action(
        client,
        alert_key=alert_key,
        action="shelve",
        actor=payload.actor,
        note=payload.note,
        shelved_until=shelved_until,
    )
    emit_alert_action_event(action)
    return {
        "action": {
            **action,
            "ts": serialize_timestamp(action["ts"]),
            "muted_until": None,
            "shelved_until": serialize_timestamp(shelved_until),
        },
        "state": serialize_alert_state(get_alert_state(client, alert_key)),
    }


@app.post("/alerts/{alert_key}/unshelve")
def unshelve_alert(alert_key: str, payload: AlertActionRequest):
    client = get_client()
    action = record_alert_action(
        client,
        alert_key=alert_key,
        action="unshelve",
        actor=payload.actor,
        note=payload.note,
        shelved_until=None,
    )
    emit_alert_action_event(action)
    return {
        "action": {
            **action,
            "ts": serialize_timestamp(action["ts"]),
            "muted_until": None,
            "shelved_until": None,
        },
        "state": serialize_alert_state(get_alert_state(client, alert_key)),
    }


@app.get("/telemetry/recent")
def recent_telemetry(limit: int = 50):
    client = get_client()
    result = client.query(
        """
        SELECT ts, asset_type, asset_id, metric, value, unit, status
        FROM telemetry_raw
        ORDER BY ts DESC
        LIMIT %(limit)s
        """,
        parameters={"limit": limit},
    )
    return {"rows": list(result.named_results())}


HISTORICAL_MAX_ROWS_TO_READ = 10_000_000


def historical_telemetry(start_time, end_time, asset_id, asset_type, metric, limit, bucket=None):
    if start_time.utcoffset() is None or end_time.utcoffset() is None:
        raise HTTPException(400, "Timezone required")
    start_time, end_time = start_time.astimezone(UTC), end_time.astimezone(UTC)
    if not timedelta(0) < end_time - start_time <= timedelta(days=7):
        raise HTTPException(400, "Time window must be positive and at most seven days")
    if bucket is not None and bucket not in (1, 10, 60, 300, 900, 3600):
        raise HTTPException(400, "Unsupported bucket interval")
    # The pinned driver serializes plain datetime parameters to whole seconds.
    conditions = ["ts >= toDateTime64(%(start)s, 6, 'UTC')", "ts < toDateTime64(%(end)s, 6, 'UTC')"]
    params = {
        "start": start_time.strftime("%Y-%m-%d %H:%M:%S.%f"),
        "end": end_time.strftime("%Y-%m-%d %H:%M:%S.%f"),
        "limit": limit + 1,
    }
    for column, value in (("asset_id", asset_id), ("asset_type", asset_type), ("metric", metric)):
        if value is not None:
            conditions.append(f"{column} = %({column})s")
            params[column] = value
    where = " AND ".join(conditions)
    if bucket is None:
        sql = f"""
            SELECT ts, asset_type, asset_id, metric, value, unit, status
            FROM telemetry_raw WHERE {where}
            ORDER BY ts DESC, asset_type, asset_id, metric, unit, value, status
            LIMIT %(limit)s
        """
    else:
        params["bucket"] = bucket
        sql = f"""
            SELECT toStartOfInterval(ts, toIntervalSecond(%(bucket)s), 'UTC') AS bucket,
                asset_type, asset_id, metric, unit, avg(value) AS average,
                min(value) AS minimum, max(value) AS maximum,
                stddevPop(value) AS stddev, count() AS samples
            FROM telemetry_raw WHERE {where}
            GROUP BY bucket, asset_type, asset_id, metric, unit
            ORDER BY bucket, asset_type, asset_id, metric, unit
            LIMIT %(limit)s
        """
    client = get_client()
    try:
        rows = list(
            client.query(
                sql,
                parameters=params,
                settings={
                    "max_execution_time": 10,
                    "timeout_before_checking_execution_speed": 0,
                    "max_rows_to_read": HISTORICAL_MAX_ROWS_TO_READ,
                    "read_overflow_mode": "throw",
                },
            ).named_results()
        )
    except DatabaseError as exc:
        if "TOO_MANY_ROWS" in str(exc):
            raise HTTPException(
                422, "History scan limit exceeded. Narrow the time range or filter by asset type, asset ID, and metric."
            ) from exc
        raise
    finally:
        client.close()
    return {"rows": rows[:limit], "truncated": len(rows) > limit}


@app.get("/telemetry/query")
def query_telemetry(
    start_time: datetime,
    end_time: datetime,
    asset_id: str | None = Query(None, max_length=256),
    asset_type: str | None = Query(None, max_length=128),
    metric: str | None = Query(None, max_length=256),
    limit: int = Query(500, ge=1, le=5000),
):
    return historical_telemetry(start_time, end_time, asset_id, asset_type, metric, limit)


@app.get("/telemetry/aggregate")
def aggregate_telemetry(
    start_time: datetime,
    end_time: datetime,
    asset_id: str | None = Query(None, max_length=256),
    asset_type: str | None = Query(None, max_length=128),
    metric: str | None = Query(None, max_length=256),
    bucket_seconds: int = Query(300),
    limit: int = Query(500, ge=1, le=5000),
):
    result = historical_telemetry(start_time, end_time, asset_id, asset_type, metric, limit, bucket_seconds)
    return {"bucket_seconds": bucket_seconds, **result}


@app.get("/summary")
def summary():
    client = get_client()
    alarms = client.query(
        """
        SELECT status, count() AS count
        FROM telemetry_raw
        WHERE ts >= now() - INTERVAL 15 MINUTE
        GROUP BY status
        ORDER BY count DESC
        """
    )
    assets = client.query(
        """
        SELECT asset_type, uniqExact(asset_id) AS asset_count
        FROM telemetry_raw
        GROUP BY asset_type
        ORDER BY asset_type
        """
    )
    return {
        "alarm_counts_15m": list(alarms.named_results()),
        "asset_inventory": list(assets.named_results()),
    }
