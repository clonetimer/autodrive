# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-16<br>
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## Predeclared cubic steering comparison · 2026-12-16

Run both P2 triggers once. Same two deterministic directional leads from 18 discovery cases, 420 steps and shared frozen baselines. Compare primary 0.45 to an isolated cubic spatial path from measured heading to tangent at target center over max(6,5.5 times absolute lateral error) metres. Apply four times initial curvature clipped to ±0.35 with calibrated sign on eligible LC3 frames including return. Record per-step owner. Fall back to primary on uncertainty, veto or hazard. Preserve longitudinal policy, guarded +0.08, predecessor checks, five pilot arms, 10/5 s deadlines and native holds. Compare steering opposition, entry speed, settling travel, errors, return, safety, progress and jerk in unified_reference.json and scenes. Zero exposure inconclusive. No promotion.

## R1.5 B · NOT PASSED · 2026-12-16

[Draft PR #76](https://github.com/clonetimer/autodrive/pull/76), branch `feat/studio-r1.5-stage-b-dynamics`. See [ledger](STAGE_B_EXPERIMENT_LOG.md) for all four SHA-256 checked archives. On [c513656](https://github.com/clonetimer/autodrive/commit/c5136562f05c39944407e11b252bef8ba65d2cab), 228 local tests and Windows/Linux P2 contracts passed. [Push](https://github.com/clonetimer/autodrive/actions/runs/49786125867) and [PR](https://github.com/clonetimer/autodrive/actions/runs/49786137063) failed integrated physical completion. No packaging.

- Dense 58005 coast on 7212dcc7 started at 266 with the same rear actor at zero net clearance on the previous origin segment. It aborted at 269. The new veto covered 266–268 in both archives, then exact lane rear screening took over. The coast arm reached route success at 326 without returning. Keep the verified immediate predecessor check.
- Every archive matched all four survey and coast pairs. No stable return or collision/off-road regression vs primary in the coast comparison. Reject promotion. Primary dense 58004 and 58005 still started at 398 and 371 with 22 and 13 subsequent frames. Dense 58006 never cleared and ramp 58005 lost outbound gap at 100. Coast reduced dense 58004 route progress from 0.784 to about 0.762. Dense 58006 jerk direction differed between runs.
- Dense 58007 primary applied steering opposed the signed candidate on 84/100 first-attempt actions, continuously at 100–179, in both archives. At 130–166 mean model +0.243, candidate −0.223, applied +0.033. Timeout 179. Do not treat opposition alone as causal or promote either 0.55 probe.

## First actions

1. Read CURRENT_STATUS, STAGE_B_ACCEPTANCE and latest STAGE_B_EXPERIMENT_LOG entries. Audit each ZIP separately with `python studio/audit_stage_b_replay.py P2.zip`. Check `return_coast_probe.json` against scene digests and per-frame throttle reductions. No unchanged retries.
2. Next predeclare a separate unified reference trajectory comparison for steering authority on both directions. Inspect heading damping, entry speed, distance left to settle, native hold and return. No broad weight sweep. Preserve both negative findings and the predecessor veto.
3. Keep 18 discovery cases, identical 420-step paired requests, 10/5 s deadlines, guarded +0.08, five pilot arms, only 0.45 integrated, all gap, TTC, brake and hazard checks. Update three records after each unit. Complete B before product C, Windows D and release, then R2.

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
