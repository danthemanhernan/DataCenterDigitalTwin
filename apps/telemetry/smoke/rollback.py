"""Test the Go and Python collectors over the MQTT rollback transport against fresh namespaced resources.

Starts only ingest dependencies, not the normal stack or simulator. Checks a
fresh probe through Go -> Python -> Go, waiting for the old container to stop.
"""

import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser()
parser.add_argument(
    "--output", type=Path, default=ROOT / "docs/testing/m1/rollback.json"
)
OUT = parser.parse_args().output
project = "dc-m1-rollback-" + uuid4().hex[:8]
base = ROOT / "deploy/compose"
common = [
    "docker",
    "compose",
    "--env-file",
    str(base / ".env.example"),
    "-f",
    str(base / "docker-compose.yml"),
    "-f",
    str(base / "mqtt.rollback.yml"),
]


def run(command, timeout=60):
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{' '.join(command[:4])}: {result.stdout}\n{result.stderr}")
    return result.stdout


def resolved(override):
    files = common + (["-f", str(base / override)] if override else [])
    config = json.loads(run(files + ["config", "--format", "json"]))
    if override is None:
        assert config["services"]["ingest"]["image"] == "mini-dc-go-ingest:latest"
        assert config["services"]["ingest"]["entrypoint"] == ["ingester"]
        assert config["services"]["ingest"].get("command") == []
    config["name"] = project
    for kind in ("volumes", "networks"):
        for key, resource in config.get(kind, {}).items():
            assert not resource.get("external"), "external resource forbidden"
            resource["name"] = project + "_" + key
    for name, service in config["services"].items():
        service.pop("container_name", None)
        # Distinguish Go and shared Python tags; do not repeat M0's image/isolation mistakes.
        if service.get("image", "").startswith("mini-dc-"):
            suffix = (
                "go"
                if service.get("image", "").startswith("mini-dc-go-ingest")
                else "frontend"
                if name == "frontend"
                else "python"
            )
            service["image"] = project + "-" + suffix
        for port in service.get("ports", []):
            port["published"], port["host_ip"] = "0", "127.0.0.1"
    return config


# Execute inside the API image: one marker gives Python's legacy partial batch
# an explicit arrival after its threshold, without disguising it as an idle timer.
PROBE = """
import json,os,time,threading
import clickhouse_connect,paho.mqtt.client as mqtt
ch=clickhouse_connect.get_client(host="clickhouse",password=os.environ["CLICKHOUSE_PASSWORD"],database="dc_twin")
c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id="rollback-probe");ready=threading.Event();c.on_connect=lambda *a:ready.set()
c.connect("mqtt",1883);c.loop_start();assert ready.wait(10)
for i in range(2):
 token=c.publish("dc/telemetry/test/PROBE_ID",json.dumps({"metric":"probe","value":1}));token.wait_for_publish(timeout=5);assert token.is_published()
 if i==0:time.sleep(5.2)
deadline=time.monotonic()+15
while time.monotonic()<deadline:
 count=ch.query("SELECT count() FROM telemetry_raw WHERE asset_id = 'PROBE_ID'").first_row[0]
 if count==2:break
 time.sleep(.1)
assert count==2,count
c.disconnect();c.loop_stop();print(json.dumps({"probe":"PROBE_ID","rows":count}))
"""
MONITOR = """
import json,time,urllib.request,urllib.error
end=time.monotonic()+20;targets=[];data=None;valid=False;api=[]
while time.monotonic()<end:
 try:
  with urllib.request.urlopen('http://prometheus:9090/api/v1/targets',timeout=5) as response:data=json.load(response)
 except urllib.error.URLError:
  time.sleep(.2);continue
 targets=[t for t in data['data']['activeTargets'] if t['labels'].get('job')=='mini-dc-ingest']
 api=[t for t in data['data']['activeTargets'] if t['labels'].get('job')=='mini-dc-api']
 valid=(bool(targets) and targets[0]['health']=='up') if GO_EXPECTED else not targets
 if valid and api and api[0]['health']=='up':break
 time.sleep(.2)
assert valid and api and api[0]['health']=='up',data
print(json.dumps({'go_scrape_configured':bool(targets),'go_scrape_health':targets[0]['health'] if targets else None,'api_scrape_health':api[0]['health']}))
"""
with tempfile.TemporaryDirectory(prefix=project) as directory:
    paths = {}
    for kind, override in [
        ("go", None),
        ("python", "ingest-python.rollback.yml"),
    ]:
        path = Path(directory) / (kind + ".json")
        path.write_text(json.dumps(resolved(override)))
        paths[kind] = path

    def compose(kind, *items, timeout=60):
        return run(
            ["docker", "compose", "-p", project, "-f", str(paths[kind]), *items],
            timeout,
        )

    evidence = []
    try:
        # Build shared Python once and the distinct Go image once.
        compose("go", "build", "api", "ingest", timeout=600)
        compose(
            "go",
            "up",
            "-d",
            "--no-build",
            "--wait",
            "--wait-timeout",
            "90",
            "ingest",
            "prometheus",
            timeout=180,
        )
        for index, kind in enumerate(["go", "python", "go"]):
            if index:
                compose(
                    kind, "up", "-d", "--no-build", "--no-deps", "ingest", "prometheus"
                )
            deadline = time.monotonic() + 30
            marker = "MQTT subscribed" if kind == "go" else "Subscribed to"
            while marker not in compose(kind, "logs", "ingest"):
                if time.monotonic() > deadline:
                    raise AssertionError("subscription readiness")
                time.sleep(0.2)
            probe_id = "rollback-" + str(index)
            probe = json.loads(
                compose(
                    kind,
                    "exec",
                    "-T",
                    "api",
                    "python",
                    "-c",
                    PROBE.replace("PROBE_ID", probe_id),
                    timeout=40,
                )
            )
            containers = [
                json.loads(line)
                for line in compose(
                    kind, "ps", "--all", "--format", "json", "ingest"
                ).splitlines()
                if line
            ]
            assert len(containers) == 1 and containers[0]["State"] == "running", (
                containers
            )
            monitoring = json.loads(
                compose(
                    kind,
                    "exec",
                    "-T",
                    "api",
                    "python",
                    "-c",
                    MONITOR.replace("GO_EXPECTED", "True" if kind == "go" else "False"),
                    timeout=30,
                )
            )
            evidence.append(
                {
                    "collector": kind,
                    "probe": probe,
                    "container": containers[0]["Name"],
                    "monitoring": monitoring,
                }
            )
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(
            json.dumps(
                {
                    "status": "PASS",
                    "scope": "default Go base deployment (no Go override), explicit Python rollback, isolated dependencies, single ingest service",
                    "transitions": evidence,
                },
                indent=2,
            )
            + "\n"
        )
        print(OUT.read_text())
    except BaseException:
        print(compose("go", "logs", "--no-color", "--tail", "30"))
        raise
    finally:
        compose("go", "down", "--volumes", "--remove-orphans", timeout=90)
