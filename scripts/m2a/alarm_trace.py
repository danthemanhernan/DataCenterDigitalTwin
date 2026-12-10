"""Validate and compare alarm lifecycle traces without an Ignition install."""

import argparse
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

STATES = {"ActiveUnacked", "ActiveAcked", "ClearUnacked", "ClearAcked"}
KINDS = {"active", "clear", "ack"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def token(value):
    return isinstance(value, str) and bool(value.strip())


def normalize(trace):
    """Replace per-system IDs with (source, activation ordinal), preserving history."""
    require(trace["schema"] == 1, "unsupported trace schema")
    require(trace["origin"] in {"synthetic", "ignition", "twin"}, "unknown origin")
    require(token(trace["build"]), "missing producer build")
    require(token(trace["scenario"]), "missing scenario")
    require(isinstance(trace["config"], dict) and trace["config"], "missing test configuration")
    steps = trace["steps"]
    require(isinstance(steps, list) and steps, "empty trace")
    ids = {}
    counts = Counter()
    journal = []
    normalized = []
    labels = set()
    last_at = -1
    for step in steps:
        label, at = step["id"], step["at_ms"]
        require(token(label) and label not in labels, f"missing or duplicate checkpoint: {label!r}")
        labels.add(label)
        require(type(at) is int and at >= 0 and at >= last_at, f"{label}: invalid process time")
        last_at = at
        require(isinstance(step["action"], dict) and token(step["action"].get("type")), f"{label}: missing input")
        require(
            isinstance(step["journal"], list) and isinstance(step["status"], list), f"{label}: expected snapshot lists"
        )
        raw_journal = step["journal"]
        require(raw_journal[: len(journal)] == journal, f"{label}: cumulative journal was rewritten")
        for event in raw_journal[len(journal) :]:
            oid, src, kind = event["id"], event["source"], event["kind"]
            require(token(oid) and token(src) and kind in KINDS, f"{label}: invalid journal event")
            if kind == "active":
                require(oid not in ids, f"{label}: repeated activation ID {oid!r}")
                counts[src] += 1
                ids[oid] = (src, counts[src])
            require(oid in ids and ids[oid][0] == src, f"{label}: unknown occurrence or changed source: {oid!r}")
        journal = raw_journal
        seen = set()
        status = []
        for event in step["status"]:
            oid, src, state = event["id"], event["source"], event["state"]
            require(
                token(oid) and token(src) and state in STATES and oid not in seen,
                f"{label}: invalid/duplicate status row",
            )
            require(oid in ids and ids[oid][0] == src, f"{label}: status occurrence has no matching journal activation")
            seen.add(oid)
            status.append((*ids[oid], state))
        normalized.append(
            {
                "id": label,
                "at_ms": at,
                "action": step["action"],
                "status": sorted(status),
                "journal": [(*ids[event["id"]], event["kind"]) for event in journal],
            }
        )
    return normalized


def replay(plan, adapter):
    """Drive an adapter at exact process timestamps; the adapter owns timer policy."""
    normalize(plan)
    candidate = {**deepcopy(plan), "origin": "twin", "build": adapter.build, "steps": []}
    for step in plan["steps"]:
        # One atomic input includes its process timestamp so the implementation
        # can settle simultaneous timer/input events in its documented order.
        adapter.apply(step["at_ms"], deepcopy(step["action"]))
        status, journal = adapter.snapshot()
        candidate["steps"].append(
            {
                "id": step["id"],
                "at_ms": step["at_ms"],
                "action": deepcopy(step["action"]),
                "status": deepcopy(status),
                "journal": deepcopy(journal),
            }
        )
    return candidate


def compare(reference, candidate, *, parity=False):
    if parity:
        require(
            reference["origin"] == "ignition" and reference["build"] == "8.3.11",
            "parity requires an Ignition 8.3.11 capture",
        )
        require(candidate["origin"] == "twin", "parity requires a Twin capture")
    require(reference["scenario"] == candidate["scenario"], "scenario differs")
    require(reference["config"] == candidate["config"], "test configuration differs")
    left, right = normalize(reference), normalize(candidate)
    require(len(left) == len(right), f"checkpoint count differs: {len(left)} vs {len(right)}")
    for expected, actual in zip(left, right, strict=True):
        for field in expected:
            require(
                expected[field] == actual[field],
                f"{expected['id']}: {field} differs: expected {expected[field]!r}; got {actual[field]!r}",
            )
    return len(left)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--parity", action="store_true", help="require reference and Twin provenance metadata")
    args = parser.parse_args()
    try:
        count = compare(
            json.loads(args.reference.read_text(encoding="utf-8")),
            json.loads(args.candidate.read_text(encoding="utf-8")),
            parity=args.parity,
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(1, f"alarm trace mismatch: {error}\n")
    mode = "reference comparison" if args.parity else "trace comparison (not parity evidence)"
    print(f"PASS: {mode}; {count} checkpoints matched")


if __name__ == "__main__":
    main()
