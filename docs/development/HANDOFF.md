# AutoDrive — Next-Conversation Handoff

## Studio R2.3-G Windows preview · 2026-12-25

See [closed-loop results and limits](R23G/README.md). The default local page uses the independent MetaDrive planner. No model training. Keep the original unobserved interaction in 82003 in all reports. Future tuning needs a fresh holdout.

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

**Last updated:** 2026-12-16<br>
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## R1.5 B · NOT PASSED · 2026-12-16

[Draft PR #76](https://github.com/clonetimer/autodrive/pull/76) on `feat/studio-r1.5-stage-b-dynamics`. [ec9f13b](https://github.com/clonetimer/autodrive/commit/ec9f13befefceb9216d73df68cc60a777e7382c4) passed 230 local tests and Windows/Linux P2 contracts. [Push 49798675163](https://github.com/clonetimer/autodrive/actions/runs/49798675163) and [PR 49798687656](https://github.com/clonetimer/autodrive/actions/runs/49798687656) failed integrated physical completion. Browser packaging skipped. Both [ledger](STAGE_B_EXPERIMENT_LOG.md) ZIP digests verified separately. Replayed each steering action, checked cubic endpoint and tangent, same reset/first action/pose, pedal before hazard, scene hashes and native eight-frame holds.

- Separate unified_reference.json, dense 58006 left: stable at 241 vs primary 263. No return clearance in 179 pending frames. Longitudinal RMS jerk 9.724 vs 8.690 m/s³.
- Dense 58007 right first attempt 80–179: opposed signed LC3 on 9 vs 84 of 100 actions. Five on fallback (88–92), four on curvature countersteer (175–178). Native entry at 163 at 0.777 m/s with 2.896 m of travel left. Timed out with lateral −0.988 m and heading −0.264 rad. Recovery at 214 excluded.
- Second attempt 273–368: entry 334 at 1.757 m/s with 11.178 m to settle. Verified target 361–368, return selected 369, linked continuation 389, stable origin 391–398. Both runs use the same lead. No B6 or integrated credit. No collision or off-road in either selected direction, but right progress delta 0.7463 vs 0.9526, longitudinal RMS jerk 12.795 vs 3.761 m/s³ and peak lateral acceleration proxy 4.004 vs 1.648 m/s². Reject promotion.

## First actions

1. Read CURRENT_STATUS, STAGE_B_ACCEPTANCE and latest STAGE_B_EXPERIMENT_LOG rows. Audit each ZIP separately with `python studio/audit_stage_b_replay.py P2.zip`. Inspect directional-paired/unified_reference.json and referenced scene records. Never retry unchanged code for a match.
2. Next isolate longitudinal switching during cubic tracking. At dense 58007 steps 105→106 the model stayed at −0.69 but applied pedal switched +0.08→−0.69. At 281→282 applied pedal switched −0.69→+0.08. Check veto source, preserve immediate braking, predeclare a separate support re-entry comparison. Report both attempts, progress, jerk and eight-frame holds. Left 58006 still needs a genuine return opportunity.
3. Keep 18 discovery cases, paired 420-step requests, 10/5 s deadlines, guarded +0.08 ceiling, five pilot arms, only 0.45 integrated and all predecessor, gap, TTC, brake and hazard checks. Keep coast and cubic separate. Update three records after each unit. Finish B before product C, Windows D and release, then R2.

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
