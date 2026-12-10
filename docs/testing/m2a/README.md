# M2A alarm reference harness

This is an offline comparison harness and a local Gateway capture runbook, not
evidence of Ignition parity. The two checked-in traces are synthetic assertions
from the product roadmap. The runtime alarm worker is unchanged. The
[reference feature matrix](../../contracts/ignition-matrix.csv) remains NOT_RUN.

## Run the offline harness

From the repo root, with Python 3.11 or newer (no third-party libraries):

```sh
python -m unittest discover -s scripts/m2a -v
python scripts/m2a/alarm_trace.py \
  docs/testing/m2a/ack-while-active.synthetic.json \
  docs/testing/m2a/ack-while-active.synthetic.json
```

The fixtures check acknowledgement without clearing and a new occurrence after
clear/retrigger before the first occurrence is acknowledged. Adapter API:
`apply(at_ms, action)` followed by `snapshot() -> (status, cumulative_journal)`.
The replay driver sends virtual timestamps with no sleeping. The adapter owns
timer ordering if a sample and deadline share a timestamp. No production adapter
is included in this PR.

## Capture format (v1)

- Header: `schema: 1`, `origin` (`synthetic`, `ignition`, or `twin`), exact
  `build`, `scenario`, `config` (effective settings, including journal/status
  filters), and a nonempty ordered `steps` array.
- Checkpoint: unique `id`, nondecreasing integer `at_ms` (elapsed logical test
  time, not absolute wall time), `action` (type and details), `status` (live
  snapshot), and `journal` (ordered cumulative transitions since test start).
  Ack actions refer to the activation ordinal for a logical source, not a raw ID.
- Status rows: `id` (original occurrence ID), `source` (logical source), and
  `state` (ActiveUnacked, ActiveAcked, ClearUnacked or ClearAcked). A filtered
  source can be absent, not silently reclassified. Journal rows: same `id` and
  `source`, and `kind` (active, clear, ack). Use a fresh run with no carry-in
  events. An activation must be present in the journal for every live row.
- IDs normalize by activation order per source. Status ordering is ignored;
  journal order and duplicates are preserved. Keep raw timestamps as diagnostic
  fields (e.g. `wall_time`), but the comparison ignores them. Do not edit
  observed events to match an expectation. Link the raw capture and build
  evidence in the matrix; `--parity` checks metadata, not its authenticity.

## Capture on an isolated Gateway

1. Use **Ignition 8.3.11** as this harness's working reference. Record the build
   shown by the Gateway, installer/image provenance, and alarm tag configuration.
   The [8.3.11 release notes](https://inductiveautomation.com/downloads/releasenotes/8.3.11)
   document fixes for percent-deadband clearing and alarm script return types.
   Use a disposable instance with synthetic tags only. Do not use a production
   Gateway, database, existing stack, notifications or real facility connections.
2. Create a dedicated alarm journal profile and three memory tags: Double
   `RackTemp` (normal 35, Above Setpoint 38, absolute deadband 1, manual ack),
   Double `Flow` (normal 100, Below Setpoint 80), and Boolean `FanFault`
   (normal false, Equal true). Log all three transitions. Use a unique subfolder under `M2A_Lab`
   for each run; export the resulting configuration. Start on RackTemp only.
3. For the first lifecycle-only capture, use zero on/off delay so journal
   delivery and wall-clock scheduling don't masquerade as timer differences.
   Use the action sequence from each synthetic fixture, dropping intermediate
   delay-only checkpoints and recording a new config/scenario ID and elapsed
   schedule. After each input, wait for the lab journal to settle before
   recording the paired snapshots; write down that settle period. If the status
   flips during collection, repeat the checkpoint before issuing any new action.
4. Use [queryStatus](https://docs.inductiveautomation.com/docs/8.3/appendix/scripting-functions/system-alarm/system-alarm-queryStatus)
   with explicit source, state and shelving filters, and
   [queryJournal](https://docs.inductiveautomation.com/docs/8.3/appendix/scripting-functions/system-alarm/system-alarm-queryJournal)
   with the same source, run-start window and dedicated profile. Record every
   journal row (excluding system events for these two cases). The
   [scripting object reference](https://docs.inductiveautomation.com/docs/8.3/appendix/reference-pages/scripting-object-reference)
   documents `getId()`, `isCleared()`, `isAcked()`, and
   `getLastEventState()`. Preserve the actual event ordering and record wall
   timestamps separately. Don't infer journal transitions from the live table.
5. Replay the **recorded** actions and configuration against a Twin adapter.
   Use `python scripts/m2a/alarm_trace.py gateway.json twin.json --parity`.
   Compare these lifecycle cases first. Capture delays separately using measured
   timing bounds; a Designer/Gateway wall-clock run cannot prove exact 1 ms
   boundaries. Record raw fixtures and results before checking off parity rows.

### Capture helper for the Designer

On the disposable instance, create a Project Library module named
`m2a_capture` with [ignition_capture.py](../../../scripts/m2a/ignition_capture.py).
In the Designer Script Console, create one capture per run; keep the console
session open across checkpoints. Use the exact source shown by the Gateway and
record the actual effective settings and run provenance.

```python
cfg = {"source": "rack/high", "ack_mode": "manual", "mode": "high",
       "setpoint": 38, "absolute_deadband": 1, "active_delay_ms": 0,
       "clear_delay_ms": 0, "include_shelved": False, "include_system": False}
capture = m2a_capture.Capture(
    system, "M2AJournal", "prov:default:/tag:M2A_Lab/case1/RackTemp:/alm:high",
    "rack/high", "ack-while-active-ignition", cfg)
capture.checkpoint("baseline", 0, {"type": "sample", "source": "rack/high",
                                    "value": 35, "quality": "good"})
```

Perform the remaining sample and ack actions separately using the synthetic
test tag and named occurrence; call `capture.checkpoint` with each input after
its live status and journal have settled. Pass actual elapsed input times,
not delays copied from the synthetic fixture. Call `print(capture.json())`
and save the output in a local JSON file. The helper performs no writes. It
retains original UUIDs/timestamps, checks the live view around the journal
query, and rejects ambiguous journal ties rather than inventing event order.
The helper has offline tests against a fake scripting API; it has not been
run against a live Gateway.


Still open: real Gateway captures, low/discrete verification, ack modes/notes,
threshold boundaries, delay interruptions, quality, startup and restart,
shelving and system events. PostgreSQL persistence, late-input handling and a
production adapter remain in M2B.
