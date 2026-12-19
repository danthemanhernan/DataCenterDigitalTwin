"""Exercise the existing full Compose stack without touching the normal project.

The resolved deployment config is unchanged except project/container/image
names, explicitly isolated volume/network names, loopback-only ephemeral host
ports and read-only test-file mounts.
All waits/commands have deadlines. Evidence never contains configured secrets.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]


def isolate_config(config, project):
    """Never inherit resolved default-project resource names into a test run."""
    if not project.startswith("dc-m0-"):
        raise ValueError("M0 project prefix required")
    config["name"] = project
    for kind in ("volumes", "networks"):
        for name, resource in config.get(kind, {}).items():
            if resource.get("external"):
                raise ValueError(
                    "External resources are not permitted in the isolated smoke"
                )
            resource["name"] = f"{project}_{name}"
    for name, service in config["services"].items():
        service.pop("container_name", None)
        if service.get("image", "").startswith("mini-dc-"):
            service["image"] = project + (
                "-go-simulator"
                if service["image"].startswith("mini-dc-go-simulator")
                else "-go"
                if service["image"].startswith("mini-dc-go-ingest")
                else "-frontend"
                if name == "frontend"
                else "-app"
            )
        for port in service.get("ports", []):
            port["published"] = "0"
            port["host_ip"] = "127.0.0.1"
        if name == "api":
            for relative in ("scripts/m0", "docs/contracts/fixtures"):
                service.setdefault("volumes", []).append(
                    {
                        "type": "bind",
                        "source": str(ROOT / relative),
                        "target": "/m0/" + relative,
                        "read_only": True,
                    }
                )
    # Assert cleanup can only address resources belonging to this unique project.
    if not all(
        resource["name"].startswith(project + "_")
        for kind in ("volumes", "networks")
        for resource in config.get(kind, {}).values()
    ):
        raise ValueError("Resource isolation validation failed")
    return config


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--collector",
        choices=["python", "default"],
        default="python",
        help="Retain M0 Python characterization or verify the current deployment default",
    )
    parser.add_argument(
        "--output", type=Path, default=ROOT / "docs/testing/m0/evidence"
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    project = "dc-m0-" + uuid4().hex[:8]
    base = [
        "docker",
        "compose",
        "--env-file",
        str(ROOT / "deploy/compose/.env.example"),
        "-f",
        str(ROOT / "deploy/compose/docker-compose.yml"),
        "-f",
        str(ROOT / "deploy/compose/mqtt.rollback.yml"),
    ]
    if args.collector == "python":
        base += ["-f", str(ROOT / "deploy/compose/ingest-python.rollback.yml")]
    rendered = subprocess.check_output(
        base + ["config", "--format", "json"], text=True, timeout=30
    )
    config = json.loads(rendered)
    if args.collector == "default":
        assert config["services"]["ingest"]["image"] == "mini-dc-go-ingest:latest", (
            "default collector must be Go"
        )
        assert config["services"]["ingest"]["entrypoint"] == ["ingester"]
    else:
        assert config["services"]["ingest"]["entrypoint"] == [
            "python",
            "-m",
            "app.ingest",
        ]
    inventory = {
        name: {
            key: service[key]
            for key in (
                "depends_on",
                "healthcheck",
                "ports",
                "command",
                "entrypoint",
                "image",
            )
            if key in service
        }
        for name, service in config["services"].items()
    }
    config = isolate_config(config, project)
    (args.output / "compose-inventory.json").write_text(
        json.dumps(inventory, indent=2) + "\n"
    )
    with tempfile.TemporaryDirectory(prefix="dc-m0-") as directory:
        path = Path(directory) / "compose.json"
        path.write_text(json.dumps(config))
        command = ["docker", "compose", "-p", project, "-f", str(path)]

        def compose(*items, timeout=60):
            result = subprocess.run(
                command + list(items), capture_output=True, text=True, timeout=timeout
            )
            if result.returncode:
                raise RuntimeError(
                    f"Compose {' '.join(items)} failed:\n{result.stdout}\n{result.stderr}"
                )
            return result.stdout

        try:
            # Build/pull time is bounded separately from service-health waiting.
            # api and maintenance-model share a build/image tag in the existing
            # file. Build the shared app once to avoid concurrent tag exports.
            build = subprocess.run(
                command
                + ["build", "api", "frontend", "simulator"]
                + (["ingest"] if args.collector == "default" else []),
                capture_output=True,
                text=True,
                timeout=600,
            )
            (args.output / "compose-build.txt").write_text(build.stdout + build.stderr)
            if build.returncode:
                raise RuntimeError("Compose build failed; see compose-build.txt")
            result = subprocess.run(
                command + ["up", "-d", "--no-build", "--wait", "--wait-timeout", "180"],
                capture_output=True,
                text=True,
                timeout=600,
            )
            (args.output / "compose-startup.txt").write_text(
                result.stdout + result.stderr
            )
            (args.output / "service-health.jsonl").write_text(
                compose("ps", "--all", "--format", "json")
            )
            if result.returncode:
                raise RuntimeError(
                    "Existing stack startup/health failed; see compose-startup.txt"
                )
            print(
                "PASS: existing full Compose stack started; health recorded", flush=True
            )
            captured = compose(
                "exec",
                "-T",
                "api",
                "python",
                "/m0/scripts/m0/capture_live.py",
                timeout=90,
            )
            (args.output / "live-contracts.json").write_text(captured)
            if args.collector == "default":
                target_code = """
import json,time,urllib.request
end=time.monotonic()+30
while time.monotonic()<end:
 with urllib.request.urlopen('http://prometheus:9090/api/v1/targets',timeout=5) as response:data=json.load(response)
 targets=[t for t in data['data']['activeTargets'] if t['labels'].get('job')=='mini-dc-ingest']
 if targets and targets[0]['health']=='up':break
 time.sleep(.5)
assert targets and targets[0]['health']=='up',targets
print(json.dumps(targets,indent=2))
"""
                (args.output / "collector-metrics-target.json").write_text(
                    compose(
                        "exec", "-T", "api", "python", "-c", target_code, timeout=40
                    )
                )
            # Freeze only our synthetic producer/evaluators for exact row comparison.
            compose("stop", "simulator", "alerting", "maintenance-model")
            output = compose(
                "exec",
                "-T",
                "-e",
                "M0_COLLECTOR=" + ("Go" if args.collector == "default" else "Python"),
                "api",
                "python",
                "/m0/scripts/m0/check_storage.py",
                timeout=90,
            )
            (args.output / "python-compose-smoke.txt").write_text(output)
            print(output, end="", flush=True)
        except BaseException as error:
            (args.output / "compose-failure.txt").write_text(str(error) + "\n")
            print(str(error), flush=True)
            raise
        finally:
            # Last bounded observations are useful even after startup or assertion failures.
            for name, items in [
                ("compose-logs.txt", ("logs", "--no-color", "--tail", "80")),
                ("service-final.jsonl", ("ps", "--all", "--format", "json")),
            ]:
                try:
                    (args.output / name).write_text(compose(*items, timeout=30))
                except (RuntimeError, subprocess.TimeoutExpired) as error:
                    (args.output / name).write_text(str(error))
            compose("down", "--volumes", "--remove-orphans", timeout=90)


if __name__ == "__main__":
    main()
