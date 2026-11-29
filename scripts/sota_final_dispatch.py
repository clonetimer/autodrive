"""Sealed final dispatch preflight. Enumerates jobs; never starts a simulator.

Three stage batches per model keep the complete paired experiment within a
single 225-job GitHub matrix (256 limit). Proposal digests are not authorization.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from sota_final_checkpoint_audit import BUDGETS, METHODS, SEEDS, require
from sota_final_execution_contract import object_hash
from sota_final_protocol import build_manifest
from sota_final_stage_worker import authorization_envelope, trusted_plan, write


def build_dispatch(plan):
    manifest = build_manifest()
    require(plan["schema"] == "sota_r1_execution_contract_v1"
            and plan["manifest"] == manifest
            and plan["manifest_sha256"] == object_hash(manifest), "manifest mismatch")
    require(plan["final_accessed"] is False and plan["final_authorized"] is False
            and plan["new_rollouts"] == 0, "expected sealed plan")
    require((plan["planned_arms"], plan["planned_stage_jobs"], plan["planned_rollouts"])
            == (75, 675, 45000), "wrong plan counts")
    expected = {(m, b, s) for m in METHODS for b in BUDGETS for s in SEEDS}
    expected |= {("r1", None, s) for s in SEEDS}
    arms = plan["arms"]
    require(len(arms) == len(expected) and
            {(a["method"], a["budget"], a["lineage"]) for a in arms} == expected,
            "wrong arm roster")
    specs = [s for suite in ("capability", "interaction")
             for s in manifest[suite]["stages"]]
    jobs = []
    for arm in sorted(arms, key=lambda a: (a["method"], a["budget"] or 0, a["lineage"])):
        arm_id = f"{arm['method']}-{arm['budget'] or 'frozen'}-{arm['lineage']}"
        require(arm["arm_id"] == arm_id
                and arm["candidate_sha256"] == object_hash(arm["candidate"]),
                "arm identity mismatch")
        expected_stages = [dict(stage_id=f"{arm_id}--{s['name']}", spec=s,
                                spec_sha256=object_hash(s)) for s in specs]
        require(arm["stages"] == expected_stages, "stage binding mismatch")
        for batch in range(3):
            stages = expected_stages[3*batch:3*(batch+1)]
            jobs.append(dict(job_id=f"{arm_id}--batch-{batch+1}", arm_id=arm_id,
                             batch=batch+1, stage_ids=[s["stage_id"] for s in stages],
                             stage_spec_sha256=[s["spec_sha256"] for s in stages],
                             planned_rollouts=sum(len(s["spec"]["seeds"]) for s in stages)))
    stage_ids = [s for j in jobs for s in j["stage_ids"]]
    require(len(jobs) == len({j["job_id"] for j in jobs}) == 225
            and len(stage_ids) == len(set(stage_ids)) == 675
            and sum(j["planned_rollouts"] for j in jobs) == 45000,
            "dispatch coverage mismatch")
    return dict(schema="sota_r1_final_dispatch_preflight_v1",
                plan_sha256=object_hash(plan), source_tree=plan["source_tree"],
                runtime_sha256=plan["runtime"]["pip_freeze_sha256"],
                manifest_sha256=plan["manifest_sha256"],
                jobs=jobs, matrix={"include": [{"job_id": j["job_id"]} for j in jobs]},
                planned_jobs=225, planned_stage_jobs=675, planned_rollouts=45000,
                final_accessed=False, final_authorized=False, new_rollouts=0)


def approval_request(plan, dispatch):
    require(dispatch == build_dispatch(plan), "dispatch binding mismatch")
    envelope = authorization_envelope(plan)
    return dict(schema="sota_r1_final_approval_request_v1",
                status="proposal_only_not_authorized",
                proposed_envelope=envelope, proposed_envelope_sha256=object_hash(envelope),
                dispatch_sha256=object_hash(dispatch),
                independent_authorization_sha256=None, final_authorized=False,
                final_accessed=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan-only", required=True, action="store_true")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    plan = trusted_plan()
    dispatch = build_dispatch(plan)
    request = approval_request(plan, dispatch)
    args.output.mkdir(parents=True, exist_ok=False)
    for name, obj in (("plan.json", plan), ("dispatch.json", dispatch),
                      ("approval-request.json", request)):
        write(args.output/name, obj)
    print(json.dumps({k: dispatch[k] for k in ("source_tree", "plan_sha256",
          "planned_jobs", "planned_stage_jobs", "planned_rollouts",
          "new_rollouts", "final_accessed", "final_authorized")}))
    print("dispatch_sha256=" + object_hash(dispatch))
    print("proposal_only_sha256=" + request["proposed_envelope_sha256"])


if __name__ == "__main__":
    main()
