"""Compare both broker paths and verify reconnect and rollback in a disposable stack."""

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


def run(*args, timeout=90):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{args[:4]} failed:\n{result.stdout}\n{result.stderr}")
    return result.stdout


def until(probe, description, seconds=25):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = probe()
        if result:
            return result
        time.sleep(0.2)
    raise AssertionError(f"Timed out waiting for {description}")


def main():
    project = "dc-m0-nats-" + uuid4().hex[:8]
    deploy = ROOT / "deploy/compose"
    base = [
        "docker",
        "compose",
        "--env-file",
        str(deploy / ".env.example"),
        "-f",
        str(deploy / "docker-compose.yml"),
    ]
    with tempfile.TemporaryDirectory(prefix=project) as tmp:
        paths = {}
        for name, files in {"mqtt": [], "nats": ["nats.override.yml"]}.items():
            cmd = base + [arg for f in files for arg in ("-f", str(deploy / f))]
            config = isolate_config(
                json.loads(run(*cmd, "config", "--format", "json")), project
            )
            path = Path(tmp) / f"{name}.json"
            path.write_text(json.dumps(config))
            paths[name] = path

        def compose(mode, *args, timeout=90):
            return run(
                "docker",
                "compose",
                "-p",
                project,
                "-f",
                str(paths[mode]),
                *args,
                timeout=timeout,
            )

        def logs(mode, name):
            return compose(mode, "logs", "--no-color", name)

        def query(sql):
            output = compose(
                "nats",
                "exec",
                "-T",
                "clickhouse",
                "sh",
                "-c",
                'exec clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "$1"',
                "clickhouse-client",
                sql,
            )
            return [json.loads(line) for line in output.splitlines()]

        def fixture(mode, day):
            compose(
                mode,
                "run",
                "--rm",
                "--no-deps",
                "-e",
                "EVENT_STORE_ENABLED=false",
                "simulator",
                "--ticks=8",
                "--seed=42",
                "--step=100ms",
                f"--start=2026-01-{day}T12:00:00Z",
                "--listen=",
                "--control=",
            )

            def rows():
                result = query(f"""
                    SELECT * EXCEPT(ts, ingested_at, source),
                        dateDiff('millisecond', toDateTime64('2026-01-{day} 12:00:00', 3, 'UTC'), ts) AS tick_ms
                    FROM dc_twin.telemetry_raw WHERE toDate(ts) = '2026-01-{day}'
                    ORDER BY tick_ms, asset_type, asset_id, metric LIMIT 209 FORMAT JSONEachRow
                """)
                return result if len(result) >= 208 else None

            result = until(rows, f"{mode} fixture rows")
            assert len(result) == 208, (mode, len(result))
            sources = query(f"""SELECT DISTINCT source FROM dc_twin.telemetry_raw
                        WHERE toDate(ts) = '2026-01-{day}' FORMAT JSONEachRow""")
            assert sources == [{"source": f"{mode}-ingest"}], sources
            return result

        def switch(mode):
            compose(
                mode,
                "up",
                "-d",
                "--no-build",
                "--wait",
                "--wait-timeout",
                "90",
                "ingest",
                timeout=120,
            )
            marker = "NATS subscribed" if mode == "nats" else "MQTT subscribed"
            until(lambda: marker in logs(mode, "ingest"), f"{mode} subscription")

        try:
            compose("mqtt", "build", "api", "ingest", "simulator", timeout=600)
            switch("mqtt")
            baseline = fixture("mqtt", "01")
            switch("nats")
            assert fixture("nats", "02") == baseline, (
                "normalized NATS rows differ from MQTT"
            )
            print(
                "PASS: 208 deterministic rows match MQTT, excluding receive time and transport label",
                flush=True,
            )

            compose(
                "nats",
                "up",
                "-d",
                "--no-build",
                "--wait",
                "--wait-timeout",
                "45",
                "simulator",
            )
            ids = {
                service: compose("nats", "ps", "-q", service).strip()
                for service in ("simulator", "ingest")
            }

            def live_count():
                return query("""SELECT count() AS n FROM dc_twin.telemetry_raw
                    WHERE ts > now() - INTERVAL 5 MINUTE AND source = 'nats-ingest' FORMAT JSONEachRow""")[
                    0
                ]["n"]

            until(live_count, "live NATS telemetry")
            compose("nats", "stop", "-t", "1", "nats")
            for service in ids:
                until(
                    lambda: "NATS disconnected" in logs("nats", service),
                    f"{service} disconnect",
                )
            compose("nats", "start", "nats")
            for service, container in ids.items():
                until(
                    lambda: "NATS reconnected" in logs("nats", service),
                    f"{service} reconnect",
                )
                assert compose("nats", "ps", "-q", service).strip() == container
            before = live_count()
            until(lambda: live_count() > before, "new rows after broker restart")
            print(
                "PASS: both Go processes reconnect and fresh ClickHouse writes resume",
                flush=True,
            )

            compose("nats", "stop", "simulator", "ingest")
            switch("mqtt")
            assert fixture("mqtt", "03") == baseline, "MQTT rollback rows differ"
            print(
                "PASS: same services roll back to MQTT and store all 208 expected rows",
                flush=True,
            )
        except BaseException:
            print(
                compose("nats", "logs", "--no-color", "--tail", "35"), file=sys.stderr
            )
            raise
        finally:
            compose("nats", "down", "--volumes", "--remove-orphans", timeout=120)


if __name__ == "__main__":
    main()
