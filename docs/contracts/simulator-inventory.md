# Python simulator port inventory (M1B-01)

Source: `apps/api/app/logic.py`, `simulator.py` and versioned JSON config at the M0 baseline. This completes the port inventory only; no Go simulator is implemented.

## Actual model and clocks

There are 26 emitted points per tick in point_order.json. Normal mode independently chooses an entry from each tag’s baseline_choices list using Python’s global random.choice. Duplicate list entries therefore carry extra probability (notably shed_load_pct). There is no persisted facility state or physical initial equilibrium. Each frame shares utc_now() as source time; the wall-clock loop sleeps SIM_INTERVAL_SECONDS after publishing. Publish and network work add to the interval, so it is not a fixed-step model.

Profile progress is min(max(now - activated_at, 0) / max(expires_at - activated_at, 1 second), 1). Between adjacent profile knots (p0,v0), (p1,v1), value = v0 + (v1-v0)*(progress-p0)/(p1-p0). Before the first knot use its value; after the last use its value. A nonpositive span takes the right value. No numerical integration or heat/power conservation equation is present.

Only tags named in a scenario profile interpolate; all others continue independent random baseline choice. build_point rounds every metric to one decimal and attaches configured unit and source time. This also rounds dimensionless PUE values such as 1.31 to 1.3; preserve/document the baseline rather than silently adding precision during parity testing.

## Initial-condition inputs

These are normal-mode candidate ranges, not distributions over unique values or validated operating envelopes. Exact lists and weights remain normative in baseline_choices.json. A deterministic Go run must snapshot initial inputs, PRNG algorithm/version and seed. Python and Go PRNGs are not assumed to produce the same sequence from the same integer seed.

| Asset path | Metric | Unit | Candidate min–max | List entries |
|---|---|---|---|---|
| rack/rack-a01 | rack_temp_c | C | 23.8–27.1 | 5 |
| rack/rack-a01 | rack_kw | kW | 4.2–6.0 | 5 |
| rack/rack-b02 | rack_temp_c | C | 23.5–26.6 | 5 |
| rack/rack-b02 | rack_kw | kW | 3.9–5.8 | 5 |
| hvac/hvac-1 | hvac_supply_temp_c | C | 17.2–20.4 | 5 |
| hvac/hvac-1 | hvac_return_temp_c | C | 27.0–31.0 | 5 |
| hvac/hvac-1 | hvac_fan_speed_pct | % | 48.0–72.0 | 5 |
| hvac/hvac-2 | hvac_supply_temp_c | C | 17.0–20.2 | 5 |
| hvac/hvac-2 | hvac_return_temp_c | C | 26.8–30.7 | 5 |
| hvac/hvac-2 | hvac_fan_speed_pct | % | 46.0–70.0 | 5 |
| power/ups-1 | ups_load_pct | % | 42.0–66.0 | 5 |
| power/ups-1 | ups_battery_pct | % | 96.0–100.0 | 5 |
| power/ups-2 | ups_load_pct | % | 40.0–64.0 | 5 |
| power/ups-2 | ups_battery_pct | % | 96.0–100.0 | 5 |
| power/pdu-1 | pdu_branch_load_pct | % | 34.0–58.0 | 5 |
| power/pdu-2 | pdu_branch_load_pct | % | 32.0–56.0 | 5 |
| utility/utility-grid | utility_price_usd_mwh | USD/MWh | 82.0–146.0 | 5 |
| utility/utility-grid | utility_capacity_mw | MW | 9.5–10.5 | 5 |
| compute/gpu-cluster-a | gpu_load_pct | % | 62.0–86.0 | 5 |
| compute/gpu-cluster-a | gpu_power_kw | kW | 860.0–1180.0 | 5 |
| compute/gpu-cluster-a | shed_load_pct | % | 0.0–8.0 | 5 |
| cooling/chilled-water-loop | chilled_water_supply_temp_c | C | 14.8–16.4 | 5 |
| cooling/chilled-water-loop | chilled_water_return_temp_c | C | 20.8–23.2 | 5 |
| cooling/chilled-water-loop | cooling_power_kw | kW | 330.0–465.0 | 5 |
| kpi/facility | pue | ratio | 1.31–1.43 | 5 |
| kpi/facility | power_cost_usd_hr | USD/hr | 96.0–168.0 | 5 |

## Fault/profile inventory

| Scenario | Profiled tags / total | Inputs and relationships |
|---|---|---|
| power_outage | 16 / 26 | Programmed rack/HVAC/UPS/PDU traces: utility sag/transfer narrative, not a calculated electrical network. |
| cooling_degradation | 16 / 26 | Programmed HVAC-1 warming/fan ramp and rack temperature drift; HVAC-2 responds by its own trace. Rack temperature does not exceed its critical threshold in this profile. |
| load_transfer | 16 / 26 | Programmed receiving/donating UPS/PDU traces plus thermal traces; no Kirchhoff/load-balance solver. |
| demand_response | 20 / 26 | Programmed utility/GPU/load-shed/cooling/PUE/cost traces; API parameters are saved/emitted but generate_profiled_points does not apply parameter values to the profile. |

## Equipment relationships and restoration

Zone/asset identity is looked up from zone_by_asset.json. Topic asset types for UPS/PDU are power. Profile co-variation supplies the apparent relationships; there is no dynamic rack-to-air-to-chilled-water coupling, battery state integration, A/B topology propagation or computed PUE/cost equation. Units and thresholds are defined separately in metric_units.json and alarm_rules.json. The cooling scenario event asset cooling-loop-a differs from telemetry chilled-water-loop, as M0 already records.

API and simulator share one control file, owned by API writes/reset and simulator reads/expiry. Parameters, scenario/correlation IDs and wall timestamps are described in api-and-events.md. Expiry/reset returns to independent normal choices, not a continuous thermal recovery equation. Profile end values can remain abnormal immediately before that switch. Reset event reasons can differ across API/simulator paths.

## Port sequencing and validation

M1B-02–06: introduce a pure model boundary, fixed simulation clock, seeded/versioned RNG, run identity and input snapshot. M1B-07–13: port the existing point/profile behavior against explicit controlled fixtures first; document any fidelity changes separately. M1B-14–25: add run lifecycle, pause/step/speed and durable recordings with distinct identities. M1B-26–31: compare controlled traces, add the control/MQTT adapters, verify one producer and test rollback in a separate simulator PR.

Use the 78 M0 cooling samples as controlled observations, not as proof of calibrated physical behavior or a production seeded-clock API. The current fixtures inject a Python clock/choice function in tests; that seam is not exposed by the production simulator.
