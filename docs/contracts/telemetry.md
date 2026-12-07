# Current telemetry, topology and storage behavior

## Publisher and wire

`apps/api/app/simulator.py` publishes one JSON object per point to
`<MQTT_TOPIC_ROOT>/<asset_type>/<asset_id>` (default root `dc/telemetry`). Every
packet has `metric` (string), `value` (number rounded to one decimal), `unit`
(string), `ts` (ISO UTC source timestamp), and `quality` (`good`). Packets do not
contain site, zone, run ID, sequence, sample ID or asset identity fields; identity
is taken from the topic. Default QoS is **0**, without retained publication or
application persistence acknowledgement. The normal loop uses wall time and
random choices; configured scenarios use elapsed wall time and profile
interpolation. A tick shares a source timestamp across its 26 points. Compose's
example interval is 2 seconds; code/Compose fallback is 0.1 seconds.

The supported generation variants are normal, cooling degradation, power outage,
load transfer and demand response. They share the same packet shape. Separate
Control Lab browser packets are not part of this contract.

## Topology and tag inventory

The normative point inventory is `apps/api/app/config/point_order.json`. M0
freezes the following 26 published tags; each tag path is its topic plus metric.
UPS and PDU use **asset_type `power`**, not `ups`/`pdu`.

| Topic suffix | Zone | Metrics (units) |
|---|---|---|
| `rack/rack-a01` | white-space-1 | rack_temp_c (C), rack_kw (kW) |
| `rack/rack-b02` | white-space-2 | rack_temp_c (C), rack_kw (kW) |
| `hvac/hvac-1`, `hvac/hvac-2` | cooling-plant | hvac_supply_temp_c (C), hvac_return_temp_c (C), hvac_fan_speed_pct (%) |
| `power/ups-1`, `power/ups-2` | electrical-room | ups_load_pct (%), ups_battery_pct (%) |
| `power/pdu-1`, `power/pdu-2` | electrical-room | pdu_branch_load_pct (%) |
| `utility/utility-grid` | utility-interconnect | utility_price_usd_mwh (USD/MWh), utility_capacity_mw (MW) |
| `compute/gpu-cluster-a` | ai-compute-hall | gpu_load_pct (%), gpu_power_kw (kW), shed_load_pct (%) |
| `cooling/chilled-water-loop` | cooling-plant | chilled_water_supply_temp_c (C), chilled_water_return_temp_c (C), cooling_power_kw (kW) |
| `kpi/facility` | site-kpi | pue (ratio), power_cost_usd_hr (USD/hr) |

The zone map additionally contains rack-a02 and rack-b01, but the Python point
order does not publish those assets. Scenario events can name `cooling-loop-a`;
this is not the telemetry asset `chilled-water-loop` or a configured MQTT tag.
These identity differences are recorded, not silently reconciled in M0.

## Normalization and missing fields

`parse_payload` decodes UTF-8 JSON and parses `ts`. Missing, null or empty `ts`
uses the receive clock; naive ISO dates/times are UTC and offsets convert to UTC.
Unsupported numeric timestamps raise TypeError; invalid ISO text raises
ValueError. Malformed JSON fails, and an array fails with AttributeError because
it lacks `.get`. There is no invalid-packet recovery wrapper in the current
callback; rejection/dead-letter behavior is not guaranteed.

The final two topic segments override any identity fields in the body. There is
no root/type allow-list validation in the normalizer. Unknown assets map to
zone `unknown`. Site comes from SITE_NAME (default DC-SJC-LAB). Metric and value
are required; value uses Python `float` (including numeric strings and booleans).
Missing metric/value or malformed values raise. No explicit nonfinite-value
validation exists. Missing unit becomes `""`; missing quality becomes `good`;
explicit null unit/quality pass through and are incompatible with non-null
storage columns. No unit inference or conversion is performed.

