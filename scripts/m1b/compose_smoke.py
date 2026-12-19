"""Bounded M1B default-Go / Python rollback check with fresh isolated resources."""

import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser()
parser.add_argument(
    "--output", type=Path, default=ROOT / "docs/testing/m1b/compose.json"
)
OUT = parser.parse_args().output
project = "dc-m1b-" + uuid4().hex[:8]
base = ROOT / "deploy/compose"


def run(cmd, timeout=60):
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(
            f"Command failed: {cmd[:4]}\n{result.stdout}\n{result.stderr}"
        )
    return result.stdout


def config(rollback=False):
    command = [
        "docker",
        "compose",
        "--profile",
        "go-shadow",
        "--env-file",
        str(base / ".env.example"),
        "-f",
        str(base / "docker-compose.yml"),
        "-f",
        str(base / "mqtt.rollback.yml"),
    ]
    if rollback:
        command += ["-f", str(base / "simulator-python.rollback.yml")]
    cfg = json.loads(run(command + ["config", "--format", "json"]))
    # Exercise the existing optional shadow profile against the Go simulator.
    shadow = cfg["services"]["ingest-go-shadow"]
    shadow.pop("profiles", None)
    shadow["image"] = "mini-dc-go-ingest:latest"
    cfg["name"] = project
    for kind in ("volumes", "networks"):
        for key, resource in cfg.get(kind, {}).items():
            assert not resource.get("external"), "external resource forbidden"
            resource["name"] = project + "_" + key
    for name, service in cfg["services"].items():
        service.pop("container_name", None)
        if service.get("image", "").startswith("mini-dc-"):
            suffix = (
                "go"
                if "mini-dc-go-" in service["image"]
                else "frontend"
                if name == "frontend"
                else "python"
            )
            service["image"] = project + "-" + suffix
        for port in service.get("ports", []):
            port["published"], port["host_ip"] = "0", "127.0.0.1"
    return cfg


