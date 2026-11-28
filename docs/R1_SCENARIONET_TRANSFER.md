# R1-09A: recorded-scene transfer diagnostic

R1-04B/05B run 46143990442 completed all six arms:
F standard 43/45, interaction 28/36, catastrophic 8/36;
FC 42/45, 28/36, 8/36; C0 43/45, 29/36, 7/36.
Neither F nor FC is promoted. Neighbor-proximity AP is approximately
.26-.39 (1s) and .20-.39 (2s), with Brier below the constant training
prevalence reference in all three source lineages. The held-aside
collection diagnostics contain no positive collision windows; offroad
positives occur only in one lineage (10 / 20 windows at 1 / 2s).
Thus the experiment does not validate collision prediction or true
trajectory forecasts. Preserve the negative result; don't tune the
formal holdout on it.

## Transfer design and provenance
The exact user-supplied MetaDrive 0.4.3 official asset ZIP was inspected
with SHA-256 verification. It includes three 91-frame converted Waymo
scenarios (all from the same example TFRecord shard) and dataset_summary.
The file order, identifiers, lengths, and SHA-256 pins in the launcher
are based on the actual uploaded bytes and the official 0.4.3
ScenarioDataManager source. The dataset was already used in v2.3
historical development. It is external to the reconstructed procedural
training domain, but NOT an untouched dataset for the project as a whole.

Compare the reconstructed capability base, frozen curve adaptation,
and C0 on each example, for all three source lineages. Nine arms, 27
rollouts, only 3 distinct recorded scenarios. Frozen models, same 10 m/s
target and 0.1 s step, 90-transition window (9 seconds), no extra training.
Check actual ScenarioEnv data-manager scenario identity, file and length
after reset, background reactive_traffic=False, action application, event
flags, trace hashes and complete episode counters. If recording window
expires before success, explicitly count truncation, not success. The
short horizon differs from historical v2.3 evaluation (up to 400 steps);
do not compare success rates directly. Record progress, lane error,
speed, comfort and inference metrics. Keep all failures.

Only ego control is closed loop; background actors follow recorded
trajectories. No claim of reactive counterfactual realism, generalization
to a population, calibration, or real-road safety. Do not redistribute
source recordings or use unverified user-supplied pickles. Only verified
official example files are accepted by this runner. The original frozen
v4.2 and R1 formal validation/release domains remain unopened.
R1-09 larger authorized source/log-disjoint traffic set remains open.


## Compatibility failure and repair (2026-11-28)
First run 46145261091 failed all nine arms at the initial ScenarioEnv reset.
Failure artifact 15263099376, scenario_0.log: ScenarioDataManager.__init__
(line 52) attempted self.mapping[None] and raised KeyError: None.
The project wrapper supplied num_scenarios=-1; inspection of the exact
uploaded 0.4.3 wheel shows the manager slices the summary using this value
and inserts None. The old contract test even required the invalid sentinel.
This is a simulator-integration failure, not a model-driving result.
Resolve a positive scenario count from the trusted numerical summary and
mapping (or legacy flat files) before engine construction. Reject empty
or missing entries and update old unit tests, including NumPy 1.26/2.x
compatibility for the numerical unpickler. Do not change the three official
scene hashes, 90-step limit, target speed, model weights, or scoring rules.
Rerun all nine arms. New real performance is unverified until complete.


## Second failure and repair
Run 46146655413 failed before engine construction. Verified failure
artifact 15263529270 (ZIP SHA-256
05e83186b949c19e48ae105fd30f548fab6385e0af05e612695983e09ad17ddf):
`NumericalScenarioUnpickler.find_class` raised AttributeError because
NumPy 1.26 exposes a partial `numpy._core` namespace but not the required
multiarray attribute. Import the two actual numerical submodules with an
explicit legacy fallback; retain the exact reduction whitelist and object
checks. Add a regression test with genuine ndarray/scalar summary metadata.
No test-scene or score changes. Rerun #11; still not a driving result.
