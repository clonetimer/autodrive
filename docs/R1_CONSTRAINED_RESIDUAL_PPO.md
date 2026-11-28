# R1-06A: bounded residual PPO / PPO-Lagrangian

## R1-04A/05A real receipt
Actions 46134868419, all 12 arms and aggregate passed; artifact 15259742618.
Same development scenarios, no holdout. C0 43/45 standard and 29/36 interaction
(7/36 catastrophic); T 41/45 and 28/36 (8 catastrophic); E 37/45 and 25/36
(9 catastrophic); TE 42/45 and 27/36 (9 catastrophic).
Original mixed 43/45 and 28/36. C0 differs by one successful interaction,
not a robust gain. Preserve C0 as a matched exploratory anchor, not a released
or selected holdout model. Do not promote T/E/TE. Explicit future prediction
supervision is not yet implemented.

## New experiment
Three C0 source lineages x P (unconstrained residual PPO) and L (PPO-Lagrangian).
Both arms use same identity-initialized residual policy and common Gaussian
latent exploration (sigma .35), exact frozen C0 lateral/longitudinal anchor,
bounded action correction <=0.25, identical reward, KL anchor penalty and
optimization. No teacher or simulator privileged features in inference.
Train on actual MetaDrive new reserved seeds 59000..59399, 4 rounds x ten
fixed profiles (one episode/profile/round); 40 episodes per arm, 240 total.
Common seeds and exploration RNG per lineage/round/profile; trajectories and
world step counts can differ across policies. Re-use none of the prior
selection/release domains. No runtime SafetySupervisor or RouteAssist.

Reward: 10 times route progress delta +2 success -2 first collision
-2 first offroad -.002 per step. Cost channels: first collision, first
offroad, and each near-conflict step/800 (front/rear risk >=.68 or TTC<=1.8).
Budget targets .05,.05,.04 are experimental episode-average cost targets,
not guarantees. Projected dual update with step 2 and cap 10, initial .5
for L; P is always zero. Reward discount .99, costs 1, GAE .95; terminal
bootstrap zero for both termination and time-limit in this finite-horizon
objective. Combined advantage scaled by reward std, PPO clipped latent
likelihood ratio, independent four-output critic, soft reference KL
to zero residual, gradient clipping and approximate KL early stopping.
Data collected under each current policy before update (on-policy), not
offline replay. Record all episode outcomes/costs, actual transitions,
multipliers, optimization steps, actor parameter delta, checkpoint hashes.
Preserve all trajectories and the frozen anchor reference. Evaluate both
arms deterministically on the same 27 already-consumed development cases.
No best-seed choice, no promotion, no actual safety guarantee. This is a
short exploratory budget and does not establish convergence or a full
safe-RL solution. Report negative results, speed/progress tradeoffs and
remaining failures before further tuning or opening fresh R1 validation.
Simulation only; not for vehicle control.
