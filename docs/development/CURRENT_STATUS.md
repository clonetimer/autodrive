# AutoDrive — Current Engineering Status

## Phase 9 · Reject pursuit replacement · 2026-12-17

[CI 50001501732](https://github.com/clonetimer/autodrive/actions/runs/50001501732) · [artifact 17092209480](https://github.com/clonetimer/autodrive/actions/runs/50001501732/artifacts/17092209480) · fba2cee845d2134611d44dc641c13b1bd5d61d78 · sha256:fc95f68050a725917c52df9d0f1ef92013d3c5f25c778ab6473d98a9aa4f3db4. 289 local tests, Windows/Ubuntu contracts and paired replay passed. Integrated gate failed. Verified 32 scene digests, paired inputs, pursuit actions and native holds. No recorded collisions or exits.

New dense 58701–03 and ramp 58704–05: cubic → pursuit first successes 3 → 4 of four starts, total stable 5 → 4, returns 1 → 2, timeout 2 → 1. History dense 58502/03, 58601–04, ramp 58510, 58605–08: stable 4 → 1, returns 3 → 0, timeout 8 → 9. Six non-entry timeouts per arm on history. Across all cases cubic 7 no-entry, 3 unsettled, none late. Pursuit 6 no-entry, 4 unsettled, none late. Preserve cubic. Next isolate insufficient travel vs tracking loss before further tuning.

User workflow: run local tests and relevant offline replay before submitting changes to Actions. From repo root use python -m unittest discover -s studio and python docs/development/replay_pursuit_local.py eight.zip seven.zip (corrected phase 8 and phase 7 archives). This run's local replay was added after CI started: 26 episodes, 10824 frames, 2060 pursuit actions, no pedal divergence. Open-loop only. Adapt checks to the next candidate before CI.

## R2.1 phase 9 · predeclared pursuit comparison · 2026-12-17

PR #77. All 11 previous pairs as regressions plus independent exploratory dense 58701–03 (.28,10), ramp 58704–05 (.14,9). Both arms including no starts. Lane tangent pure pursuit ahead max(4 m,1.5 s × speed) vs unchanged cubic. Use existing curvature scale and saturation, only during eligible outbound reference tracking. Preserve fallback, pedal, hazard response, return and deadlines. Audit native entry against event target at transition, path travelled, entry errors and time remaining, consecutive holds, ownership and non-entry vs late vs unsettled timeouts. Not a physical impossibility proof. Previous corrected run 49993253919 dense/ramp 58601–08 cubic: 5 no entry, 1 unsettled. 289 local tests passed.

## Phase 8 · Conditional steering not promoted · 2026-12-17

[Corrected CI 49993253919](https://github.com/clonetimer/autodrive/actions/runs/49993253919) · [artifact 17089083204](https://github.com/clonetimer/autodrive/actions/runs/49993253919/artifacts/17089083204) · c5b9826cacf93b67839f40a15e094de40df01bf8 · sha256:079cbf682ea0bb217f12466588ab38694df5cd7d95b0e4168f345e30393033ab. 285 local tests, Windows/Ubuntu contracts and paired step passed, integrated physical gate failed. Verified 33 scene hashes, matched initial inputs, native holds, pedal isolation, recovery weights and low-speed counts. No recorded collisions or road exits.

New dense 58601–04 and ramp 58605–08: cubic / unconditional / conditional completions 2/3/2, timeouts 6/5/6, returns 1 each. First stable 2 of 6 starts each, two no-start pairs. Equal-seed mean stopped 16.20/16.89/16.77%, progress 71.39/71.82/71.77%, RMS jerk 8.827/9.147/8.685. Only unconditional completed the third attempt in 58602. Regression 58510 gained first completion but 58502 lost retry and 58503 later attempt timed out for both variants. Keep cubic. Next audit residual lateral distance, tracking availability and time at native entry on paired failures before further policy changes.

## Phase 8 correction · 2026-12-17

Discard [run 49987903489](https://github.com/clonetimer/autodrive/actions/runs/49987903489) artifact 17087212923 on 0610f43e5e8795815cdcd4b0cd77bcab307e9f29 for efficacy. Recovery weight used history ending one step early, confirmed by replay. Include the latest unappended observation and test the recorder boundary. Same cases and policy.

## R2.1 phase 8 · predeclared conditional steering · 2026-12-17

PR #77. Dense 58601–04 (.28, 10), ramp 58605–08 (.14, 9) plus separate regression 58502/58503/58510. All 33 runs including negatives. Cubic vs unconditional steering-only vs conditional. Require 0.5 s of nondecreasing speed with no negative pedal or hazard override within one outbound target, then scale shortening by min(1,speed/0.5). No timing veto or pedal changes. Compare first starts, retries, returns, progress, stopped time, jerk, incidents and actual intervention. Historical first steering difference 58502 at 150 and 58510 at 183, both near standstill. 284 local tests passed.

## R2.1 phase 7 · Do not promote global steering shortening · 2026-12-17

[CI 49981671274](https://github.com/clonetimer/autodrive/actions/runs/49981671274) · [artifact 17085220669](https://github.com/clonetimer/autodrive/actions/runs/49981671274/artifacts/17085220669) · 5ca361cc7cc40194bfc0f1e2cba2b14d7993a854 · sha256:c440b9e8938b14421ba815d2eb198da8f03d0abcabcfc337b28739f35b40e9f5. 278 local tests, Windows/Ubuntu contracts and paired replay passed. Integrated gate failed. Verified ZIP, 30 scene digests, paired inputs, native holds, pedal isolation and low-speed counts. Zero recorded collisions or exits.

New dense 58501–08, ramp 58509–12. Two no-start pairs (58501/06). Cubic → steering-only first stable 5/10 → 6/10, retry stable 2 → 1, subsequent stable 3 each. Total completions 10 each, deliberate returns 4 each, timeouts 4 each. Gained first round trip 58510, lost retry round trip 58502, 58503 subsequent incomplete → timeout. Equal-seed means stopped fraction 5.96 → 7.51%, progress .85541 → .85598, RMS jerk 8.186 → 8.301. Outbound low-speed frames 166 → 243, at ceiling 114 → 168, longest continuous ceiling 28 → 25 frames.

Historical dense 58007/58451/58452: stable 1 → 3, returns 1 → 2, zero first successes in both. Keep baseline. Next compare first divergence, braking and traffic effects on 58510 vs 58502/58503. Evaluate conditional intervention on fresh seeds only after predeclaring it. No gate changes.

## R2.1 phase 7 · predeclared steering replication · 2026-12-17

PR #77. Preserve the phase 6 steering-only and cubic implementations unchanged. All 12 new exploratory pairs (dense 58501–58508 at .28, 10 m/s and ramp 58509–58512 at .14, 9 m/s) plus separate historical regression dense 58007/58451/58452. Run both arms for every seed, 420 steps requested. Report first attempt, retries after cancellation or timeout, subsequent changes, incomplete and no-start episodes separately. Check native holds, pedal isolation, same initial inputs, lost completions, incidents, progress, comfort, low-speed ceiling runs. No changes to safety screens or integrated acceptance. 278 local tests passed.

## R2.1 phase 6 · Retain steering-only for validation · 2026-12-17

[CI 49965871148](https://github.com/clonetimer/autodrive/actions/runs/49965871148) · [artifact 17076463797](https://github.com/clonetimer/autodrive/actions/runs/49965871148/artifacts/17076463797) · 82d9a29b41ae991e2dd258b8b5a32159a98db031 · sha256:202357a0e3e42179145dbba03005360883b287b5293317a8269a36f94669aa24. 274 local tests. Windows/Ubuntu contracts and exploratory paired step passed. Integrated gate failed. Verified 16 dense_progress traces of 420 frames, hashes, resets, action isolation, native holds, measured dynamics and low-speed classifications. No collisions or road exits. Stable/return/timeout totals: cubic 2/1/4, steering-only 4/2/3, support-only and joint both 1/0/5.

58007 steering-only retained retry and return 363/391 but stopped fraction rose 8.35% → 27.45%, progress fell .7463 → .6624. Both pedal variants lost retry. 58451 steering-only stable 333 and 401, deliberate return 361, second return pending. First attempt still timed out. 58452 no completion. 58232 all stable 102. Cubic ceiling 193/250 low-speed outbound frames, steering 237/303. Retain cubic default. Next independently replicate steering-only vs cubic on additional exploratory leads, separate first attempt and retries and assess low-speed costs. No promotion from four selected cases.

## R2.1 phase 6 · predeclared low-speed 2×2 · 2026-12-17

PR #77. Retain Stage B gate and replace the optional extended sweep in this run with dense 58007, 58451, 58452 and contrasting 58232. Four 420-step arms per seed: unchanged cubic, steering shortening only, support reduction only and joint. Preserve immediate braking, +0.08 support cap, all screens and first selection. No timing veto. Compare completion, return, stopped time, progress, jerk and incidents. Attribute each outbound pre-action speed below 0.5 m/s to the ensuing applied command and measure speed differences over observed time. Not a causal acceleration estimate. Previous run 49956790500 cubic 193/250 low-speed samples at ceiling in the three difficult seeds. 274 local tests passed.

## R2.1 phase 5 · Reject joint shortening and support reduction · 2026-12-17

[CI 49956790500](https://github.com/clonetimer/autodrive/actions/runs/49956790500) · [artifact 17075370220](https://github.com/clonetimer/autodrive/actions/runs/49956790500/artifacts/17075370220) · c362374a208bd1007545ed02607979706c27b734 · sha256:b7768085114d8a59742fcd463b658b1d346685197d0f5e2cabceb366ec03af20. 270 local tests, Windows/Ubuntu contracts and paired step passed. Integrated completion failed. Verified ZIP, scene hashes, paired inputs, native holds, dynamics and per-step coordination limits. 18 references, nine paired coordinate trials of 420 frames each. Cubic → coordinate: stable 7 → 6, deliberate returns 3 → 2, timeouts 4 → 5, one cancellation and one incomplete each. No recorded road exits or collisions in these pairs.

- Dense 58007 lost retry. Progress 0.7463 → 0.6601, stopped fraction 8.35% → 29.83%, RMS jerk 12.795 → 10.257. Dense 58232 stable at 102 in both, progress 0.8229 → 0.9520, jerk 11.442 → 7.578. Only one support change here, no shortening.
- Dense 58451 timed out twice in each arm. Dense 58452 timeout then incomplete in both. In 58452 all 93 planning frames shortened, 91 below 0.5 m/s and no pedal changes. Next isolate steering-only and support-only on identical pairs, distinguish braking vetoes from positive support saturation, avoid attributing joint effects to either module. Preserve all gates, frozen comparator and negatives.

## R2.1 phase 5 · predeclared outbound coordination · 2026-12-17

PR #77. All previous cases plus dense 58451/58452 (.28, 10), ramp 58453 (.14, 10), intersection 58454 (.08, 9). Run coordinate only where shadow selects at least one outbound maneuver. No timing veto in coordinate. Before native target entry, shorten eligible cubic length toward speed × remaining time after eight-frame reserve, floor 6 m and three times offset. Limit only added support to model floor or positive speed error × .04 within original support. Retain immediate braking, frozen controls, steering and pedal bounds, deadlines, return and hazard handling. Compare first selections, stable holds, return, stopped fraction, progress, comfort and incidents. 270 local tests passed.

## R2.1 phase 4 · No single veto promoted · 2026-12-17

[CI 49949644569](https://github.com/clonetimer/autodrive/actions/runs/49949644569) · [artifact 17069909033](https://github.com/clonetimer/autodrive/actions/runs/49949644569/artifacts/17069909033) · 60783552969facd2a245cafb2aa3c61ee29b4a28 · sha256:e99fb3c0542c888c0ee5cbdc01599743bcbe262abd74ec1d311ae582ce6bd939. Windows/Ubuntu contracts and paired step passed, integrated completion failed. Verified all 19 scene hashes, reset matches, native holds, dynamics and successor identity. 14 cubic references + 5 triggered reruns. No collisions or road exits recorded. Four additional scenarios produced no starts. Rear and dual deficit lack closed-loop intervention coverage.

- Dense 58007 cubic stable 368, deliberate return 398 after initial timeout. Target, successor and centerline alone each lost this round trip with two timeouts (6, 19 and 5 deferrals respectively). Crossing alone deferred 7 frames, no retry. Matched 415 frames progress 0.7436 → 0.9525, jerk RMS 12.872 → 9.065. No completion credit.
- Dense 58232 target only stable 111 vs 102, return pending. Matched 381 frames progress 0.6873 → 0.9609, jerk RMS 11.732 → 3.575.
- Next separate opportunity generation from execution. Audit causal approach speed, available travel and low-speed occupancy after launch. Seek independent exploratory rear and crossing opportunities before intervention. Keep existing guards, cubic comparator and reserved-data boundary.

## R2.1 phase 4 · predeclared single-source ablation · 2026-12-17

PR #77. All ten previous exploratory scenarios plus dense 58341/58342 (.36, 9 m/s), ramp 58343 (.18, 9), bottleneck 58344 (.20, 9). Unchanged cubic with shadow predictions, 420 steps. Run a separate closed loop for each source triggered in shadow: exact target front/rear, projected successor, centerline successor, crossing, dual deficit. Keep inactive cases explicitly, never count them as trials. Require same reset vector, pose, first action and initial trigger step. Centerline uses residual target length plus unique verified successor station minus half lengths and local tangent speeds. Require same vehicle ID and successor assignment on the previous tick. No intervention on ongoing/return maneuvers. Check starts, native holds, lost completions, returns, incidents, progress and jerk. 266 local tests including synthetic rear and crossing cases. No change to frozen controls or reserved data.

## R2.1 phase 3 · Reject combined window veto · 2026-12-16

[CI 49882413366](https://github.com/clonetimer/autodrive/actions/runs/49882413366) · [artifact 17043070370](https://github.com/clonetimer/autodrive/actions/runs/49882413366/artifacts/17043070370) · e593b43a431bf66e8d90d618e07e35242154bbd4 · sha256:011fd4c8700eb6dc55889bb51d0af1e297c066da39654a20984befcba8e7616a. 261 local tests. Windows/Ubuntu contracts and paired step passed. Integrated completion failed. Verified ZIP, 20 scene hashes, all resets, first actions, poses, transitions, eight-frame holds, gap/TTC projections and metrics. Ten paired cases as listed below. Cubic → window: outbound 7 → 6, deliberate returns 3 → 2, timeouts 1 → 2, outbound cancellations 1 each. No recorded collisions or road exits. Eight pairs unchanged.

- Dense 58007, 420 frames. 19 deferred frames (17 successor alone and 2 with target front). Both starts 85 and 285 still lead-limited, timed out 185 and 385. Recovery 218 and 418 excluded. Lost cubic 368/398 round trip. Route delta 0.7463 → 0.6673, jerk RMS 12.795 → 10.454, stopped 8.35% → 21.48%.
- Dense 58232. Five front-only deferrals, stable 102 → 111. Timing terminated at 381 with return pending. On matched first 381 frames progress 0.6873 → 0.9609, jerk RMS 11.732 → 3.575 and stopped 16.58% → 1.32%. Single exploratory result. No rear or crossing veto in these runs.
- Keep cubic comparator. Next isolate exact-lane front/rear vs successor projection with identical pairs. Validate successor along-route distance and actor continuity before using it as a veto. Separate projection errors from changed traffic after deferral. Add independent rear and crossing triggers. No tuning on 58007/58232. No promotion or gate changes.

## R2.1 phase 3 · predeclared target window comparison · 2026-12-16

Isolated timing arm only. Forecast time to existing gap or TTC limits for target front/rear and unambiguous projected successor. For approaching same-lane front actors estimate shared boundary arrival from lateral motion within the existing front TTC horizon. Constant relative speed and locally parallel lanes are approximations. Missing projection gives no positive evidence. Veto dual deficit or projected violation within the cubic travel plus hold estimate (deadline when constrained). No lead-only veto, no new actuation on return or during approach. Historical 58007 step 272 flags potential false deferral. Compare all six prior pairs with unchanged cubic plus dense 58231/58232 (.32, 10), ramp 58233 (.14, 9), bottleneck 58234 (.17, 9). Keep all attempts and negatives. Check matched resets, effective triggers, missed opportunities, native holds, returns, safety, progress and jerk. No reserved data. 261 local tests passed.

## R2.1 phase 2 · Reject lead-only timing veto · 2026-12-16

[CI 49868251956](https://github.com/clonetimer/autodrive/actions/runs/49868251956) · [ZIP 17034692985](https://github.com/clonetimer/autodrive/actions/runs/49868251956/artifacts/17034692985) · 64d90e82c3e8f727fa8c8df27d0d5f11fb5112ea · sha256:ef2a38214eb9cd0b2da9362771af15020f15bae4d6af56b163e8e1cfa32c7f95. 254 local tests, Windows/Ubuntu contracts and paired step passed. Integrated completion failed. Verified ZIP and 12 scene hashes, reset vectors, initial poses/actions, transition summaries, native eight-frame holds and measured dynamics. Six pairs, no recorded collisions or road exits. Stable outbound completions 4 → 3, deliberate returns 2 → 1, timeouts 1 → 1. No promotion.

- dense_progress 58007: veto 79–97 and 299–338 (59 frames, two episodes). Same-target reselections 98 and 339 with lead-space margins +0.763 and +0.329 m, target gap failed 117 and 340. Sustained deficit at 114. Selection 158 had +16.805 m but timed out 258, recovery 295. Lost cubic stable 368 and deliberate return 398. Progress 0.7463 → 0.7964, RMS jerk 12.795 → 9.373 m/s³, stopped fraction 8.35% → 25.06%.
- Five unchanged pairs. Dense 58006 stable 241, no return. Dense 58121 cancelled 248. Dense 58122 no attempt, both terminated 330 of 420 requested. Ramp 58123 stable 113 and 411, return 152, second return pending. Intersection 58124 no attempt. None of the four additional seeds exercised the veto.
- Next audit target-lane front/rear gap trends and TTC through the maneuver, identify additional exploratory trigger cases independently of outcome. Retain low-speed successes, losses and no-attempt rows. Do not tune a margin from 58007 or change safety screens.

## R2.1 timing phase 2 · predeclared comparison · 2026-12-16

PR #77. Compare isolated cubic with a fresh LC-2 selection veto for lead_limited or dual deficit. Recheck every new proposal, never cancel ongoing control or alter return handling. Log 0.5 s consecutive dual deficits during approach only. Preserve all gates. Six paired 420-step requests, lineage 101. Dense 58006 and 58007 for regression, dense 58121 and 58122, ramp 58123 and intersection 58124 for exploratory expansion at existing discovery densities/speeds. Keep all negatives. Verify reset, first action, initial pose, completions, cancellations, timeout, same-target reselection, loss of opportunity, safety, progress and jerk. No promotion for abstention or unmatched pairs.

## R2.1 · Feasibility shadow verified, no actuation · 2026-12-16

[CI 49839167670](https://github.com/clonetimer/autodrive/actions/runs/49839167670) · [artifact 17022500904](https://github.com/clonetimer/autodrive/actions/runs/49839167670/artifacts/17022500904) · 58d25e89da693cc6dd47de49e439f2d9d4750b0f · sha256:0bf4edb8e00374c1bf8ca82c367131f726750fd2defa5c63db52114ef800463d. 248 local tests, Windows/Ubuntu contracts and paired simulation passed their steps. Integrated physical completion failed, packaging skipped. Verified ZIP, four paired scene digests, native holds, measured dynamics and shadow report replay. No controller changes.

- dense_progress 58007 cubic: selection 79 constant-speed travel 71.83 m, lead space 17.81 m, reference 19.01 m. Dual shortfall 89 vs timeout 179. Both estimates covered retry 272, stable 368 and deliberate return 398. Zero-release arm selection 259 cancelled 262, selection 265 flagged defer (13.81/17.28 vs 18.28 m), timed out 365. Eight materially altered pedal samples vs twelve raw flags.
- dense_progress 58006 stable 241 despite 4.27 m constant speed vs 18.19 m reference at selection. Lead space 23.63 m. No return clearance.
- Extended offline audit on all 17 non-baseline directional-paired records (dense_progress 58004/58005/58006/58007 and ramp_merge 58005). Use r2_feasibility.audit with recorded duration, dt and per-frame transitions stamped with frame step. 21 selections: stable 11, timeout 6, cancelled 4. Selection defer 1 timeout, no stable attempts. Remaining five timeouts lead-limited at selection, dual shortfall at step 89 or 90. All six timeouts reuse one scene/seed. No generalization or improvement claim.

Next predeclare independent exploratory scene coverage before intervention. Evaluate lead-limited selection and sustained deficit separately, include successful low-speed starts, count lost opportunities and preserve all guards. Do not turn a post-selection shortfall into automatic abort.

## R2.1 · Longitudinal feasibility shadow · 2026-12-16

PR #77. Offline causal analysis only. Reserve the eight-frame hold from remaining time. Compare existing cubic reference length against constant-speed travel and lead space at unchanged lead speed with the existing gap reserve. Neither is a physical bound. Suggest deferral only at selection with both deficits, report one-sided disagreement, missing evidence and later shortfalls separately. Never command an abort or change existing guards. Report cancelled selections and count effective pedal changes separately from float32 rounding. No parameter fitting or reserved data. 248 local tests passed. Compare paired CI output with 49829875890 and 49824010807. Repeated seeds do not establish generalization.

## R2.1 · Reject zero release as replacement · 2026-12-16

[CI 49829875890](https://github.com/clonetimer/autodrive/actions/runs/49829875890) · [ZIP 17017940755](https://github.com/clonetimer/autodrive/actions/runs/49829875890/artifacts/17017940755) · c7a10f5ecdf8c135e9a51d74b22e2e0e53aa1135 · sha256:0ebcddea1c3835a9f2f9ea4cd67179ceee924680c354fa44af6ea0535c1d1a73. Windows and Ubuntu contracts passed. Paired replay ran, integrated physical completion failed, package skipped. Verified archive and four scene hashes, native eight-frame holds, veto passthrough before hazard, neutral and positive commands, recomputed dynamics.

- dense_progress 58006. Both 420 frames stable at 241, 179 pending, no return clearance. Progress 0.61527, jerk RMS 9.724 m/s³, unchanged.
- dense_progress 58007. Cubic 420 frames timeout 179, recovery 214, stable 368 and deliberate return 398. Probe 420 frames timeout 179, recovery 214, selection 259 cancelled at 262 (target_gap_screen_failed, reported as incomplete by r2_attempts), selection 265 timeout 365 and recovery 400. No deliberate return. Progress 0.74632 → 0.66870, stopped fraction 8.35% → 16.47%, jerk RMS 12.795 → 12.171 m/s³. Zero collisions or exits for all four traces. Four assisted releases at 93/108/153/269. Twelve limited flags include four float32 near-equalities at +0.08.
- Of 60 frames below 0.5 m/s across both timed-out windows, 55 had support clearance, 49 already commanded at least +0.07999. Approximate distance from sampled speed × 0.1 s was 9.75 and 10.69 m vs cubic 11.87 and 23.00 m. These are path length estimates, not route progress.

Keep cubic as comparator. Next audit longitudinal feasibility at selection and during approach using only causal inputs, count deferred opportunities and cancellations separately. Do not tune a threshold from these two leads or count abstention as completion. Fix incomplete cancellation labeling and near-equality counts in the next instrumentation unit. Keep all gates and frozen comparisons.

## R2.1 · Zero release comparison · 2026-12-16

Predeclared r2_reentry_v2 replaces the rejected experimental ramp only. Compare unchanged cubic on both frozen directional leads, identical requests, gates and reset checks. On eligible support after negative applied pedal release to zero, then increase positive support by 0.4/s (0.04 per 100 ms, two steps to +0.08), retaining raw model floor. Vetoes bypass this path and hazard response remains downstream. No changes to integrated control. Compare attempts, native holds, clearance, safety, route delta, stopped fraction and measured RMS jerk with both cubic and previous run 49824010807. 243 local tests passed.

## R2.1 · REJECT fixed support ramp · 2026-12-16

[Run 49824010807](https://github.com/clonetimer/autodrive/actions/runs/49824010807) · [artifact 17015825936](https://github.com/clonetimer/autodrive/actions/runs/49824010807/artifacts/17015825936) · 752ee093bb5bcd08cb3dbcf0dc51e0ec8a5d881b · SHA256 b4f5d69c5f589683e54082a6e7de64dc271abedb064cadd424291a227d189a1a. Windows/Linux contracts passed. Paired replay ran, integrated physical completion failed, browser skipped. ZIP, four scene digests, measured dynamics, applied re-entry bounds and native eight-frame holds checked.

- dense_progress 58006, 420 steps each. No limiting. Both stable 241, 179 pending without return, progress 0.61527 and RMS jerk 9.724 m/s³.
- dense_progress 58007, 420 steps each. Cubic timeout 179, recovery 214, retry stable 368, return 398. Ramp limited 12 steps, timeouts 179/368 and recoveries 220/401. No valid return. RMS jerk 12.795 → 8.487 m/s³ but progress 0.74632 → 0.66632 and stopped fraction 8.35% → 21.00%. Last 100 frames through step 368 below 0.5 m/s increased 0 → 30. No collisions or road exits in these four traces.

Keep cubic as experimental comparator. Do not promote fixed ramp. Next isolate the cost of extending negative pedal after clearance. Compare an immediate release to zero followed by bounded positive support only when original guards allow assistance. Keep all vetoes, immediate braking, same pairs, timeouts, progress, comfort and return checks. Left clearance remains unresolved. Earlier experiment plan below is historical.

## R2.1 · Guarded support re-entry experiment · 2026-12-16

PR #77. Compare unchanged cubic against r2_reentry.json on the same selected directions and frozen baseline. Limit only additional support to previous applied pedal + 1.0/s × dt, never below raw model, before hazard processing. Preserve vetoes and +0.08 ceiling. Compare first attempt, recovery, retry, eight-frame holds, return clearance, route progress, measured RMS jerk, collisions and road exits. Keep exploratory, no promotion on missing pairs or safety regression.

240 local tests passed. One-step checks on both archived ec9f13b runs 49798675163 and 49798687656 (artifact links in ledger) changed dense 58007 steps 93/108/150/282 only, preserved 106 braking, no changes on dense 58006. No closed-loop inference. Next inspect PR CI and both scene hashes before interpreting dynamics.

## 2026-12-16 · R2 development start

R1.5 development frozen at b69813d6d3a20596734d0a73fc9a618adafeb514 as an unsuccessful experimental baseline. Stage B failed, C/D remain unaccepted. No stable release or merge. The earlier sequencing below is historical. R2 offline development proceeds separately with all acceptance constraints intact.

After audit_stage_b_replay.py, run `python studio/r2_attempts.py P2.zip` separately on runs 49798675163 and 49798687656 (ec9f13b, artifact links in STAGE_B_EXPERIMENT_LOG.md). Both report dense 58006 probe stable at 241 without return clearance and dense 58007 probe timeout 179, recovery 214, retry stable 368 and deliberate return 398. Four unit tests passed. These are archived replays, not new driving trials.

Next R2 experiment — compare guarded support re-entry against unchanged cubic tracking on both directions. Preserve immediate braking, frozen seeds, deadlines and safety gates. Report every attempt, progress, jerk, native holds and return clearance. Do not promote a retry to first-attempt success.

**2026-12-16 · Stage B integrated control acceptance · NOT PASSED**

[PR #76](https://github.com/clonetimer/autodrive/pull/76) stays Draft on `feat/studio-r1.5-stage-b-dynamics`, based on the isolated PR #75 branch. R1.4 landed via PR #73 at `05aa51bd55e73f3b153e3936a781d1488c2630d1`. Issue #74 tracks R1.5. The [acceptance contract](STAGE_B_ACCEPTANCE.md) and [experiment ledger](STAGE_B_EXPERIMENT_LOG.md) define the gates and retain earlier failures.

## R1.5 B · NOT PASSED · 2026-12-16

[Draft PR #76](https://github.com/clonetimer/autodrive/pull/76) on `feat/studio-r1.5-stage-b-dynamics`. [ec9f13b](https://github.com/clonetimer/autodrive/commit/ec9f13befefceb9216d73df68cc60a777e7382c4) passed 230 local tests and Windows/Linux P2 contracts. [Push 49798675163](https://github.com/clonetimer/autodrive/actions/runs/49798675163) and [PR 49798687656](https://github.com/clonetimer/autodrive/actions/runs/49798687656) failed integrated physical completion. Browser packaging skipped. Both [ledger](STAGE_B_EXPERIMENT_LOG.md) ZIP digests verified separately. Replayed each steering action, checked cubic endpoint and tangent, same reset/first action/pose, pedal before hazard, scene hashes and native eight-frame holds.

- Separate unified_reference.json, dense 58006 left: stable at 241 vs primary 263. No return clearance in 179 pending frames. Longitudinal RMS jerk 9.724 vs 8.690 m/s³.
- Dense 58007 right first attempt 80–179: opposed signed LC3 on 9 vs 84 of 100 actions. Five on fallback (88–92), four on curvature countersteer (175–178). Native entry at 163 at 0.777 m/s with 2.896 m of travel left. Timed out with lateral −0.988 m and heading −0.264 rad. Recovery at 214 excluded.
- Second attempt 273–368: entry 334 at 1.757 m/s with 11.178 m to settle. Verified target 361–368, return selected 369, linked continuation 389, stable origin 391–398. Both runs use the same lead. No B6 or integrated credit. No collision or off-road in either selected direction, but right progress delta 0.7463 vs 0.9526, longitudinal RMS jerk 12.795 vs 3.761 m/s³ and peak lateral acceleration proxy 4.004 vs 1.648 m/s². Reject promotion.

## Predeclared cubic steering comparison · 2026-12-16

Run both P2 triggers once. Same two deterministic directional leads from 18 discovery cases, 420 steps and shared frozen baselines. Compare primary 0.45 to an isolated cubic spatial path from measured heading to tangent at target center over max(6,5.5 times absolute lateral error) metres. Apply four times initial curvature clipped to ±0.35 with calibrated sign on eligible LC3 frames including return. Record per-step owner. Fall back to primary on uncertainty, veto or hazard. Preserve longitudinal policy, guarded +0.08, predecessor checks, five pilot arms, 10/5 s deadlines and native holds. Compare steering opposition, entry speed, settling travel, errors, return, safety, progress and jerk in unified_reference.json and scenes. Zero exposure inconclusive. No promotion.

## R1.5 B · NOT PASSED · 2026-12-16

[Draft PR #76](https://github.com/clonetimer/autodrive/pull/76), branch `feat/studio-r1.5-stage-b-dynamics`. See [ledger](STAGE_B_EXPERIMENT_LOG.md) for all four SHA-256 checked archives. On [c513656](https://github.com/clonetimer/autodrive/commit/c5136562f05c39944407e11b252bef8ba65d2cab), 228 local tests and Windows/Linux P2 contracts passed. [Push](https://github.com/clonetimer/autodrive/actions/runs/49786125867) and [PR](https://github.com/clonetimer/autodrive/actions/runs/49786137063) failed integrated physical completion. No packaging.

- Dense 58005 coast on 7212dcc7 started at 266 with the same rear actor at zero net clearance on the previous origin segment. It aborted at 269. The new veto covered 266–268 in both archives, then exact lane rear screening took over. The coast arm reached route success at 326 without returning. Keep the verified immediate predecessor check.
- Every archive matched all four survey and coast pairs. No stable return or collision/off-road regression vs primary in the coast comparison. Reject promotion. Primary dense 58004 and 58005 still started at 398 and 371 with 22 and 13 subsequent frames. Dense 58006 never cleared and ramp 58005 lost outbound gap at 100. Coast reduced dense 58004 route progress from 0.784 to about 0.762. Dense 58006 jerk direction differed between runs.
- Dense 58007 primary applied steering opposed the signed candidate on 84/100 first-attempt actions, continuously at 100–179, in both archives. At 130–166 mean model +0.243, candidate −0.223, applied +0.033. Timeout 179. Do not treat opposition alone as causal or promote either 0.55 probe.

## Predeclared origin predecessor veto · 2026-12-16

On 7212dcc7 push 49782461854, dense 58005 coast entered return at 266 then failed the gap at 269. The same actor had zero rear clearance at 265 and 269, assigned to the verified previous origin segment during 266–268. Replay both P2 triggers. Keep the coast comparison separate and all settings unchanged. Retain the immediately preceding origin across verified lane pair transitions. Block initiation and throttle trimming for missing measurements, overlap, rear gap below 15 m or rear TTC below 4 s on that predecessor. Check transition and applied actions at the segment boundary, actual later returns, progress, jerk and safety in every pair. No promotion or extrapolation to B6.

## Predeclared waiting-phase experiment · 2026-12-16

Compare every left survey 0.45 candidate to a separate matched arm with the same 420-step request. Only while waiting for return with a positive front gap below 15 m as sole rejection, clear hazard shadow and verified rear screens in both lanes, trim positive pedal by at most 0.08, never below zero. Keep all return vetoes, braking, steering, hazard precedence, integrated arms, discovery, deadlines and hold thresholds. Compare live clearance, verified return, collisions, road exits, progress and jerk. Reject mismatches and regressions. No intervention is inconclusive. No promotion. Inspect return_coast_probe.json and audit each archive separately.

## Stage B · NOT PASSED · 2026-12-16

[Draft PR #76](https://github.com/clonetimer/autodrive/pull/76) remains isolated on `feat/studio-r1.5-stage-b-dynamics`. See the [ledger](STAGE_B_EXPERIMENT_LOG.md) for four run and artifact links. [1a90cf2](https://github.com/clonetimer/autodrive/commit/1a90cf20104649439b989539624d0fc1d7438aeb) passed 225 local tests and both Windows/Linux P2 contracts. [Push 49775688334](https://github.com/clonetimer/autodrive/actions/runs/49775688334) and [PR 49775698410](https://github.com/clonetimer/autodrive/actions/runs/49775698410) failed only the P2 integrated physical completion step. Browser packaging skipped.

- SHA-256 verified each archive separately. All four left survey pairs matched per archive on applied reset input, first action and pose. PR 49775698410 dense 58004 had opposite native UUID orders for slots 3/4. Verified the recorded permutation against the seven-value blocks. Reset-only tie normalization is isolated to paired workers. No claim of trajectory determinism or B6.
- Dense 58004 started return at 398 with 22 frames to truncation. Dense 58005 started at 371 with 13 frames to route success at 384. Forecast to 100% was 3.10 s, actual termination after 1.3 s. Dense 58006 held at 256–263 then waited 157 frames without clearance. Ramp 58005 lost its outbound gap at 100.
- Dense 58007 primary 0.45 executed 80–179 (100 actions vs 101 previously), timed out about 2.015 m from target center, recovered at 206. Recovery is excluded. Both 0.55 probes entered at 167 and timed out at 179. Fixed vs limited entry speeds 2.642 vs 1.214 m/s, settling travel 4.149 vs 2.465 m, lateral error magnitudes 0.974 vs 1.164 m. Both preserved eight combined braking vetoes. Successor-only vetoes at 107 vs 92,108,153–155. Preserve guards and reject promotion.

## 2026-12-16 · Deadline correction and shadow return forecast

Keep 6ab070b push 49774896130 and PR 49774909246 as independent reset evidence. Predeclare a separate test with identical reset ordering and unchanged arms, guards and thresholds. After checking completion, expire at the first frame reaching the 10 s / 5 s deadline (100 / 50 updates at 0.1 s), including floating point roundoff. No extra command. Predict remaining time to 100% from the past second of progress, capped by 420 steps. Intersect the projected exact-lane gap and TTC intervals with this budget. A full five-second margin is diagnostic only. Clipped overlaps are unknown. Never override successor vetoes or count timeout recovery. Audit each ZIP separately. Local P2 suites passed 225 tests.

## 2026-12-16 · Predeclared paired reset experiment

Stage B remains open. Run both P2 triggers once. Only isolated paired workers opt into ordering exactly equidistant reset neighbors by their seven encoded values. Preserve native input, UUID order, boundary peers and applied slot indices. Compare all 62 applied values, first action and pose within each archive. Require all four survey pairs including dense 58004 on both runs. No general determinism claim. No changes after reset, to frozen sources, or to acceptance criteria. Keep 18 discovery cases, 420 steps, 10/5 s deadlines, primary 0.45, guarded +0.08 and all five pilot arms. Inspect return timing next, then velocity and steering. Finish B, C and Windows D before starting R2.

## Historical reset equality before tie normalization

On af19865, [push 49059323033](https://github.com/clonetimer/autodrive/actions/runs/49059323033) matched 3/4 survey pairs and [PR 49059330107](https://github.com/clonetimer/autodrive/actions/runs/49059330107) matched 4/4. Only dense 58004 differed. The offline checker reproduced every pairing decision from the archived inputs, first actions and poses. Both right probes entered at 167 and timed out at 180 with 9 vs 13 preserved brakes and 4.59 vs 2.79 m of settling travel. Both integrated gates failed. Local tests reported 229 executions including calibration and sign checks. Native initialization remains variable.

## Reset and brake attribution audit

Run `python studio/audit_stage_b_replay.py P2.zip` on a single P2 live archive. The output retains each original 62-value input, first action and pose for deterministic offline comparisons. Reject unequal inputs even when actions and poses coincide. The simulator still assigns actor IDs independently. Never mix arms from different runs.

Verified [48925802796](https://github.com/clonetimer/autodrive/actions/runs/48925802796), [48925808532](https://github.com/clonetimer/autodrive/actions/runs/48925808532) and [48927788243](https://github.com/clonetimer/autodrive/actions/runs/48927788243) separately. Dense 58004 matched only in the last archive. All other left pairs matched. The first right attempt (actions 80–180) in all three had eight braking vetoes with closing actors on both the occupied lane and its successor. The fixed 0.55 arm had one successor-only veto at 107. The limited arm had five at 92, 108 and 153–155. In 48925802796 the latter three measured about 61.96 m clearance at 0.0011–0.0184 m/s projected closing speed. The separate retry at 273–279 had one combined veto. Attribution alone cannot predict a different closed loop. Preserve the existing guards.

## Reset pairing diagnostic

[2a287f4](https://github.com/clonetimer/autodrive/commit/2a287f4d9a0c36a58bc63e7642fd1f177f08b65c) passively copied the state returned by reset and the snapshot neighbor order in the exploratory worker. [Push 48925802796](https://github.com/clonetimer/autodrive/actions/runs/48925802796) and [PR 48925808532](https://github.com/clonetimer/autodrive/actions/runs/48925808532) failed the left survey pairing check and integrated physical completion. Windows and Linux contracts and [calibration](https://github.com/clonetimer/autodrive/actions/runs/48925808540) passed. Local P2 commands ran 216 tests across 14 suites including imports, plus 11 calibration and sign checks. The two archive SHA-256 digests were `f3501314da84db27a262ba34456d5ff367b30df3420dff8f3f3ac8038ac77345` and `a7774b59702f78f503f201c11812864036f399e0e0c3791b0a5cd209554b4b57`.

**dense_progress/58004.** Frozen `build_state` sorts active neighbors by squared distance and then ID. The actors at (80, 0) and (80, 7) both had squared distance 5637.25 m². They occupied slots 3 and 4 in opposite orders within each baseline/candidate pair. The ego and route prefix and the multiset of all six neighbor blocks matched. Only positions 36 and 43 of the 62-value vector (one-based) changed, exchanging −0.175 and +0.175. The first action was unmodified in both arms.

| Reset slots 3, 4 by world y (m) | First model pedal | First speed (m/s) | Observed in |
|---|---:|---:|---|
| 0, 7 | 0.722230 | 0.212337 | Push baseline and PR candidate |
| 7, 0 | 0.704142 | 0.207019 | Push candidate and PR baseline |

Both 58004 pairs are invalid. The first-action difference follows the tied neighbor order even when the arm assignment reverses. Do not reorder observations, discard failures or pair across workflow runs. The earlier matched 58004 result remains scoped to PR run 48923605369.

**Other outcomes.** Both runs reproduced the original 0.45 gate failures, all three other left survey decisions and the first right maneuver results below. The limited right episode progressed 0.87949 / 0.88398 with RMS longitudinal jerk 7.53 / 7.10 m/s³ on push / PR. Neither variant completed a right outbound maneuver. The hazard reference alone passed comfort/progress in these two runs. No new seed coverage from repetition. B2 right, B3, B5 and B6 remain open. B4 exposure remains limited to one pilot.

## Approach opposition and left return opportunities

[44f77a0](https://github.com/clonetimer/autodrive/commit/44f77a0edce99a1be575a97384d9125a311df866) retains the 0.45 integrated arm, then compares fixed 0.55 against a separate approach-only limit. [Push 48923601461](https://github.com/clonetimer/autodrive/actions/runs/48923601461) and [PR 48923605369](https://github.com/clonetimer/autodrive/actions/runs/48923605369) both failed integrated completion. The push also failed the left survey pairing check. Contracts and [adapter calibration](https://github.com/clonetimer/autodrive/actions/runs/48923605347) passed. Verified both archive digests, all 18 discovery combinations, request and scene hashes, previous-frame steering, live state transitions, stable holds, hazards, dynamics and integrated predicates. No collision or off-road frames in these directional episodes. No verified round trips. The hazard pilot had 10/7/8 applied interventions, 3/3 safety screens and only the reference passed comfort/progress in these runs. Earlier variability remains.

**Reject the approach limit.** Compare the same first right maneuver on dense_progress/58007. The limit was active on actions 82–87 and 92–167. No settling or recovery action was limited. Both arms entered lane 1 at step 167, timed out at step 180 and used model steering at step 181.

| Right first attempt | Fixed 0.55 | Limited 0.55 |
|---|---:|---:|
| Applied opposition before entry / 88 | 50 | 15 |
| Applied opposition after entry / 13 | 1 | 2 |
| Entry speed (m/s) | 2.642 | 1.214 |
| Steps under 0.5 m/s through entry | 13 | 26 |
| Distance traveled at steps 168–180 (m) | 4.590 | 2.790 |
| Timeout lateral error (m) | −0.894 | −1.092 |
| Timeout heading error (rad) | −0.189 | −0.226 |

The limited arm recovered to the origin at 218–225. A **second** attempt at 272 failed the target gap screen at 279 (14.14 m). Do not use the episode's 108 outbound actions or −3.073 m last error as first-attempt measurements. Full-episode progress fell from 0.95247 to 0.87949, RMS jerk rose from 5.50 to 7.53 m/s³ and stopped fraction from 0.03817 to 0.09308. Left 58006 limited only actions 194–197. Both 0.55 arms held the target at 238–245 and deferred every return through 420. Neither comparison can replace the 0.45 gate.

**Longitudinal evidence.** In the limited right arm at action 108, the occupied segment's lead was receding at 1.50 m/s and 18.30 m clearance. A current-lane successor actor at 59.60 m had projected closing speed about 0.010 m/s. The existing veto preserved a −0.482 model pedal and speed fell from 0.676 to 0.107 m/s. The fixed control had a similar veto at 107. These observations motivate distinguishing close hazards from far successor measurements in telemetry. Keep every gap, TTC, braking and assistance guard unchanged.

### Left survey at 0.45

| Scene / seed | Verified outbound hold | Clear decision | Outcome |
|---|---|---|---|
| dense_progress 58004 | 138–145 in PR only | 398 | 22 return actions before truncation at 420, still 2.415 m away. Push pair invalid. |
| dense_progress 58005 | 140–147 | 371 | 13 actions before native route success at 384, still 3.074 m away. |
| dense_progress 58006 | 256–263 | None | All 157 pending decisions blocked. |
| ramp_merge 58005 | None | Inapplicable | Gap rejection at 100, no completed outbound change. |

The two started returns ended before the 5 s deadline. Neither achieved native origin occupancy. A successful route termination cannot certify a return. On push 58004, first model pedals were 0.704142 and 0.722230, first speeds 0.207019 and 0.212337 m/s. The first intervention was at 105. The failed pair is excluded. The PR pair matched. The follow-up reset evidence is recorded above.

## Fixed steering comparison before the approach probe

[9e05e4a](https://github.com/clonetimer/autodrive/commit/9e05e4a0adcdb304ed9207d1276521f1faac34c0) retains 0.45 for integrated acceptance. A separate 0.55 probe follows the primary receipt on both selected leads. It shares the frozen baseline, model, request, timing and longitudinal settings. No default change. [Push 48890344863](https://github.com/clonetimer/autodrive/actions/runs/48890344863) and [PR 48890350734](https://github.com/clonetimer/autodrive/actions/runs/48890350734) passed Windows and Ubuntu contracts, the pilot and directional replay steps. **Both failed integrated physical completion** and skipped browser packaging. All four [adapter and calibration jobs](https://github.com/clonetimer/autodrive/actions/runs/48890350745) passed. The local P2 commands reported 207 test executions across 14 suites including imports, plus 11 calibration and sign checks.

The [push artifact](https://github.com/clonetimer/autodrive/actions/runs/48890344863/artifacts/16578070965) matched SHA-256 `b0f1c6560be681cc91f589b4fa6af1a31c79aba16980e72e92cfdbff543a20c6`. The [PR artifact](https://github.com/clonetimer/autodrive/actions/runs/48890350734/artifacts/16577841628) matched `8a09528671a0f51ded5e4c5dc6f56b533756e4dc62f9a5db2d6d46c8da3baa4e`. Verified all 18 discovery summaries, paired initial actions and poses, request and scene hashes, native stability, control provenance, raw safety events and dynamics. Both runs agreed on directional and hazard results and integrated checks. Count the seeds once. All six directional episodes in each run had zero native collision and off-road frames.

| dense_progress | Applied steering opposed LC-3 / outbound actions | Stable target | Progress | Stopped fraction | RMS jerk (m/s³) | Peak outbound yaw magnitude (rad) |
|---|---:|---|---:|---:|---:|---:|
| 58006 baseline | — | — | 0.57579 | 0.05728 | 7.41 | — |
| 58006 left 0.45 | 8 / 90 | 256–263 | 0.60244 | 0.08831 | 8.69 | 0.212 |
| 58006 left 0.55 | 5 / 72 | 238–245 | 0.61921 | 0.06444 | 8.58 | 0.227 |
| 58007 baseline | — | — | 0.95142 | 0.04570 | 4.82 | — |
| 58007 right 0.45 | 85 / 101 | None | 0.95185 | 0.03970 | 3.78 | 0.130 |
| 58007 right 0.55 | 51 / 101 | None | 0.95247 | 0.03817 | 5.50 | 0.191 |

- **Return timing.** The first different action between blends was left 174 and right 80. Left 0.55 completed 18 steps earlier. Its return was deferred at 246–263 for front gap, 264–305 for successor gap, 306–365 for front gap, 366–381 for rear gap and 382–420 for front gap. Some observations also failed TTC. The 0.45 arm deferred at 264–420. Neither started its return timer. Right timeout in both arms withheld the override at 181. Verified origin holds at 200–207 and 215–222 respectively were recoveries. No verified round trips.
- **Right conflict.** The 0.45 arm stayed in lane 0. With 0.55, applied steering still opposed LC-3 at 118–167 and 179. During 118–167 mean model / signed / applied steering was +0.258 / −0.167 / +0.024. At 150 the model gave +0.262 and the candidate −0.156, so their cancellation point moved to 0.627. Fixed-input sign arithmetic did not predict the closed-loop trajectory. The vehicle entered lane 1 on step 167. Model steering changed from +0.280 to −0.104 at 167→168, signed LC-3 stayed near −0.132 and the applied action changed from +0.053 to −0.119. These observations establish timing only.
- **Stability.** Despite 14 native lane-1 observations in the outbound phase, lateral error at 180 was −0.894 m (0.45 arm −2.010 m) and heading error −0.189 rad (0.45 arm −0.019 rad). Both probe errors exceeded 0.35 m / 0.12 rad. Crossing alone cannot satisfy eight consecutive in-tolerance frames. Peak yaw rose and the right probe's longitudinal jerk exceeded both controls. Keep 0.55 experimental.
- **Hazard and remaining gates.** The five paired intersection_yield/58002 arms matched. Three opportunities per enabled candidate yielded 10/7/8 interventions, 3/3 collision/off-road screens and 0/3 combined comfort/progress passes. B2 right, B3 and B5 remain blocked. B4 exposure is limited to one pilot. B6 remains open.

## State transitions and return timing

[2f7bc91](https://github.com/clonetimer/autodrive/commit/2f7bc9106dae74678d1f4d4225229c43d5f3b41d) records the expired outbound error only on the timeout event. The adapter leaves steering with the model until a fresh origin measurement is available. Lane loss breaks the stable-frame streak. Normal return selection rechecks the existing front screen on both lanes and their verified successors, plus the LC-2 front and rear gaps and TTC. A blocked return remains pending without spending the return window. The audit follows the completed origin across uniquely measured lane continuations.

[Push 48887519853](https://github.com/clonetimer/autodrive/actions/runs/48887519853) and [PR 48887538328](https://github.com/clonetimer/autodrive/actions/runs/48887538328) passed Windows and Linux contracts, discovery and paired replay. Both failed integrated physical completion. [Calibration 48887538265](https://github.com/clonetimer/autodrive/actions/runs/48887538265) passed. Both archives matched their published SHA-256 digests (push `1d7d864da1ce282a80ff1941553b7d66e87ef3f10229936dcbddddc79a916513`, PR `0c946b4e04944ff6badede7066c122c7e7a7f4fd575e0c48e9f7da6fae0c365a`). Replaying recorded observations reproduced the controller states, deferrals, fallback and steering counts. There were no directional collisions or off-road frames in either arm.

- **Left 58006.** Stable at 256–263, pending at 264–420. On the push run 57 observations failed on the successor gap, starting at 11.68 m. The direct front gap / TTC and rear gap / TTC failed on 86 / 45 / 22 / 6 observations respectively, with overlap. The lane pair continued at 321. No return started. The old fixed-input estimate of clearance at 298 did not hold after the trajectory changed. Progress rose from 0.53168 in 48881320580 to 0.60171. Stopped fraction fell from 0.19332 to 0.09069 and RMS jerk from 9.53 to 8.59 m/s³, still above the frozen 0.05728 and 7.41.
- **Right 58007.** Timeout at 180, model steering +0.2294 at 181, 26 recovery actions at 182–207. Origin stability at 200–207 followed a failed outbound maneuver. Progress was 0.95185 vs baseline 0.95142 and RMS jerk 3.78 vs 4.82 m/s³. The model opposed the signed candidate on 99/101 outbound steps. Final steering opposed it on 85/101 (96–180), all before reaching the target. Their mean model / signed / applied values were +0.23770 / −0.23474 / +0.0251. Offset peaked at 1.490 m and lateral error was −2.010 m at timeout. Left had 8/90 applied conflicts.
- **Repeatability.** Initial measurements matched within each pair. Small differences appeared across runs. PR actions first changed from 48881320580 at left 265 and right 181, whereas the push differed at step 1. The five-arm pilot on intersection_yield/58002 reproduced 3 opportunities per candidate, 10/7/8 applied steps and 3/3 safety screens. Only the push reference passed comfort/progress (jerk delta −0.42464 m/s³ vs PR +0.20370). No promotion or B6 claim.

## Guarded support before the timing changes

[82b34fe5244903eb46b331ee50ae60b2d31186d6](https://github.com/clonetimer/autodrive/commit/82b34fe5244903eb46b331ee50ae60b2d31186d6) adds a veto to **opt-in** longitudinal support. It preserves the model's braking when closing on a vehicle in the occupied lane. The existing 15 m / 2.5 s front screen also applies to the occupied lane and the unique lane-level successors of both lanes. The successor veto uses projected actor clearance and closing speed. It cannot establish swept-path clearance or resolve every predecessor or merge. A missing or ambiguous successor blocks support. Steering, the +0.08 cap, 0.45 exploratory blend, 10 s outbound and 5 s return windows, 420-step paired horizon and eight consecutive stable frames are unchanged. Default assist remains off.

The shadow audit now reads scene identity from the request. The separate five-arm hazard pilot uses the full smoke request for `intersection_yield/58002` (density 0.08, target 8.5 m/s, 300 steps, lineage 101). Pairing compares the first model action and the first post-step pose. A mismatch writes an invalid receipt and fails. Conflict frames, eligible opportunities, applied steps and comfort outcomes remain separate.

## Guarded support evidence before the timing changes

[Calibration 48881330031](https://github.com/clonetimer/autodrive/actions/runs/48881330031) passed the adapter contract and all three real diagnostic jobs. [Steering v2](https://github.com/clonetimer/autodrive/actions/runs/48881330031/artifacts/16572367380) measured −0.18731 / +0.18734 m for +0.08 / −0.08 input, sign +1, magnitude ratio 1.00016. The [longitudinal receipt](https://github.com/clonetimer/autodrive/actions/runs/48881330031/artifacts/16572197222) reproduced +0.223 m/s² at +0.08 over 20 samples. These probes cover calibration only.

[Push run 48881320580](https://github.com/clonetimer/autodrive/actions/runs/48881320580) is the primary record. Its [artifact 16573395809](https://github.com/clonetimer/autodrive/actions/runs/48881320580/artifacts/16573395809) matched SHA-256 `594d1369e6b8247bcccd74e1f51974c2322bd7d2157fc4b8f4159e9b06a4517c`. The [PR run 48881329961](https://github.com/clonetimer/autodrive/actions/runs/48881329961) tested merge ref `aec2e1b9f79a8e68415377d4f7eb9e2eff56bd7d`. Its [artifact](https://github.com/clonetimer/autodrive/actions/runs/48881329961/artifacts/16571919198) reproduced all discovery summaries, hazard results, directional results and integrated predicates after removing run identifiers and hashes. Count the same seeds once.

Both platforms passed contracts. Real setup, smoke, shadow, B5.1, hazard pilot, discovery and directional replay steps succeeded. **Integrated physical completion failed in both runs.** Packaging was skipped. The local workflow commands reported 199 test executions including imported tests. Offline checks verified request and scene hashes, matched first actions and poses, all 18 discovery combinations, intervention counts, native tracking windows and the integrated audit.

| dense_progress | Steering / assisted steps | Lateral error (m) | Peak absolute yaw (rad) | Min speed (m/s) | Native result |
|---|---:|---|---:|---:|---|
| 58006 left | 90 / 0 | +3.307 → +0.004 | 0.212 | 0.00013 | Lane 1 stable at steps 256–263 |
| 58006 return | 51 / 17 | −3.521 → −3.427 | 0.049 | 0.008 | Return timed out at 315 |
| 58007 right | 101 / 49 | −3.443 → −2.010 | 0.130 | 0.210 | Timed out at 180 while still in lane 0 |
| 58007 abort recovery | 28 / 0 | +1.493 → +0.074 | 0.158 | 3.493 | Lane 0 stable at 201–208 without prior outbound completion |

- Both directions had 0 collisions and 0 off-road frames in both arms. The previous right collision did not recur. There were **zero verified round trips**.
- **Left timing.** Return selection at 264 precedes clearance of the connected target segment (11.68 m). The veto withheld support for 34 steps. Clearance reached 15.10 m at 298. The next 17 pedals changed from −0.295…−0.232 to +0.080. By timeout speed reached only 0.351 m/s. This motivated deferring return selection while blocked.
- **Right steering.** Eight model brake commands were preserved for a closing lead and seven more frames failed the occupied-lane gap screen. Support changed 49 pedals from −0.326…+0.078 to +0.080. Applied steering opposed the LC-3 request in 85/101 outbound frames (96–180). At 150 the model requested +0.2465 and LC-3 requested −0.2199, yielding +0.0367. Peak outbound offset was 1.490 m on a 3.5 m lane. The timeout at 180 changed the receipt target to the origin while retaining the old target's error and −0.2290 candidate for step 181. This motivated the timeout handoff change.
- **B5 progress and comfort.** Left baseline → candidate route progress 0.5758 → 0.5317, stopped fraction 0.0573 → 0.1933, RMS longitudinal jerk 7.41 → 9.53 m/s³. Right 0.9514 → 0.9386, 0.0457 → 0.0549, 4.82 → 5.23 m/s³ respectively. Right baseline ended at 373 frames, candidate at 420. Hazard actions across the directional episodes were 19 left and 0 right.

### Hazard exposure and comfort

All five arms had matching initial measurements on `intersection_yield/58002`. Each enabled arm had three measured conflicts and three rear-clear opportunities. Applied counts include hold and release. The pedal remained positive during intervention. Each candidate had zero collision/off-road regression, but none passed the combined comfort/progress screen. Deltas below use the frozen baseline.

| Arm | Applied steps | Δ RMS jerk (m/s³) | Δ stopped fraction | Δ route progress | Rejection |
|---|---:|---:|---:|---:|---|
| Reference | 10 | +0.20370 | −0.00334 | +0.00437 | Jerk |
| A | 7 | +1.15527 | +0.01003 | +0.00116 | Jerk and stopped time |
| B | 8 | −0.15677 | 0 | −0.00452 | Route progress |

B2 right, B3 round trips and B5 remain blocked. B4 has a measured single-seed exposure only. B6 remains open.

## Why the previous candidate was rejected

[Run 48845431132](https://github.com/clonetimer/autodrive/actions/runs/48845431132) tested `81bd6b8` at workflow head `23f7580b233189a526007fec6c6322a706171337`. [Artifact 16556937636](https://github.com/clonetimer/autodrive/actions/runs/48845431132/artifacts/16556937636) matched SHA-256 `2016125d6028154ab898179b4e992932849ab12c39999788e49cd379797ce47f`. Both contracts, real setup, smoke, shadow, B5.1 and discovery completed. Calibration, directional replay and the integrated gate failed. The package job was skipped.

| dense_progress | Steering / assisted steps | Model → applied pedal range | Lateral error (m) | Peak absolute yaw (rad) | Speed (m/s) | Outcome |
|---|---:|---|---|---:|---|---|
| 58006 left | 90 / 0 | −0.405…+0.716 unchanged | +3.307 → +0.003 | 0.212 | 0.003–5.217 | Stable for 8 frames at step 263 |
| 58006 return | 38 / 37 | −0.730…+0.121 → +0.080…+0.121 | −3.521 → −2.313 | 0.108 | 4.051–4.939 | Target gap failed at 302 |
| 58007 right | 30 / 30 | −0.409…−0.101 → +0.065…+0.080 | −3.442 → −2.272 | 0.122 | 7.787–8.387 | Native vehicle collision at 109, baseline 0 |

- **Right.** At step 79 the target gap was 27.77 m. The occupied-lane lead was closing at 17.91 m / 2.89 s TTC. By 84 its gap was 14.84 m / 2.43 s, by 108 only 0.97 m / 0.14 s. The ego still occupied lane 0. The lead's native crash flag matched the contact. Adjacent cut-in monitoring did not flag this same-lane vehicle. No hazard actions and no right completion or return. Route progress fell from 0.9514 over 373 baseline frames to 0.3406 over 109 candidate frames. Early termination precludes a comfort improvement claim.
- **Left.** At 264 the exact target segment reported no front actor, but the verified successor already had an actor at 11.67 m projected clearance. After crossing the segment boundary, measured target gap was 0.62 m / 0.18 s at 302. No round trip. No collision/off-road regression. The candidate applied 19 hazard actions over the episode. Stopped fraction rose from 0.0573 to 0.0979 and RMS longitudinal jerk from 7.41 to 8.72 m/s³.
- **Calibration.** The five `dense_progress/58002` archives contained 300 frames each and zero interventions. Reference and candidate B first-step speeds were 0.192359 m/s against baseline 0.185779. First model pedals were +0.691306 versus +0.667656. These violate initial pairing before candidate comparisons. Equidistant traffic had opposite ID ordering between groups. Frozen observation sorting breaks distance ties by ID, a plausible explanation requiring reset-state evidence. The original summary was absent. The step-114 warning actually belonged to `intersection_yield/58002`, where the existing smoke recorded three conflict frames and ten applied steps (115–124).
- **Offline check.** Re-evaluating the previous observations reproduced the integrated failure predicates. The new support checks blocked all 30 right overrides (5 preserved braking, 25 short front gaps) and 37 left-return overrides (short successor gaps) with unchanged steering. Closed-loop outcomes require a fresh run.

## Sensitivity context

| Run | Intervention | Observed limitation |
|---|---|---|
| [48757045631](https://github.com/clonetimer/autodrive/actions/runs/48757045631) | 0.65 blend | Right peak yaw magnitude about 0.326 rad and speed near 0.1 m/s. Left return failed. |
| [48793397555](https://github.com/clonetimer/autodrive/actions/runs/48793397555) | 0.25 | Lower yaw. Left error 3.31 → 2.30 m then timeout. Right −3.45 → −3.01 m then gap abort. No verified outbound completion. |
| [48797492929](https://github.com/clonetimer/autodrive/actions/runs/48797492929) | 0.45 / 8 s | Left heading error 0.131 rad exceeded 0.12 at timeout. Right remained about 3.09 m off target. |
| [48814160167](https://github.com/clonetimer/autodrive/actions/runs/48814160167) | 0.45 / 10 s without support | Left stable at 263, then 51 return steps and timeout. Two right attempts, 202 applied steps, peak yaw 0.130 rad, lateral error −3.456 → −3.147 m. Braking nearly stopped the vehicle. Origin stabilization after timeout cannot count as a round trip. |
| [48844131002](https://github.com/clonetimer/autodrive/actions/runs/48844131002) | Straight-road calibration | +0.08 and +0.12 pedals measured +0.223 and +0.334 m/s² mean acceleration. No general maneuver claim. |

Leave frozen R1 v4.2, canonical SOTA and reserved data untouched. Keep route assist and safety supervisor off. No default promotion, merge, Ready state or Release before B1–B6 and the integrated audit pass.
