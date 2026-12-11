# Stage B — Integrated Control Acceptance Contract

**Status:** NOT PASSED  
**Applies to:** R1.5 isolated MetaDrive 0.4.3 simulation  
**Current implementation PR:** #76

## Evidence levels

Do not conflate:
1. LC-2 advisory recommendation.
2. LC-3 maneuver candidate/intent.
3. Steering action actually applied to MetaDrive.
4. Measured vehicle response and stable lane occupancy.
5. Paired safety, progress and comfort outcome.

Only levels 3–5 establish control execution and its outcome.

## Gate matrix

| Gate | Required evidence | Pass condition | Current disposition |
|---|---|---|---|
| B1 Interface/calibration | Version-pinned action contract; symmetric left/right calibration; finite/range validation; fail-closed fallback | Both steering directions independently verified; invalid input cannot inject action | Contract coverage exists; keep runtime evidence linked |
| B2 Outbound left/right | Applied steering trace, valid connected target lane, measured lane identity/geometry | Each direction has a verified stable target-lane interval of >=8 consecutive frames | Not passed; right outbound remains a blocker |
| B3 Return | Recorded origin lane, return action trace, measured origin-lane occupancy | Each accepted outbound maneuver has a subsequent >=8-frame stable return to its own recorded origin | Not passed |
| B4 Hazard response | Predeclared conflict exposure, intervention trace, same-seed baseline pair | Candidate is exercised; no collision/off-road regression; zero-intervention run is inconclusive | Not passed / exposure must be verified |
| B5 Dynamics and progress | Lateral/heading error, steering variation, comfort proxy, speed/progress, route completion | Predeclared comfort/progress bounds pass without trading away safety | Not passed |
| B6 Repeatability | Multiple predeclared scenes/seeds and paired baseline/candidate receipts | No cherry-picked seed; aggregate and per-seed outcomes satisfy frozen gates | Pending |

## Mandatory invariants

- Baseline and candidate use the same scene, seed and experiment parameters in paired comparisons.
- Exploratory seed namespace and output directories remain isolated from canonical R1/SOTA and reserved evaluation domains.
- Frozen R1 v4.2 weights, source identity and canonical benchmark protocol are immutable.
- Missing or ambiguous lane topology/observations fail closed.
- Road-level connectivity must not be substituted for lane-level successor identity.
- Native MetaDrive collision/off-road outcomes remain authoritative.
- Lane IDs may change at road-segment boundaries; associate maneuver events by verified topology and event order, not naive exact-ID equality.
- A return without a verified preceding outbound completion is not a round trip.
- No hazard action opportunity means “not exercised / inconclusive”, not “safe”.
- Safety screening and comfort/progress acceptance are separate decisions.
- Do not modify thresholds after seeing held-out or formal results.

## Required receipt fields

Every experiment receipt/report must retain:
- commit SHA, workflow run ID, simulator version and model/checkpoint identity;
- request/config hash, scene, seed, episode horizon and paired-arm identity;
- per-frame lane/topology identity, vehicle pose, steering requested/applied, controller state;
- maneuver event sequence and stable-frame counts;
- collisions, off-road frames, minimum front/rear gap and TTC;
- speed/progress/route completion and comfort metrics;
- hazard intervention opportunity count and applied intervention count;
- failure/rejection reason and artifact location.

## Stage B exit decision

Stage B is PASS only when B1–B6 are accepted with real MetaDrive evidence and the integrated audit passes. Unit/contract tests are necessary but insufficient. A single selected seed per direction is exploratory evidence only.
