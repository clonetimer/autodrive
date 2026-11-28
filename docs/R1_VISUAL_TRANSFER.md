# R1-10A: semantic BEV transfer pilot

R1-09 first run failed at ScenarioEnv dataset reset; repair is in #11 and
reruns unchanged. R1-03B scale experiment is still running. Do not use
partial results to select a lineage or a larger teacher.

Use predeclared source lineage 101, frozen hash-bound C0. This is a one-lineage
exploratory transfer test, not a best-seed selection or a released policy.
Collect full real MetaDrive trajectories in 10 existing standard/stress
profiles, two new seeds per profile (60000+10*j, 60001+10*j). First seed
per profile trains; second is diagnostic only. Teacher receives original
state schema v4 from the same snapshot, including its temporal history;
reset teacher each episode. Student receives only five-channel 48x48
semantic BEV (ground-truth geometry, other vehicles and ego) and 20
ego/navigation motion features. The raster is not raw camera perception.

Compare identical encoder/actor architectures, initialization, data, batch
order, optimizer and 30 epochs with actual BEV (B) or zeroed BEV (M).
Zeroing applies during both fitting and evaluation; motion is unchanged.
Fit both normalized actions, report separate errors and parameter changes,
no RL or trained critic claim. Each student's checkpoint includes the
required input arm and teacher/dataset hashes. Use the input-enforcing
evaluator, not generic inference with a motion-only checkpoint.
Evaluate both students on the same already consumed 27 procedural
development scenes, paired with archived C0 101. No runtime route or
safety assist. Retain all failures and speed/progress metrics. Verify real
collection steps, scenario keys, dataset fingerprint and intervention
flags. No formal holdout use. Full three-lineage visual comparisons,
camera RGB, temporal pixels and closed-loop visual RL remain open.
