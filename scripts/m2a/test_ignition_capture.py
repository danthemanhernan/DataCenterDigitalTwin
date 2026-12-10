import json
import unittest
from types import SimpleNamespace

from alarm_trace import normalize
from ignition_capture import Capture

SOURCE = "prov:default:/tag:M2A_Lab/case1/RackTemp:/alm:high"


def stamp(ms):
    return SimpleNamespace(getTime=lambda: ms)


class Event:
    def __init__(self, oid, time, kind, cleared=False, acked=False):
        self.oid, self.time, self.kind = oid, time, kind
        self.cleared, self.acked = cleared, acked

    def getId(self):
        return self.oid

    def getSource(self):
        return SOURCE

    def getLastEventState(self):
        return self.kind

    def isCleared(self):
        return self.cleared

    def isAcked(self):
        return self.acked

    def __getitem__(self, key):
        if key != "EventTime":
            raise KeyError(key)
        return stamp(self.time)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.status, self.journal = [], []
        self.clock = 50
        self.requests = []
        self.sys = SimpleNamespace(
            util=SimpleNamespace(getVersion=lambda: "8.3.11", jsonEncode=json.dumps),
            date=SimpleNamespace(now=lambda: stamp(self.clock)),
            alarm=SimpleNamespace(queryStatus=self.query_status, queryJournal=self.query_journal),
        )

    def query_status(self, **options):
        self.requests.append(("status", options))
        return self.status

    def query_journal(self, **options):
        self.requests.append(("journal", options))
        return self.journal

    def new_capture(self, source=SOURCE):
        return Capture(self.sys, "m2a-journal", source, "rack/high", "ack-reference", {"source": "rack/high"})

    def test_documented_calls_and_occurrence_identity(self):
        capture = self.new_capture()
        self.clock = 100
        self.status = [Event("gw-1", 90, "Active")]
        self.journal = list(self.status)
        capture.checkpoint("active", 10, {"type": "sample", "value": 40})
        self.clock = 200
        self.status = [Event("gw-1", 110, "Acknowledged", acked=True)]
        self.journal.insert(0, self.status[0])  # query returns newest first
        capture.checkpoint("acked", 110, {"type": "ack", "activation": 1})
        result = json.loads(capture.json())
        steps = normalize(result)
        self.assertEqual(steps[1]["journal"], [("rack/high", 1, "active"), ("rack/high", 1, "ack")])
        self.assertEqual(steps[1]["status"], [("rack/high", 1, "ActiveAcked")])
        self.assertEqual(self.requests[1][1]["source"], [SOURCE])
        self.assertEqual(self.requests[1][1]["journalName"], "m2a-journal")

    def test_refuse_unsettled_or_ambiguous_journal(self):
        capture = self.new_capture()
        self.status = [Event("gw-1", 90, "Active")]
        with self.assertRaisesRegex(ValueError, "not settled"):
            capture.checkpoint("active", 10, {"type": "sample"})
        self.journal = [Event("gw-1", 90, "Active"), Event("gw-1", 90, "Acknowledged")]
        with self.assertRaisesRegex(ValueError, "timestamp collision"):
            capture.checkpoint("active", 10, {"type": "sample"})
        self.assertEqual(capture.trace["steps"], [])

    def test_refuse_other_version_or_non_lab_source(self):
        with self.assertRaisesRegex(ValueError, "exact source under M2A_Lab"):
            self.new_capture("prov:default:/tag:Real/RackTemp:/alm:high")
        self.sys.util.getVersion = lambda: "8.3.10"
        with self.assertRaisesRegex(ValueError, "Expected Ignition 8.3.11"):
            self.new_capture()


if __name__ == "__main__":
    unittest.main()