Status/alarm text are derived from configured metric thresholds, not body alarm
fields or quality. Threshold equality activates warning/critical. Inverse rules
include UPS battery (warning <=30, critical <=20); rack temperature warns >=32
and is critical >=38. Unknown metrics are normal. Severity is 0/50/100. These
are stateless classifications, not delayed alarm lifecycle transitions.

## ClickHouse contract

`deploy/clickhouse/sql/init.sql` defines `dc_twin.telemetry_raw`, a MergeTree
ordered by `(asset_type, asset_id, metric, ts)`. Existing insert column order:

| Columns | Storage type |
|---|---|
| ts, ingested_at | DateTime64(3, 'UTC') |
| site, zone, asset_type, metric, unit, status, quality, source | LowCardinality(String) |
| asset_id, alarm_text, source_topic | String |
| value | Float64 |
| severity_score | UInt8 |

`ts` is parsed source time; `ingested_at` is normalization/receive time, not commit
time. `source` is `mqtt-ingest`; `source_topic` preserves the full incoming topic.
Topology/units/alarm configuration are shared JSON files. Schema and defaults
are characterized here; M0 does not migrate a table or change its ordering key.

## Existing buffering versus intended fixes

| Existing Python behavior | Intended migration behavior (not implemented by this PR) |
|---|---|
| Default batch 100, time threshold 5 seconds; time checked only on message arrival | Timer-driven idle flush independent of later arrivals |
| Removes batch from buffer before insert succeeds | Retain failed batches until confirmed success; bounded retry/backpressure |
| No explicit callback recovery, persistence ack, durable queue or graceful drain | Explicit errors and shutdown policy with a bounded drain; document losses |
| Repeated/late packets append ordinary rows | Decide idempotency/late policy explicitly before durable/live-state claims |

The smoke uses a post-threshold marker to flush the final Python batch. This is
an observation aid, not an idle-flush fix. Characterization tests intentionally
record the current failed-batch loss; future implementations must not treat
that test as their target semantics.

## Duplicate, late and persist/ack candidates — unresolved

Current behavior appends every accepted packet, including duplicates and late
source timestamps. There is no telemetry unique ID or run identity, and a table
sort key is not a uniqueness constraint. Existing historical alarm views can
therefore expose old abnormal points; append behavior does not define a safe
late-data policy for future live alarm state.

Candidates for later design review:

1. Preserve raw append-only arrivals with explicit sample identity and duplicate
   flags; make projections idempotent. Alternatively deduplicate the storage
   path, after documenting the engine/merge/query implications. **Unresolved.**
2. Use `(run_id, tag_path, sequence)` or a producer-stable sample ID as logical
   identity. Define sequence reset, reconnect and independent rerun semantics.
   Do not infer identity solely from timestamps. **Unresolved.**
3. Keep late data for historical analysis, but reject/quarantine it from live
   state behind a per-source watermark. Decide permitted lateness and replay
   mode separately. Do not let old data silently rewrite live history. **Unresolved.**
4. Candidate durability boundary: QoS 1 with persistent sessions, bounded/durable
   buffering as required, and acknowledgement after a confirmed database insert.
   Plan poison-message handling and idempotent redelivery. This is at-least-once
   delivery with duplicate windows, not exactly once. **Unresolved.**

QoS 0 cannot recover packets lost during disconnect, process failure or overload.
An insert timeout after server commit is ambiguous; retries can duplicate data.
No broker migration, persist/ack cutover or guarantee is introduced in M0.

## Additive v2 envelope draft

The [draft schema](telemetry-v2.schema.json) and [example](telemetry-v2.example.json)
keep legacy metric/value/unit/quality/ts while proposing schema_version, site,
asset_type/id, tag_path, run_id, sequence and sample_id. `ts` remains source time;
run_id identifies one run independently of scenario_id. Sequence scope is one
run/tag; sample_id must be stable across delivery retries. These identity rules
are proposals requiring review. Current ingest ignores added metadata and
continues using topic/site configuration; it does not persist run/sample IDs.
No runtime validator or schema migration is added. The schema is illustrative,
not a claim that new producers may safely rely on those fields today.
