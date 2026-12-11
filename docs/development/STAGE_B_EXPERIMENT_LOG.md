# Stage B — Compact Experiment Ledger

This is an index of decision-relevant results. Raw JSON/JSONL, traces and CI artifacts remain in GitHub Actions artifacts and must not be copied wholesale into chat.

| Workflow run | Commit / context | Result | Decision-relevant evidence |
|---|---|---|---|
| 48845431132 | `23f7580b233189a526007fec6c6322a706171337` | IN PROGRESS | Current 0.08 longitudinal-assist / 0.45 blend / 10 s window run. Ubuntu/Windows contracts, MetaDrive setup/assets, scene capture, paired smoke, cut-in diagnostic and B5.1 audit completed successfully; hazard calibration pilot running; directional discovery/replay and integrated gate pending. |
| 48845431132 | `81bd6b8e72dffc121d033094abde0890be104605` | IN PROGRESS | Primary evidence run for 0.45 blend / 10 s outbound window plus opt-in gap-gated longitudinal assist capped at 0.08. Contracts, setup/assets, scene capture, paired LC-3 smoke, cut-in diagnostic and B5.1 audit PASS; hazard calibration step FAILED (root cause unconfirmed pending artifact); directional discovery running; paired replay/integrated gate pending. |
| 48845038993 | `81bd6b8e72dffc121d033094abde0890be104605` | IN PROGRESS | Earlier same-implementation run; duplicate execution. Retain evidence but use 48845431132 as primary to avoid duplicated analysis. |
| 48844131002 | `e3e5676380a32401db669b64739b6082f348a735` | PASS (calibration only) | Independent MetaDrive pedal probes: +0.08 = +0.223 m/s², +0.12 = +0.334 m/s², +0.20 = +0.557 m/s², 0.0 = -0.364 m/s²; no collision/off-road. |
| 48814160167 | `5d594cd3844d9fc53e01ae942b01088b8961fa7f` | FAIL | 0.45 / 10 s: left stable outbound completion but no stable return; right no stable outbound completion. Model longitudinal output remained negative during maneuver and speed collapsed; this motivated bounded assist. |
| 48844131002 / 48844131691 | `e3e5676380a32401db669b64739b6082f348a735` | IN PROGRESS | Conservative longitudinal assist cap reduced from 0.12 to 0.08; low-pedal calibration now explicitly probes 0.08 and 0.12. Ubuntu/Windows contract tests pass; dedicated calibration and real MetaDrive Stage B runs are queued/running. |
| 48843403040 | `b2795147d4f73e825375f3d8cccf95dfd1534833` | IN PROGRESS | Opt-in gap-gated longitudinal progress assist (max normalized pedal 0.12), only with measured acceptable target gap, ≥1 m/s speed margin and clear cut-in shadow; hazard response retains braking priority. Ubuntu/Windows contracts PASS; real MetaDrive pending. |
| 48797492929 | `05e573af5679dc36ced6e51798bef99860aa0e04` | **FAIL** | 0.45 blend / 8 s window: left outbound reached 0.247 m lateral error but heading error 0.131 rad at timeout; return blocked by target-gap screen. Right outbound remained at ~3.09 m lateral error after 162 applied steps; no stable completion. No collision/off-road regression; hazard calibration not exercised. |
| 48814160167 | `5d594cd3844d9fc53e01ae942b01088b8961fa7f` | IN PROGRESS | 0.45 blend with 10 s outbound maneuver window; completion and gap thresholds unchanged. Ubuntu/Windows contracts pass; real MetaDrive gate running. |\n| 48793397555 | `1bd9e054ff7e0e9c5ca21f4df2f226fc3dfa421a` | **FAIL** | 0.25 blend reduced yaw/steering but underpowered lateral progress: left 3.31→2.30 m then timeout; right -3.45→-3.01 m then target-gap abort. Left later returned to origin for 8 frames, but without stable outbound completion it is not a round trip. No collision/off-road regression; hazard pilot unexercised. |
| 48734233910 | Earlier PR #76 integrated head | Real-runtime evidence reviewed | Left reached 7 stable target frames; right timed out before stable target completion; 51 applied steering steps each; no paired collision/off-road regression; hazard intervention count zero. Not a round-trip pass. |
| 48742517170 | PR #76 follow-up | Real-runtime evidence reviewed | Left reached 8 stable target frames but no stable return; return began at step 264 of 300, leaving only 36 frames against a 5 s return window. Right had no stable outbound completion. Hazard calibration had no measured conflict. |
| 48756890138 | Horizon-extension contract/workflow trigger | See linked Actions before use | Triggered to validate 420-step paired replay request preservation; do not infer result from trigger alone. |
| 48757045631 | `3a510e7538bfb91692c21c4759eca60ba088ef7c` | **FAIL** | Ubuntu and Windows contracts passed; real setup, scene capture, paired smoke, discovery and replay steps completed; integrated physical lane-change completion gate failed. Inspect artifacts for exact failed predicates. |

| PENDING | 0.45 midpoint sensitivity | QUEUED | Same predeclared left/right scene-seed leads, 420 steps, same baseline and thresholds; bracket refinement between underpowered 0.25 and aggressive 0.65. |

## Interpretation rules

- “Step completed” means the script ran; it does not imply its acceptance predicate passed.
- A no-regression paired safety result is necessary but not sufficient for Stage B.
- A lane-change attempt or applied steering is not stable completion.
- Stable outbound completion is not a round trip until a subsequent stable origin-lane return is measured.
- No observed hazard intervention is not a hazard-controller pass.
- Keep all failures and rejected candidates in the ledger; do not report only successful seeds.

## Adding a new experiment

Append one row with run ID, immutable commit SHA, disposition and concise evidence. Link the raw Actions run and artifact in the row. Do not paste full logs or trajectory JSON into this file.
