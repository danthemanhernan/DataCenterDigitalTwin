"""Bounded, opt-in read model over finalized synthetic Go recordings."""

from __future__ import annotations

import json
import math
import os
import stat
from datetime import datetime
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response

router = APIRouter(prefix="/simulator/runs", tags=["simulator archive"])
MAX_DIRECTORIES = 500
MAX_PREVIEW_FRAMES = 3600
MAX_WINDOW = 300
MAX_FRAME_BYTES = 32_768


def archive_dir() -> Path | None:
    root = os.getenv("SIMULATOR_RECORDINGS_ROOT")
    if not root:
        return None
    return Path(root) / "runs"


def read_object(data: bytes) -> dict:
    row = json.loads(data)
    if not isinstance(row, dict):
        raise ValueError("Expected an object")
    return row


def open_regular(path: Path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError("Expected a regular file")
    return os.fdopen(fd, "rb")


def read_header(path: Path) -> dict:
    with open_regular(path) as stream:
        data = stream.read(128 * 1024 + 1)
        if len(data) > 128 * 1024:
            raise ValueError("Invalid recording header size")
        return read_object(data)


def parse_time(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Timestamp needs a timezone")
    return stamp


def manifest(path: Path) -> dict:
    end = read_header(path / "end.json")
    meta = read_header(path / "metadata.json")
    if meta["run_id"] != path.name or not isinstance(meta["model_version"], str):
        raise ValueError("Run identity mismatch")
    parse_time(meta["source_start"])
    parse_time(end["audit_time"])
    step_ns = meta["step_ns"]
    seed = meta["seed"]
    if type(step_ns) is not int or not 1 <= step_ns <= 86_400_000_000_000 or type(seed) is not int or seed < 0:
        raise ValueError("Invalid seed or step")
    return {
        "run_id": path.name,
        "model_version": meta["model_version"],
        "source_start": meta["source_start"],
        "ended_at": end["audit_time"],
        "seed": str(seed),
        "step_ns": step_ns,
        "reason": end["reason"],
    }


def bounded_line(stream) -> bytes:
    line = stream.readline(MAX_FRAME_BYTES + 1)
    if len(line) > MAX_FRAME_BYTES or (line and not line.endswith(b"\n")):
        raise ValueError("Invalid recording frame size")
    return line


def frame_window(path: Path, run_id: str, first: int, limit: int) -> dict:
    frames = []
    columns = []
    stamp = None
    with open_regular(path / "frames.ndjson") as stream:
        for _ in range(first):
            if not bounded_line(stream):
                return {"signals": [], "frames": [], "has_more": False}
        for tick in range(first, first + limit):
            line = bounded_line(stream)
            if not line:
                return {"signals": columns, "frames": frames, "has_more": False}
            record = read_object(line)
            samples = record["samples"]
            if record["tick"] != tick or not isinstance(samples, list) or not 1 <= len(samples) <= 100:
                raise ValueError("Invalid frame")
            point_keys = []
            values = []
            quality = []
            frame_ts = samples[0]["ts"]
            parsed = parse_time(frame_ts)
            if stamp is not None and parsed < stamp:
                raise ValueError("Time moved backwards")
            stamp = parsed
            for sample in samples:
                point = tuple(sample[key] for key in ("asset_id", "metric", "unit"))
                if not all(isinstance(v, str) and len(v) <= 100 for v in point):
                    raise ValueError("Invalid signal")
                if sample["run_id"] != run_id or sample["sequence"] != tick or sample["ts"] != frame_ts:
                    raise ValueError("Sample identity mismatch")
                value = sample["value"]
                status = sample["quality"]
                if type(value) not in (int, float) or not math.isfinite(value) or not isinstance(status, str):
                    raise ValueError("Invalid sample")
                point_keys.append(point)
                values.append(value)
                quality.append(status)
            if len(set(point_keys)) != len(point_keys) or (columns and columns != point_keys):
                raise ValueError("Signal catalogue changed")
            columns = point_keys
            frames.append({"tick": tick, "ts": frame_ts, "values": values, "quality": quality})
        has_more = bool(bounded_line(stream))
    return {"signals": columns, "frames": frames, "has_more": has_more}


@router.get("")
def list_recordings(response: Response):
    response.headers["Cache-Control"] = "no-store"
    root = archive_dir()
    if root is None:
        return {"enabled": False, "runs": []}
    if not root.exists():
        return {"enabled": True, "runs": []}
    verified = []
    try:
        if root.is_symlink():
            raise ValueError("Recording directory must not be a symlink")
        with os.scandir(root) as entries:
            for index, entry in enumerate(entries):
                if index >= MAX_DIRECTORIES:
                    raise ValueError("Too many recording directories")
                try:
                    if not entry.is_dir(follow_symlinks=False) or str(UUID(entry.name)) != entry.name:
                        continue
                    verified.append(manifest(Path(entry.path)))
                except (OSError, ValueError, KeyError, TypeError):
                    continue
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Recording index unavailable") from exc
    verified.sort(key=lambda row: (parse_time(row["ended_at"]), row["run_id"]), reverse=True)
    return {"enabled": True, "runs": verified[:20]}


@router.get("/{run_id}")
def read_recording(
    run_id: UUID,
    response: Response,
    start_tick: int = Query(0, ge=0, lt=MAX_PREVIEW_FRAMES),
    limit: int = Query(MAX_WINDOW, ge=1, le=MAX_WINDOW),
):
    response.headers["Cache-Control"] = "no-store"
    root = archive_dir()
    if root is None:
        raise HTTPException(404, "Synthetic run archive is disabled")
    path = root / str(run_id)
    try:
        if root.is_symlink() or path.is_symlink():
            raise FileNotFoundError
        run = manifest(path)
        window = frame_window(path, str(run_id), start_tick, min(limit, MAX_PREVIEW_FRAMES - start_tick))
    except FileNotFoundError as exc:
        raise HTTPException(404, "Finalized recording not available") from exc
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, OverflowError) as exc:
        raise HTTPException(409, "Recording is incompatible or incomplete") from exc
    capped = window["has_more"] and start_tick + len(window["frames"]) == MAX_PREVIEW_FRAMES
    return {
        "run": run,
        "start_tick": start_tick,
        **window,
        "has_more": window["has_more"] and not capped,
        "preview_capped": capped,
    }
