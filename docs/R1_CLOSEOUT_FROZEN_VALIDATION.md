# AutoDrive R1 — closure and frozen validation protocol

## Completed development evidence
Scale run 46142768852: all 21 arms including six archived 60-episode
controls; 2745 new collection episodes. Matrix artifact 15263812327
SHA-256 b374dbdb89e1d967446fb108e549f29bba3f14ef61788ae92acfb614e05a54c4,
CRC and digest verified. Best aggregate development architecture mixed300:
396106 actual collection transitions over 900 episodes; capability 44/45,
collision 0/45, offroad 1/45; interaction 31/36, collision 2/36, offroad 3/36.
Per lineage 101/202/303: capability 15/15,14/15,15/15; interaction
11/12,9/12,11/12. Serious failure remains 5/36. Not a formal release.
Do not select the best individual seed. Preserve C0 as matched incumbent.
Negative temporal/empty-gate, forecast and PPO/joint PPO results retained.

Visual pilot 46146798938, 8223 real collection steps, 20 episodes; 3832
fit rows and 4391 scene-disjoint diagnostic rows. Motion student 9/15
standard, 3/12 interaction; BEV student 10/15, 7/12; C0 teacher 14/15,
10/12. BEV diagnostic imitation MSE .01184 vs .00497 for motion;
closed-loop improvement relative to motion is not a teacher-level or
camera-level result. No visual promotion.

ScenarioNet run 46146655413 failed in NumPy numerical pickle handling
before engine construction. #11 repairs exact submodule import and reruns;
keep the recorded-scene diagnostic separate from the procedural validation.
Three historically exposed scenes, not fresh log-disjoint generalization.

## Frozen protocol
Candidate mixed300 GPL, exact three checkpoint triplets in the launcher,
source runs 46129461060 and 46142768852. C0 controls from 46134868419.
The freeze is prospective relative to the new validation domain, after
development selection. Canonical lineage 101 fixed now (not chosen by
validation). No model updates; archive hashes and raw driving only.
Validation: 100 standard cases, seeds 53000..53099, five profiles x20;
80 stress cases 53100..53179, four profiles x20. Same 180 unique procedural
cases for every lineage and policy; 1080 total rollouts, not independent
1080 scenarios. Use isolated 5-episode workers, strict metadata and
hash checks. Report all episodes, failures, speed, comfort, inference
and paired scenario-cluster bootstrap intervals, not best-seed scores.

Absolute research gates: standard success >=98%, interaction success
>=85%, interaction catastrophic <=5%, curve success >=95% and no curve
catastrophic, mean route completion >=98% in each suite, mean lane error
<=0.15 m in each. Preserve standard and interaction success and catastrophic
counts relative to matched C0, speed at least 90% of C0 in each suite.
Require pooled and canonical gates. This is a strict candidate-selection
gate, not a safety certification. A failed gate is a valid negative result;
never round 97.78% up to 98% or tune on this validation set. R1 release
54000..54314 (315 fresh cases, 35/profile) reserved but not launched.
If validation fails, close the research increment with the gap explicitly
documented, keep release sealed, and use new development data for any R2.

## Integration and next phase
Do not auto-promote any model or merge incomplete evidence. The archived
candidate weights must be preserved independently of the CI expiry.
Once validation and ScenarioNet repair have a final receipt, integrate
the verified engineering branches into main, retain negative results, and
publish an explicitly research-only package. Raw RGB and larger authorized
log-disjoint data are still open limitations, not completed capabilities.

After R1 closure, start a separate SOTA-comparison plan. First identify
source-compatible, reproducible baselines with observation and data
constraints matching the policy task; separate privileged state, semantic
BEV and camera-based approaches. Use fixed scene splits, equal training
budgets where appropriate, repeated independent training seeds, identical
metrics and no rule intervention in raw comparison. Do not train/select
SOTA baselines on the frozen R1 validation/release domain. Literature
headline metrics are not substitutes for running baselines in the same
simulator. Actual methods and implementation budgets will be chosen in
the separate comparison phase, not changed here.
