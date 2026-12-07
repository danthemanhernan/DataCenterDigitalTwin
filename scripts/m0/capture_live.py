"""Run inside the existing API service; capture real wire/API/control examples."""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from pathlib import Path

import paho.mqtt.client as mqtt


def request(path, method="GET", payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        "http://localhost:8000" + path,
        data=body,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        return {
            "method": method,
            "path": path,
            "status": response.status,
            "body": json.load(response),
        }


packets = []
lock = threading.Lock()
ready = threading.Event()
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="m0-wire-capture")


def connected(client, userdata, flags, reason_code, properties):
    client.subscribe(os.environ["MQTT_TOPIC_ROOT"] + "/#")


def subscribed(client, userdata, mid, reason_codes, properties):
    ready.set()


def message(client, userdata, packet):
    with lock:
        if len(packets) < 52:
            packets.append(
                {
                    "topic": packet.topic,
                    "qos": packet.qos,
                    "payload": json.loads(packet.payload),
                }
            )


client.on_connect = connected
client.on_subscribe = subscribed
client.on_message = message
client.connect(os.environ["MQTT_HOST"], int(os.environ["MQTT_PORT"]))
client.loop_start()
assert ready.wait(10), "MQTT subscription timed out"
deadline = time.monotonic() + 15
while time.monotonic() < deadline:
    with lock:
        if len(packets) >= 26:
            break
    time.sleep(0.1)
client.disconnect()
client.loop_stop()
assert {"rack", "hvac", "power"} <= {p["topic"].split("/")[-2] for p in packets}
assert {"ups-1", "pdu-1"} <= {p["topic"].split("/")[-1] for p in packets}
responses = [
    request(path)
    for path in [
        "/health",
        "/simulator/scenarios",
        "/simulator/scenario",
        "/alarms/active?limit=5",
        "/alerts/rules",
        "/alerts/recent?limit=5",
        "/events/recent?limit=10",
    ]
]
responses.append(
    request(
        "/simulator/scenarios/cooling-degradation", "POST", {"duration_seconds": 30}
    )
)
control = json.loads(Path(os.environ["SIMULATOR_CONTROL_PATH"]).read_text())
responses.append(request("/simulator/scenario"))
responses.append(request("/alerts/m0-contract-example/state"))
# The current API accepts a key without an occurrence; keep that behavior explicit.
responses.append(
    request(
        "/alerts/m0-contract-example/acknowledge",
        "POST",
        {"actor": "m0-fixture", "note": "isolated contract capture"},
    )
)
responses.append(request("/simulator/scenario", "DELETE"))
responses.append(request("/events/recent?limit=20"))
print(
    json.dumps(
        {
            "provenance": "Live capture from isolated existing Python Compose stack; timestamps/UUIDs are observational, not golden assertions.",
            "mqtt": packets,
            "api": responses,
            "scenario_control": control,
        },
        indent=2,
    )
)
