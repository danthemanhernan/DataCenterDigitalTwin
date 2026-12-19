"""Drive a seeded cooling scenario in a disposable stack, then investigate over MCP."""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/m0"))
from compose_smoke import isolate_config  # noqa: E402

START = "2026-01-04T12:00:00Z"
SCHEDULE = [
    {
        "tick": 100,
        "command": {
            "action": "fault",
            "scenario": "cooling_degradation",
            "duration_ns": 10_000_000_000,
        },
    },
    {"tick": 200, "command": {"action": "restore"}},
]


def run(*args, timeout=120):
    result = subprocess.run(
        args, text=True, capture_output=True, cwd=ROOT, timeout=timeout
    )
    if result.returncode:
        raise RuntimeError(f"{args[:4]} failed:\n{result.stdout}\n{result.stderr}")
    return result.stdout


def wait_for_ingester(compose):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if "NATS subscribed" in compose("logs", "--no-color", "ingest"):
            return
        time.sleep(0.25)
    raise RuntimeError("Go ingester did not subscribe to NATS")


def main():
    project = "dc-m0-mcp04-" + uuid4().hex[:8]
    deploy = ROOT / "deploy/compose"
    base = [
        "docker",
        "compose",
        "--env-file",
        str(deploy / ".env.example"),
        "-f",
        str(deploy / "docker-compose.yml"),
        "-f",
        str(deploy / "mcp.override.yml"),
    ]
    with tempfile.TemporaryDirectory(prefix=project) as directory:
        work = Path(directory)
        config = isolate_config(
            json.loads(run(*base, "config", "--format", "json")), project
        )
        config["services"]["ingest"]["environment"]["INGEST_FLUSH_SECONDS"] = "0.2"
        schedule = work / "schedule.json"
        schedule.write_text(json.dumps(SCHEDULE))
        config["services"]["simulator"]["volumes"].append(
            {
                "type": "bind",
                "source": str(schedule),
                "target": "/cooling-schedule.json",
                "read_only": True,
            }
        )
        config_path = work / "compose.json"
        config_path.write_text(json.dumps(config))
        binary = work / "cooling-investigation"
        run(
            "go",
            "-C",
            str(ROOT / "apps/mcp-server"),
            "build",
            "-o",
            str(binary),
            "./cmd/cooling-investigation",
            timeout=180,
        )

        def compose(*args, timeout=120):
            return run(
                "docker",
                "compose",
                "-p",
                project,
                "-f",
                str(config_path),
                *args,
                timeout=timeout,
            )

        try:
            compose("build", "api", "mcp", "ingest", "simulator", timeout=600)
            compose("up", "-d", "--wait", "--wait-timeout", "90", "ingest", "mcp")
            wait_for_ingester(compose)
            compose(
                "run",
                "--rm",
                "--no-deps",
                "-e",
                "EVENT_STORE_ENABLED=false",
                "simulator",
                "--seed=42",
                "--ticks=300",
                "--step=100ms",
                "--speed=5",
                f"--start={START}",
                "--listen=",
                "--control=",
                "--schedule=/cooling-schedule.json",
            )
            address = compose("port", "mcp", "8093").strip()
            # A graceful collector stop drains the final batch before the MCP read.
            compose("stop", "ingest")
            client = [
                str(binary),
                "--endpoint",
                f"http://{address}/mcp",
                "--phase-seconds",
                "10",
            ]
            print(run(*client, "--start", START, "--expect-recovery"), end="")
            missing = run(*client, "--start", "2026-01-04T12:00:02Z")
            if "inconclusive: missing one-second" not in missing:
                raise RuntimeError(
                    f"expected incomplete coverage to be reported:\n{missing}"
                )
            print("PASS: incomplete recovery window was reported as inconclusive")
        except Exception:
            print(compose("logs", "--no-color", "--tail", "25"), file=sys.stderr)
            raise
        finally:
            compose("down", "--volumes", "--remove-orphans")


if __name__ == "__main__":
    main()
