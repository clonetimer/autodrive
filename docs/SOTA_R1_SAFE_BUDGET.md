# SOTA-R1/05C — matched safe-RL budget ladder

Predeclared 100k/200k from-scratch training for six SAC-Lag/SAC-PID arms and three EGPO-adapted arms. Ten unchanged profiles, seed pools and order; 10k/20k world steps per profile. Each tier uses 27 development scenarios per arm. No final-domain access; all 600 final seeds remain sealed.

- PID: 600k/1.2M planned training steps, zero teacher calls, 162 raw dev rollouts per tier.
- EGPO-adapted: 300k/600k planned training steps and teacher calls, 81 raw dev rollouts per tier. Existing independent smoke checks retained, no smoke data or weights reused. Teacher C0 hashes and four-channel adaptation unchanged.
- PID prior matrix remains the fixed 32k historical reference and is not a matched-budget baseline. Compare same-rung SB3 separately. No exact EGPO or OmniSafe scalar-cost reproduction claim.
- Draft runs unit/plan checks only. After valid checks, this branch can authorize 100k. 200k requires explicit dispatch, not a substitute PR trigger. Legacy 32k workflows must not rerun training on this branch.
- All numbers above are planned; actual results require complete arms and aggregate receipts. No promotion or changes to R1.
