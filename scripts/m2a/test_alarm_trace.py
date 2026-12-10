import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

from alarm_trace import compare, normalize, replay

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parents[1] / "docs/testing/m2a"


def fixture(name="retrigger-before-ack"):
    return json.loads((FIXTURES / f"{name}.synthetic.json").read_text(encoding="utf-8"))


class TraceTests(unittest.TestCase):
    def test_same_behavior_with_different_ids_wall_time_and_status_order(self):
        expected = fixture()
        actual = deepcopy(expected)
        for step in actual["steps"]:
            step["status"].reverse()
            for row in (*step["status"], *step["journal"]):
                row["id"] = "another-system-" + row["id"]
                row["wall_time"] = "2060-01-01T00:00:00Z"
        self.assertEqual(compare(expected, actual), 8)

    def test_ack_must_not_clear_active_occurrence(self):
        expected = fixture("ack-while-active")
        actual = deepcopy(expected)
        actual["steps"][4]["status"].clear()
        with self.assertRaisesRegex(ValueError, "ack: status differs"):
            compare(expected, actual)

    def test_retrigger_cannot_reuse_old_occurrence(self):
        actual = fixture()
        for step in actual["steps"]:
            for row in (*step["journal"], *step["status"]):
                if row["id"] == "b":
                    row["id"] = "a"
        with self.assertRaisesRegex(ValueError, "repeated activation ID"):
            normalize(actual)

    def test_ack_cannot_target_new_occurrence(self):
        expected = fixture()
        actual = deepcopy(expected)
        actual["steps"][-1]["journal"][-1]["id"] = "b"
        with self.assertRaisesRegex(ValueError, "ack-only-first: journal differs"):
            compare(expected, actual)

    def test_reject_rewritten_journal(self):
        actual = fixture()
        actual["steps"][-1]["journal"].pop(0)
        with self.assertRaisesRegex(ValueError, "cumulative journal was rewritten"):
            normalize(actual)

    def test_reject_decreasing_process_time(self):
        actual = fixture()
        actual["steps"][3]["at_ms"] = 1
        with self.assertRaisesRegex(ValueError, "invalid process time"):
            normalize(actual)

    def test_parity_mode_rejects_synthetic_captures(self):
        with self.assertRaisesRegex(ValueError, "Ignition 8.3.11 capture"):
            compare(fixture(), fixture(), parity=True)

    def test_replay_drives_adapter_in_virtual_time(self):
        expected = fixture("ack-while-active")

        class ScriptedTestAdapter:
            build = "test-only"

            def __init__(self):
                self.calls = []
                self.status = []
                self.journal = []

            def apply(self, at_ms, action):
                step = expected["steps"][len(self.calls)]
                self.calls.append((at_ms, action))
                self.status[:] = step["status"]
                self.journal[:] = step["journal"]

            def snapshot(self):
                return self.status, self.journal

        adapter = ScriptedTestAdapter()
        actual = replay(expected, adapter)
        self.assertEqual(adapter.calls, [(s["at_ms"], s["action"]) for s in expected["steps"]])
        self.assertEqual(compare(expected, actual), 7)
        self.assertEqual(actual["origin"], "twin")

    def test_cli(self):
        file = FIXTURES / "ack-while-active.synthetic.json"
        cmd = [sys.executable, str(HERE / "alarm_trace.py"), str(file), str(file)]
        passed = subprocess.run(cmd, capture_output=True, text=True, check=False)
        self.assertEqual(passed.returncode, 0)
        self.assertIn("7 checkpoints matched", passed.stdout)
        self.assertIn("not parity evidence", passed.stdout)
        rejected = subprocess.run([*cmd, "--parity"], capture_output=True, text=True, check=False)
        self.assertEqual(rejected.returncode, 1)
        self.assertIn("requires an Ignition 8.3.11 capture", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
