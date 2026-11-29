# R1-04B/05B — explicit short-horizon future risk supervision

The 12-arm R1-04A/05A comparison did not improve over C0. In particular, generic
temporal context is not explicit future prediction. R1-06/07 also did not
improve the incumbent. This experiment fills the missing forecast component
while the unchanged R1-03B scale matrix runs independently.

Use the exact three cumulative mixed DAgger datasets per lineage, validated
by the archived NPZ/metadata and dataset fingerprints from run 46131274369.
Compare six new arms: F (forecast auxiliary loss) and FC (auxiliary loss +
predicted probabilities in the learned control features), three independent
source lineages each. C0 is the already completed matched refit from run
46134868419. No extra scenario collection, no relabeling the historical
release sets. Same original GPL representation, seed initialization,
40 epochs per cumulative round, teacher targets and action/gate loss.
Freeze lateral steering and preserve neighbor-presence gate. New forecast
heads have independent format; FC projects its own predicted probabilities
into the original learned control features, with zero-initialized weights
and detached probability gradient. No future labels or simulator privilege
at inference and no runtime safety/route assist. Only the new auxiliary
supervision/conditioning is changed; additional parameters are part of
the treatment. Auxiliary loss is unweighted BCE at fixed .25 coefficient.

## Targets
World step 0.1 s, horizons 10 and 20 steps (1 and 2 seconds). At pre-action
state t, forecast any collision or offroad event on subsequent transitions
t through t+h-1, and any visible neighbor in an ego-relative rectangle
|dx|<=8 m, |dy|<=3 m at future observations t+1 through t+h.
The proximity label is a geometric proxy, not a calibrated conflict
probability or vehicle-specific trajectory prediction. No identity tracking
is claimed. Positive events observed in a partial window count; incomplete
negative windows are masked, including episode end. This censoring policy
can change prevalence and calibration near termination. No history or
future-label crossing of episode boundaries. Mixed/protected trajectories
are not independent estimates of raw-policy risk or counterfactual safety.

Evaluate each forecast against a train-prevalence constant reference on
scenario-disjoint diagnostic subsets of the archived training corpus:
valid labels, positives, prevalence, Brier, reference Brier, tie-safe
average precision (null for no positives). Do not tune on diagnostic
subset. These are observational risk diagnostics, not independent
real-driving safety estimates. Evaluate deterministic raw driving
on the same 27 already consumed development scenario IDs, paired with
C0, and report all three lineages including failures. No model promotion
or claim of calibrated probabilities in unseen conditions; formal R1
validation/release still sealed. Risk target thresholds/horizons and .25
loss weight are fixed exploratory choices, not validated safety standards.
Simulation only.


## Verified outcome — run 46143990442
The six F/FC arms and aggregate completed successfully. F achieved 43/45
capability and 28/36 interaction successes (8 catastrophic); FC achieved
42/45 and 28/36 (8 catastrophic); matched C0 was 43/45 and 29/36 (7
catastrophic). Neither variant improved the incumbent. Held-aside collection
diagnostics contained no positive collision windows; offroad positives occurred
in only one lineage (10 / 20 windows at 1 / 2 seconds). This is insufficient
positive coverage for a collision forecaster. Preserve this negative result;
do not repeat the same forecast-head experiment without first fixing event-data
coverage. See docs/AUTODRIVE_R1_CORE_ROADMAP.md.