PROBE = r"""
import json,time,urllib.request,urllib.error,os
import clickhouse_connect
ch=clickhouse_connect.get_client(host='clickhouse',password=os.environ['CLICKHOUSE_PASSWORD'],database='dc_twin')
def call(path,body=None,method=None,host='simulator:8092'):
 data=None if body is None else json.dumps(body).encode()
 q=urllib.request.Request('http://'+host+path,data=data,method=method,headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(q,timeout=20) as r:
  b=r.read();return json.loads(b) if b else None
def wait(fn,seconds=20):
 deadline=time.monotonic()+seconds
 while time.monotonic()<deadline:
  value=fn()
  if value:return value
  time.sleep(.1)
 raise AssertionError('bounded wait failed')
state=call('/state');run_id=state['run_id']
call('/commands',{'action':'pause'});tick=call('/state')['tick'];time.sleep(.35);assert call('/state')['tick']==tick
call('/commands',{'action':'step'});assert call('/state')['tick']==tick+1 and call('/state')['paused']
call('/commands',{'action':'speed','speed':5});call('/commands',{'action':'resume'})
scenario=call('/simulator/scenarios/cooling-degradation',{'duration_seconds':20},host='api:8000')
wait(lambda:call('/state')['fault'])
wait(lambda:ch.query("SELECT count() FROM telemetry_raw WHERE metric='rack_temp_c' AND value>=32").first_row[0]>0)
call('/commands',{'action':'pause'})
call('/simulator/scenario',method='DELETE',host='api:8000')
wait(lambda:call('/state')['fault'] is None)
call('/commands',{'action':'resume'});call('/commands',{'action':'speed','speed':1})
wait(lambda:ch.query("SELECT argMax(value,ts) FROM telemetry_raw WHERE metric='rack_temp_c' AND asset_id='rack-a01' AND ingested_at > now()-INTERVAL 3 SECOND").first_row[0]<28)
events=call('/events/recent?limit=250',host='api:8000')['rows']
types={e['event_type'] for e in events if e['scenario_id']==scenario['scenario_id']}
assert {'ScenarioStarted','EquipmentStateChanged','ScenarioCompleted','EquipmentRecovered'}<=types,types
rows=ch.query('SELECT count(),countDistinct(asset_type) FROM telemetry_raw').first_row
assert rows[0]>26 and rows[1]==7,rows
shadow=ch.query('SELECT count(),countDistinct(asset_type) FROM telemetry_go_shadow').first_row
assert shadow[0]>26 and shadow[1]==7,shadow
print(json.dumps({'status':'PASS','run_id':run_id,'rows':rows[0],'asset_classes':rows[1],'shadow_rows':shadow[0],'events':sorted(types),'pause_step_speed_fault_restore':True}))
"""
PYTHON_PROBE = r"""
import os,json,time,urllib.request,clickhouse_connect
ch=clickhouse_connect.get_client(host='clickhouse',password=os.environ['CLICKHOUSE_PASSWORD'],database='dc_twin')
start=ch.query('SELECT count() FROM telemetry_raw').first_row[0];time.sleep(2)
end=ch.query('SELECT count() FROM telemetry_raw').first_row[0];assert end>start,(start,end)
q=urllib.request.Request('http://api:8000/simulator/scenarios/cooling-degradation',data=b'{"duration_seconds":5}',headers={'Content-Type':'application/json'})
with urllib.request.urlopen(q,timeout=10) as response: scenario=json.load(response)
time.sleep(7)
assert not os.path.exists('/runtime/simulator-control.json'),'Python expiry could not remove control file'

print(json.dumps({'rows_before':start,'rows_after':end}))
"""
with tempfile.TemporaryDirectory(prefix=project) as directory:
    files = {}
    for kind in ("go", "python"):
        path = Path(directory) / (kind + ".json")
        path.write_text(json.dumps(config(kind == "python")))
        files[kind] = path

    def compose(kind, *items, timeout=60):
        return run(
            ["docker", "compose", "-p", project, "-f", str(files[kind]), *items],
            timeout,
        )

    evidence = {
        "project": project,
        "status": "FAIL",
        "scope": "fresh resources only; Go simulator/collector with MQTT rollback transport, same-service Python simulator rollback",
    }
    try:
        compose("go", "build", "api", "ingest", timeout=600)
        # Both Go binaries are in the collector image; simulator points to the same isolated tag.
        compose(
            "go",
            "up",
            "-d",
            "--no-build",
            "--wait",
            "--wait-timeout",
            "90",
            "simulator",
            "ingest",
            "ingest-go-shadow",
            timeout=180,
        )
        evidence["workflow"] = json.loads(
            compose("go", "exec", "-T", "api", "python", "-c", PROBE, timeout=90)
        )
        duplicate = subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                project,
                "-f",
                str(files["go"]),
                "exec",
                "-T",
                "simulator",
                "simulator",
                "--broker=",
                "--listen=",
                "--ticks=1",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert duplicate.returncode and "another simulator owns" in duplicate.stderr, (
            duplicate.stderr
        )
        evidence["competing_go_rejected"] = True
        # Exercise the actual Python rollback entrypoint against the same live Go lock.
        duplicate_py = subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                project,
                "-f",
                str(files["python"]),
                "run",
                "--rm",
                "--no-deps",
                "simulator",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert (
            duplicate_py.returncode and "Another simulator owns" in duplicate_py.stderr
        ), duplicate_py.stderr
        evidence["competing_python_rejected"] = True
        run_id = evidence["workflow"]["run_id"]
        compose("go", "stop", "simulator", timeout=45)
        frames = compose(
            "go",
            "run",
            "--rm",
            "--no-deps",
            "--entrypoint",
            "simulator",
            "simulator",
            "--replay",
            "/recordings/runs/" + run_id,
            timeout=30,
        )
        parsed = [json.loads(line) for line in frames.splitlines()]
        assert len(parsed) > 20 and all(len(f["samples"]) == 26 for f in parsed)
        evidence["replayed_frames"] = len(parsed)
        # Existing recording is independent of a newly created run, not overwritten.
        compose(
            "python", "up", "-d", "--no-build", "--no-deps", "simulator", timeout=45
        )
        time.sleep(1)
        evidence["python_rollback"] = json.loads(
            compose(
                "python", "exec", "-T", "api", "python", "-c", PYTHON_PROBE, timeout=20
            )
        )
        containers = [
            json.loads(line)
            for line in compose(
                "python", "ps", "--all", "--format", "json", "simulator"
            ).splitlines()
            if line
        ]
        assert len(containers) == 1 and containers[0]["State"] == "running", containers
        evidence["one_simulator_service"] = True
        compose(
            "go",
            "up",
            "-d",
            "--no-build",
            "--no-deps",
            "--wait",
            "--wait-timeout",
            "30",
            "simulator",
            timeout=60,
        )
        state = json.loads(
            compose(
                "go",
                "exec",
                "-T",
                "simulator",
                "wget",
                "-qO-",
                "http://localhost:8092/state",
            )
        )
        assert state["run_id"] != run_id
        evidence["return_to_go_new_run"] = state["run_id"]
        replay = compose(
            "go",
            "exec",
            "-T",
            "simulator",
            "simulator",
            "--replay",
            "/recordings/runs/" + run_id,
            timeout=30,
        )
        assert replay.startswith(frames), "saved recording changed during rollback"
        evidence["recording_survived_rollback"] = True
        evidence["status"] = "PASS"
    except BaseException:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        (OUT.parent / (OUT.stem + "-failure.log")).write_text(
            compose("go", "logs", "--no-color", "--tail", "50")
        )
        raise
    finally:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(evidence, indent=2) + "\n")
        compose("go", "down", "--volumes", "--remove-orphans", timeout=90)
print(OUT.read_text())
