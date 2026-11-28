# SOTA-R1/06 — CAT and SAFER feasibility audit

**Audit date:** 2026-11-28  
**Scope:** source/asset compatibility and experiment positioning only. No CAT/SAFER training, no model promotion, and no access to the SOTA final reserve.

## 1. CAT — Closed-loop Adversarial Training

### Source identity
- Paper: Zhang et al., *CAT: Closed-loop Adversarial Training for Safe End-to-End Driving*, CoRL 2023 / PMLR 229, pp. 2357–2372.
- Official implementation: [metadriverse/cat](https://github.com/metadriverse/cat), MIT repository license.
- Audited source revision: `dcd9152219b974d6832994fdea719c43c3865b5e` (repository main at audit time).

CAT is an **environment-augmentation / adversarial scenario generation method**, not a policy architecture that can be added as another SB3 row without changing the experiment. Its generator uses a motion-forecasting prior to create safety-critical counterparts of real log-replay scenes, then trains a TD3 policy in the augmented environment.

### Verified dependencies and external assets
The official README and `requirements.txt` specify:
- Python 3.9;
- a modified MetaDrive version (downloaded separately; not the ordinary MetaDrive pip wheel);
- pretrained DenseTNT weights `densetnt.bin` (loaded by `AdvGenerator`);
- 500 Waymo Open Motion Dataset v1.1-derived scenes in `raw_scenes_500`;
- a legacy stack including Torch 1.12.0 + CUDA 11.6, TorchVision 0.13.0, Gym 0.22, Waymo Open Dataset TensorFlow package 1.5.0, Panda3D 1.10.13 and Shapely 1.8.5.

The README links a Google Drive folder for the modified simulator, DenseTNT checkpoint and 500 scenarios. These assets are not part of the MIT code license by default. Their exact files, hashes, source provenance and applicable dataset/model terms have **not** been obtained or verified in this audit.

### Source-level compatibility findings
The official code imports `metadrive.envs.real_data_envs.waymo_env.WaymoEnv` and uses custom interfaces including:
- `traffic_manager.set_adv_info(...)`;
- `force_seed` and Waymo log-replay scenario indexing;
- `vehicle.ego_crash_flag`;
- custom adversarial traffic state and rendering paths.

`AdvGenerator` loads `./advgen/pretrained/densetnt.bin`, constructs the VectorNet prior and calls `.to(0)`, which assumes a CUDA device. The training script uses 400 scenarios for training and 100 for testing, with a default one-million-step TD3 run. It uses a 30-ray LiDAR observation plus side and lane-line detectors, not this repository's 62D state-v4 observation contract.

**Conclusion:** the official CAT implementation is not a drop-in dependency for MetaDrive 0.4.3 / state-v4. A direct pip install or simply enabling an existing route-assist/safety wrapper would not reproduce CAT. The official custom MetaDrive source, DenseTNT checkpoint and Waymo-derived scenarios must first be acquired and audited. The current code, weights and data licenses must be checked separately.

### Recommended staged experiment
1. **Asset/provenance gate:** obtain the exact modified MetaDrive source, `densetnt.bin`, and 500-scene archive; record SHA-256, version, source URL, data/model license and split manifest. Do not proceed if the source or usage terms are unclear.
2. **Isolated reproduction smoke:** use the documented Python 3.9 environment and exact dependencies; run the official scenario generator on a small, non-test sample; verify generated opponent trajectories, attack-success computation and per-scene runtime. Keep this environment isolated from the main 0.4.3 runner.
3. **Compatibility decision:** either maintain a clearly isolated official CAT/Waymo track, or design and validate a deliberate adapter to MetaDrive 0.4.3. Do not silently substitute procedural traffic or the current SafetySupervisor and call it CAT.
4. **Matched experiment:** compare the same TD3 backbone trained with and without CAT augmentation, matched on policy steps, lineages, training scene budget and evaluation split. Report clean log-replay and adversarial-scene results separately. Do not combine CAT's Waymo metrics with the current procedural 27-case development matrix or the 600-seed final reserve.

**Current status:** `SOURCE_AUDITED_ASSET_BLOCKED`. No CAT reproduction or performance result exists in this repository.

## 2. SAFER — world-model-based planning

### Source identity and availability
- Paper: Qu et al., *SAFER: Navigating the Exploration–Exploitation Dilemma in World-Model-Based Planning for Autonomous Driving*, arXiv:2611.20107 (15 Nov 2026).
- Official project page: https://ys-qu.github.io/safer-website/
- At audit time the official project page labels both the paper and code as “coming soon” / “Code coming soon”; no official implementation or checkpoint is available to pin.

### Method and comparison boundary
The paper describes:
- offline staging of failures using partially trained agents and scripted recoverable perturbations;
- expert action and value annotation of visited states;
- a chunked latent world model;
- risk-aware sampling-based planning with a bounded collision penalty;
- online world-model refinement;
- a privileged bird's-eye-view input track, rather than only the current 62D state-v4 vector.

The paper reports CARLA Leaderboard route completion / reward-per-step results and MetaDrive episode-reward results. Those reported metrics and privileged-BEV setup are not directly comparable with this repository's route-success, collision, offroad and route-completion metrics under state-v4. They are literature context only, not evidence of a result in this project.

**Conclusion:** SAFER is a promising but separate BEV/world-model planning track. It cannot currently be reproduced from official code because the official code is not released. A superficial MPPI or generic world-model implementation must not be labeled SAFER.

**Current status:** `PAPER_ONLY_CODE_PENDING`. Revisit when the official source, checkpoints, data instructions and license are published. At that point, first reproduce the authors' stated observation/action interface and evaluation protocol before considering a project adapter.

## 3. SOTA-R1 execution state and guardrails

- The 32k and 100k classic RL / BC / DAgger comparisons are development-domain evidence only.
- The 100k imitation matrix completed all six arms and aggregate validation; it did not improve success rates over the matched 32k result. See Actions run [46198137956](https://github.com/clonetimer/autodrive/actions/runs/46198137956), matrix artifact [15284698241](https://github.com/clonetimer/autodrive/actions/runs/46198137956/artifacts/15284698241).
- The 100k classic SB3 matrix completed all nine arms and aggregate validation. See Actions run [46181655002](https://github.com/clonetimer/autodrive/actions/runs/46181655002), matrix artifact [15279222221](https://github.com/clonetimer/autodrive/actions/runs/46181655002/artifacts/15279222221).
- Exact 200k classic RL and imitation budget workflows are configured for explicit `workflow_dispatch`; 200k has not yet been executed.
- The source-defined SOTA final reserve is `65000..65599` (600 seeds). It remains sealed. Do not use it for smoke tests, model selection, tuning or debugging.
- No result in this document promotes a model or establishes deployment safety.

## 4. Decision

Prioritize the predeclared 200k budget extensions when they can be explicitly dispatched. In parallel, retain CAT as an asset-blocked, separate Waymo adversarial-training track and SAFER as a paper-only candidate. Do not substitute either candidate with a simplified in-house approximation and claim a reproduction.
