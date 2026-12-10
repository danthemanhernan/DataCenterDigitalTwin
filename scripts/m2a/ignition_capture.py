"""Read-only snapshot adapter for a disposable Ignition 8.3.11 test Gateway.

Paste into an Ignition Project Library script. Keep this compatible with
Jython 2.7. The caller issues tag edits/acks separately and retains raw JSON.
"""

STATES = ("ActiveUnacked", "ActiveAcked", "ClearUnacked", "ClearAcked")
KINDS = {"active": "active", "cleared": "clear", "clear": "clear", "acknowledged": "ack"}


class Capture:
    def __init__(self, system, journal_name, raw_source, logical_source, scenario, config):
        build = str(system.util.getVersion())
        if build != "8.3.11":
            raise ValueError("Expected Ignition 8.3.11; got " + build)
        if not journal_name or "*" in raw_source or "/tag:M2A_Lab/" not in raw_source:
            raise ValueError("Use a dedicated journal and an exact source under M2A_Lab")
        if config.get("source") != logical_source:
            raise ValueError("Configuration source and logical source must match")
        self.system = system
        self.journal_name = journal_name
        self.raw_source = raw_source
        self.logical_source = logical_source
        self.start = system.date.now()
        self.trace = {
            "schema": 1,
            "origin": "ignition",
            "build": build,
            "scenario": scenario,
            "config": dict(config),
            "steps": [],
            "capture": {"source": raw_source, "journal": journal_name, "started_ms": int(self.start.getTime())},
        }

    def _base(self, event):
        if str(event.getSource()) != self.raw_source:
            raise ValueError("Gateway returned a different source")
        return {"id": str(event.getId()), "source": self.logical_source}

    def _status(self):
        rows = self.system.alarm.queryStatus(source=[self.raw_source], state=list(STATES), includeShelved=False)
        values = []
        for event in rows:
            row = self._base(event)
            row["state"] = ("Clear" if event.isCleared() else "Active") + ("Acked" if event.isAcked() else "Unacked")
            values.append(row)
        return sorted(values, key=lambda row: row["id"])

    def checkpoint(self, name, at_ms, action):
        """Read a checkpoint after the input and the journal have settled."""
        steps = self.trace["steps"]
        if not name or any(row["id"] == name for row in steps):
            raise ValueError("Checkpoint names must be nonempty and unique")
        if at_ms < 0 or (steps and at_ms < steps[-1]["at_ms"]):
            raise ValueError("Checkpoint time must not run backwards")
        before = self._status()
        now = self.system.date.now()
        events = self.system.alarm.queryJournal(
            startDate=self.start,
            endDate=now,
            journalName=self.journal_name,
            source=[self.raw_source],
            includeSystem=False,
            includeShelved=False,
        )
        journal = []
        for event in events:
            row = self._base(event)
            event_kind = str(event.getLastEventState()).lower()
            if event_kind not in KINDS:
                raise ValueError("Unsupported journal transition: " + event_kind)
            row["kind"] = KINDS[event_kind]
            row["wall_ms"] = int(event["EventTime"].getTime())
            journal.append(row)
        journal.sort(key=lambda row: row["wall_ms"])
        if len({row["wall_ms"] for row in journal}) != len(journal):
            raise ValueError("Journal timestamp collision: do not infer event order; recapture with spaced inputs")
        after = self._status()
        journal_ids = {event["id"] for event in journal}
        if before != after or any(row["id"] not in journal_ids for row in after):
            raise ValueError("Live view/journal not settled; retry this checkpoint before the next input")
        if steps and journal[: len(steps[-1]["journal"])] != steps[-1]["journal"]:
            raise ValueError("Journal no longer contains the prior checkpoint as a prefix")
        result = {
            "id": name,
            "at_ms": at_ms,
            "action": dict(action),
            "status": after,
            "journal": journal,
            "captured_wall_ms": int(now.getTime()),
        }
        steps.append(result)
        return result

    def json(self):
        return self.system.util.jsonEncode(self.trace)
