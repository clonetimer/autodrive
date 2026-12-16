# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-16<br>
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## Predeclared origin predecessor veto · 2026-12-16

On 7212dcc7 push 49782461854, dense 58005 coast entered return at 266 then failed the gap at 269. The same actor had zero rear clearance at 265 and 269, assigned to the verified previous origin segment during 266–268. Replay both P2 triggers. Keep the coast comparison separate and all settings unchanged. Retain the immediately preceding origin across verified lane pair transitions. Block initiation and throttle trimming for missing measurements, overlap, rear gap below 15 m or rear TTC below 4 s on that predecessor. Check transition and applied actions at the segment boundary, actual later returns, progress, jerk and safety in every pair. No promotion or extrapolation to B6.

## Predeclared waiting-phase experiment · 2026-12-16

Compare every left survey 0.45 candidate to a separate matched arm with the same 420-step request. Only while waiting for return with a positive front gap below 15 m as sole rejection, clear hazard shadow and verified rear screens in both lanes, trim positive pedal by at most 0.08, never below zero. Keep all return vetoes, braking, steering, hazard precedence, integrated arms, discovery, deadlines and hold thresholds. Compare live clearance, verified return, collisions, road exits, progress and jerk. Reject mismatches and regressions. No intervention is inconclusive. No promotion. Inspect return_coast_probe.json and audit each archive separately.

## Stage B · NOT PASSED · 2026-12-16

[Draft PR #76](https://github.com/clonetimer/autodrive/pull/76) remains isolated on `feat/studio-r1.5-stage-b-dynamics`. See the [ledger](STAGE_B_EXPERIMENT_LOG.md) for four run and artifact links. [1a90cf2](https://github.com/clonetimer/autodrive/commit/1a90cf20104649439b989539624d0fc1d7438aeb) passed 225 local tests and both Windows/Linux P2 contracts. [Push 49775688334](https://github.com/clonetimer/autodrive/actions/runs/49775688334) and [PR 49775698410](https://github.com/clonetimer/autodrive/actions/runs/49775698410) failed only the P2 integrated physical completion step. Browser packaging skipped.

- SHA-256 verified each archive separately. All four left survey pairs matched per archive on applied reset input, first action and pose. PR 49775698410 dense 58004 had opposite native UUID orders for slots 3/4. Verified the recorded permutation against the seven-value blocks. Reset-only tie normalization is isolated to paired workers. No claim of trajectory determinism or B6.
- Dense 58004 started return at 398 with 22 frames to truncation. Dense 58005 started at 371 with 13 frames to route success at 384. Forecast to 100% was 3.10 s, actual termination after 1.3 s. Dense 58006 held at 256–263 then waited 157 frames without clearance. Ramp 58005 lost its outbound gap at 100.
- Dense 58007 primary 0.45 executed 80–179 (100 actions vs 101 previously), timed out about 2.015 m from target center, recovered at 206. Recovery is excluded. Both 0.55 probes entered at 167 and timed out at 179. Fixed vs limited entry speeds 2.642 vs 1.214 m/s, settling travel 4.149 vs 2.465 m, lateral error magnitudes 0.974 vs 1.164 m. Both preserved eight combined braking vetoes. Successor-only vetoes at 107 vs 92,108,153–155. Preserve guards and reject promotion.

## First actions

1. Read CURRENT_STATUS, STAGE_B_ACCEPTANCE and latest STAGE_B_EXPERIMENT_LOG entries. Audit new archives individually with `python studio/audit_stage_b_replay.py P2.zip`. Never retry unchanged code for a match.
2. Next focus on the longitudinal speed profile before the return window. Check whether earlier speed coordination can create an actual safe gap on 58005/58006. Compare the exact-lane projection to successor vetoes and measured route end. The forecast is offline only and cannot authorize a return. Then investigate steering authority and a separate unified trajectory control comparison.
3. Predeclare each change. Preserve 18 discovery cases, paired 420-step requests, 10 s / 5 s deadlines with completion first, guarded +0.08, five pilot arms, native hold thresholds and only 0.45 integrated. Keep braking, gap, TTC and hazard vetoes. Update the three development records. Finish B before C, then Windows D and release before starting R2.

## Frozen constraints

- Do not modify frozen R1 v4.2 weights or canonical SOTA protocol/seeds.
- Do not access reserved/final evaluation data.
- Keep Stage B exploratory runs isolated and predeclared.
- Do not use route assist or safety supervisor to disguise autonomous lane-change behavior.
- Do not merge PR #76 to main, mark it ready, or publish a Release before all Stage B gates pass.
- Preserve failures; no seed cherry-picking and no threshold relaxation.

## Context discipline

- GitHub repository files and Actions artifacts are the durable project record.
- Load only this handoff, current status, the relevant acceptance gate, the latest run summary and the specific code under investigation.
- Do not reload the full PR diff, all PR comments, all historical logs or all trajectory files by default.
- Keep raw evidence in Actions artifacts; summarize only metrics, failure predicates and provenance here.
- At the end of each focused work unit, update this handoff so a fresh chat can continue without replaying previous conversation.
