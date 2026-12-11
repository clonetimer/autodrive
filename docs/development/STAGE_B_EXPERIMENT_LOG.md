# Stage B — Compact Experiment Ledger

This is an index of decision-relevant results. Raw JSON/JSONL, traces and CI artifacts remain in GitHub Actions artifacts and must not be copied wholesale into chat.

| Workflow run | Commit / context | Result | Decision-relevant evidence |
|---|---|---|---|
| 48797492929 | `05e573af5679dc36ced6e51798bef99860aa0e04` | IN PROGRESS | 0.45 midpoint sensitivity. Ubuntu/Windows contracts PASS; MetaDrive setup/assets, scene capture, paired LC-3 smoke, cut-in diagnostic and B5.1 dynamics audit PASS as completed steps. Hazard calibration pilot currently running; discovery/replay/integrated gate pending. |
| 48793397555 | `1bd9e054ff7e0e9c5ca21f4df2f226fc3dfa421a` | **FAIL** | 0.25 blend reduced yaw/steering but underpowered lateral progress: left 3.31→2.30 m then timeout; right -3.45→-3.01 m then target-gap abort. Left later returned to origin for 8 frames, but without stable outbound completion it is not a round trip. No collision/off-road regression; hazard pilot unexercised. |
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
