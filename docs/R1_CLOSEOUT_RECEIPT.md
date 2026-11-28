# R1 研究收口验收回执 — 2026-11-28

Main merge 7fbd1e870c5718aceccd8bf30a311a73fada2339, PR #12, exact
verified integration tree d4f66ed68b3bb4c40dfdae5244209ceca09c8e08.
PR #1–#11 integrated or closed as redundant; #11's separately committed
repair files were compared byte-for-byte with main. No model promotion.
Execution passed: frozen validation 46147803653, integrated ScenarioNet
46147803550 and BEV 46147803479. Validation matrix artifact 15265060750,
ZIP SHA-256 4bba0bfaca8487f936c7a57aea1fb2718a35d6aa70d5b49752fa986d1745be13,
CRC verified. 180 unique new procedural scenarios; 1080 rollouts.
All six arms, all three lineages, no runtime rule assists.

| metric | C0 | mixed300 |
|---|---:|---:|
| standard success | 274/300 | 287/300 |
| standard collision | 13/300 | 0/300 |
| standard offroad | 8/300 | 10/300 |
| interaction success | 179/240 | 200/240 |
| interaction collision | 33/240 | 16/240 |
| interaction offroad | 17/240 | 20/240 |
| interaction catastrophic | 50/240 | 36/240 |
| standard completion | 0.943968 | 0.962227 |
| interaction completion | 0.877533 | 0.901333 |
| standard lane absolute error m | 0.129919 | 0.130745 |
| interaction lane absolute error m | 0.192032 | 0.189802 |

Candidate improvement in paired scene-cluster bootstrap: standard success
+4.33 pp (95% interval 1.33–7.67), interaction +8.75 pp (3.75–13.75).
Candidate fails pooled and canonical absolute gates, including interaction
catastrophic and route completion. Preserve release 54000..54314 unopened.
The three historical Waymo example scenarios yielded zero successes
(base/curve/C0 0/9 each) and 9/8/9 collisions, respectively, on recorded
backgrounds, not an actual road collision probability. No cross-domain claim.
BEV remains exploratory, not camera perception. All negative experiments retained.

Frozen research model archive verified locally, 12 weights and CRC,
ZIP SHA-256 490b21fdc6e9fc3120b4e2638e84055eb9f5bb5bb4eceda828a7e901e15cda99.
Model bytes are intentionally not in source main. Archive and validation
report supplied to user. CI artifact links expire; preserve external copy.
Close R1 as a research increment with unmet targets, not as certified success.
SOTA-R1 proceeds under issue #13 on new disjoint domains.
