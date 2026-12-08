# R1.5 straight-road steering response v1 — spawn topology finding

Run: 48019620299  
Artifact: 16149133733  
ZIP SHA-256: `0bfcccf908446f9962b872184000b5eab365890986edbf2896acb8b0cbb2b565`.

The topology receipt for all six probes is identical:
- navigation reference lane count: 3;
- initial ego route lane index: 0;
- left adjacent lane index: absent (`null`);
- right adjacent lane index: 1;
- initial lane-local lateral coordinate: 0.0 m;
- initial vehicle heading and lane heading: 0 rad.

Therefore the straight-road v1 probe was run from the outermost route lane, not the center lane. The positive-steering direction pointed toward the road boundary; the negative-steering direction pointed inward. This is a confirmed boundary-condition confound for the observed directional asymmetry.

The v1 response values and early off-road outcomes remain valid records of that boundary-lane setup, but cannot be interpreted as symmetric actuator response or universal steering asymmetry. No universal steering-sign change is justified.

A separate central-lane diagnostic v1 now explicitly sets MetaDrive agent spawn lane index 1, disables random spawn-lane selection, and hard-fails unless the runtime reports exactly three route lanes with ego index 1 and both adjacent lanes (0 and 2). It preserves the same seed 59103, map, action amplitudes, warmup, longitudinal command and 48-step budget. This isolates spawn topology without changing gains or thresholds.

New central-lane run: 48025542965, currently running. P1 contract and installed-product workflows are also running; product acceptance jobs are currently skipped, so no product acceptance is claimed.