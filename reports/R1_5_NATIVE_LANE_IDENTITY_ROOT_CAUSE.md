# R1.5 native lane identity root cause — 2026-12-08

## Evidence
P2 paired smoke run 48062962238, artifact 16168292453, ZIP SHA-256 `22351a7857162e0e101a4cfa3cd1e1dc3eedb012554a9c3d06fd55a435439a1d`.

After fixing native ego lookup, all six paired runs matched `agent0` to the immutable scene snapshot with squared position error 0.0. The native topology was available and left/right candidate lanes were present in most frames. Yet topology reported `assigned_vehicle_count=0` for every lane, while scene snapshots contained 3–12 traffic actors. LC-2 therefore returned `no_observed_slow_lead_vehicle` on every step and the pre-step smoke correctly recorded zero LC-3 applied steps.

## Root cause
`lane_change_diagnostics.py` compared traffic lane references to route lane references using Python object identity (`actor.lane is lane`). MetaDrive exposes equivalent lane wrappers from vehicle objects and navigation's `current_ref_lanes`; these wrappers can be distinct Python objects while representing the same native road-network lane index. The identity comparison silently dropped all traffic actors from lane-local front/rear calculations.

## Fix
- Add `_same_lane(left, right)`, comparing normalized native lane index tuples.
- Use it for topology's assigned-vehicle counts and lane-local neighbor kinematics.
- Preserve exact lane-index distinction; actors from another road/section/lane are not included.
- Add regression tests using distinct lane wrapper instances with equal lane indices, covering current-lane front/rear, adjacent lane counts and rejection of a different lane index.
- Add the tests to the isolated R1.5 CI and make P2 scene smoke trigger on these diagnostics changes.
- Extend the paired smoke receipt with current-lane actor-count distribution, front-presence and measured gap/speed ranges.

No LC-2 threshold, TTC/gap screening, seed, controller gain or model was changed. The prior P2 no-candidate runs remain immutable failures; they are explained by the perception association bug, not retrospectively reclassified as passes.

## Current validation
Fix commits: `1077772` lane-index matching, `566cfbf` regression tests, `76dc67b` R1.5 CI test inclusion, `06578c0` diagnostic coverage, `bef0212` P2 trigger.
Latest head: `bef0212f043a6cdc9f7f6e7976e5db9924f15975`.
P2 run 48065151386 and R1.5 adapter run 48065149784 are in progress. Only after the new P2 artifact shows nonzero lane-assigned actors and measured front/rear gaps can LC-2 eligibility be evaluated. The smoke still requires an actual naturally eligible LC-2 candidate before claiming LC-3 action execution.

R1 v4.2, formal SOTA-R1, reserved domains and release status remain unchanged.
