# R1.5 pre-step worker smoke v1 — no natural LC-2 maneuver candidate

Run: 48059925292  
P2 real-http job: 147455258427  
Paired request: lineage 101, scene ramp_merge, seed 58000, traffic density 0.08, target speed 9 m/s, max 300 steps.

Both baseline and opt-in LC-3 runs completed 300 world steps from exactly the same initial ego state:
- x = 5.00584602355957
- y = -0.00005479700121213682
- yaw = -0.00003435477806235099
- speed = 0.2436111132724121 m/s

| Mode | LC-2 action counts | LC-3 states | Applied LC-3 steps | Collisions | Off-road |
|---|---|---|---:|---:|---:|
| Disabled baseline | keep: 300 | keep | 0 | 0 | 0 |
| LC-3 enabled | keep: 300 | keep | 0 | 0 | 0 |

The pre-step worker ran without an exception; scene archives and per-frame provenance were written. However, the scenario never produced an LC-2 change_left/change_right recommendation, so no LC-3 candidate was naturally eligible and the action adapter correctly remained fail-closed. The smoke script exited nonzero because its acceptance condition requires at least one actual candidate to reach world.step. This is a behavioral coverage failure, not an execution/serialization failure.

The unchanged LC-2 policy requires:
- an observed current-lane front vehicle;
- at least 2.0 m/s screened speed gain;
- front/rear gaps and TTC meeting the current fixed screening values;
- adjacent lane availability and route compatibility.
No thresholds were changed in response to this run.

The first single-scene result is preserved. A separately versioned smoke v2 expands to a fixed three-case exploratory matrix (ramp_merge/58000, dense_progress/58001, intersection_yield/58002), paired baseline/enabled with identical initial states. It reports LC-2 rejection reasons and candidate availability; it will not relax the screening gate. If the matrix still yields zero applied steps, the next task is to determine whether the available observations/scenarios can produce a legitimate LC-2 maneuver candidate, not to force steering or weaken gap/TTC criteria.

This is exploratory integration evidence only. No R1 model, formal SOTA protocol, reserved data or release changed.
