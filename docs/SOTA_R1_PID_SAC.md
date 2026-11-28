# SOTA-R1/03 — multi-cost SAC-Lag versus SAC-PID

## Evidence carried forward
SOTA-R1/01 run 46155325256: official SB3 2.7.1 PPO/SAC/TD3, 32k world
steps x3 seeds. SAC standard 1/45 and interaction 0/36, but interaction
stall fraction .986 and mean speed .14 m/s; zero collisions is not a safe
driving success. R1 is historical resource reference, not equal-budget.
Matrix JSON SHA-256 ce9d1689636d45c6c2fd7f7193a938a60a5094279289152d0a6bb25b0f5285c6.

SOTA-R1/02 PR #15 merged 52669dc, run 46158599460 all 9 arms:
BC standard 37/45, interaction 19/36; DAgger 37/45,21/36;
archive300 37/45,17/36. All online arms 32k real world steps and 32k
teacher calls; DAgger improved interaction over BC by 2/36 in this
small development suite, not conclusive. The second smoke-gated DAgger
schedule run 46158614191 is retained separately (BC 18/36, DAgger 20/36).
No final holdout access.

## Algorithm provenance
Stooke, Achiam & Abbeel, ICML 2020, PMLR 119:9133–9143,
https://proceedings.mlr.press/v119/stooke20a.html. Algorithm 2 updates
the multiplier from the episode cost violation using proportional,
integral and positive derivative terms. Public OmniSafe SACPID code:
https://github.com/PKU-Alignment/omnisafe/blob/main/omnisafe/algorithms/off_policy/sac_pid.py
and PIDLagrangian module:
https://github.com/PKU-Alignment/omnisafe/blob/main/omnisafe/common/pid_lagrange.py.
OmniSafe uses one scalar cost critic and scalar multiplier. This experiment
ports the SB3 2.7.1 SAC learner and extends the PID update independently
to three costs (first collision, first offroad, near-conflict step/800),
with twin conservative cost critics. It is an explicitly adapted
multi-constraint SAC-PID, not a byte-for-byte OmniSafe reproduction.
The SACLag control uses the same cost critics, buffer, reward, seeds and
network; only multiplier update changes from PID to integral ascent.
Actor objective: (alpha*logpi - min Q_reward + sum_i lambda_i max Q_cost_i)
divided by (1+sum_i lambda_i). Cost targets use per-transition vector
costs and twin-critic max. Cost budgets [.05,.05,.04] are research
per-episode expectation targets, not safety guarantees.

## Matched experiment
Three seeds x SAC-Lag and SAC-PID, each exactly 32,000 actual MetaDrive
0.4.3 world steps, ten interleaved standard/stress profiles (3200 each).
Same 62D state-v4, 2D action, 128x128 MLP, reward, cost definitions,
gamma .99, replay capacity 200k, 1k warmup, batch 128, one gradient
step per world step, tau .005, auto entropy. Same new train domain
61000..63999, development 64000..64026, final 65000..65314 sealed.
Replay buffer persists between ten segments including the cost array;
each segment audits actor and cost critic parameter changes, optimizer
steps, model/replay hashes, exact world steps, complete and partial
episodes, per-episode costs, lambda trace. PID gains are fixed before
training to OmniSafe's documented SAC-PID defaults (kp=.1, ki=.01,
kd=.01, delay=15, EMA .95/.9); SACLag lr=.035. Multiplier updates use
only complete episodes; segment-budget-truncated tail is not fed as a
complete episode. No teacher or runtime SafetySupervisor/RouteAssist.
Evaluate raw deterministic agents on the same 27 already consumed SOTA
development scenarios, paired with prior SB3 baselines. 162 new rollouts.
Report speed, stall, route, lane, collision, offroad, comfort and inference.
No model promotion or final-domain access. Higher budget ladder and EGPO
remain separate. Simulation only.
