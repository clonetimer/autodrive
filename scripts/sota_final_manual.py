"""Manual final dispatch and strict collection, never grants its own approval."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil

from sota_final_checkpoint_audit import require
from sota_final_dispatch import build_dispatch, approval_request
from sota_final_execution_contract import collect, object_hash
from sota_final_stage_worker import (
    FINAL_APPROVAL_ENV, authorization_envelope, verify_authorization,
    read, write, trusted_plan, run_stage,
)

SECRET_ENV = "SOTA_R1_INDEPENDENT_AUTHORIZATION_SHA256"


def run_identity():
    run, attempt = os.environ.get("GITHUB_RUN_ID"), os.environ.get("GITHUB_RUN_ATTEMPT")
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and os.environ.get("GITHUB_REF") == "refs/heads/main"
            and run and run.isdecimal() and attempt and attempt.isdecimal(),
            "manual main workflow required")
    return {"run_id": run, "run_attempt": attempt}


def approved_record(plan, digest, identity):
    auth = authorization_envelope(plan)
    verify_authorization(plan, auth, digest)
    return dict(schema="sota_r1_workflow_approval_v1", **identity,
                authorization=auth, authorization_sha256=digest,
                dispatch_sha256=object_hash(build_dispatch(plan)))


def check_approval(plan, record, identity):
    require(record == approved_record(plan, record["authorization_sha256"], identity),
            "approval not bound to this run and dispatch")
    return record["authorization_sha256"]


def batch_record(plan, job, approved):
    return dict(schema="sota_r1_batch_execution_v1", status="complete",
                run_id=approved["run_id"], run_attempt=approved["run_attempt"],
                plan_sha256=object_hash(plan), dispatch_sha256=approved["dispatch_sha256"],
                authorization_sha256=approved["authorization_sha256"], job=job)


def execute_batch(plan, approved, job_id, output):
    digest = check_approval(plan, approved, run_identity())
    jobs = {j["job_id"]: j for j in build_dispatch(plan)["jobs"]}
    require(job_id in jobs, "unknown dispatch job")
    job = jobs[job_id]
    output.mkdir(parents=True, exist_ok=False)
    os.environ[FINAL_APPROVAL_ENV] = digest
    try:
        for stage in job["stage_ids"]:
            run_stage(plan, "final", job["arm_id"], output/"stages"/stage,
                      stage, approved["authorization"], digest)
    finally:
        os.environ.pop(FINAL_APPROVAL_ENV, None)
    write(output/"job.json", batch_record(plan, job, approved))


def collect_batches(plan, approved, directory, normalized, identity):
    digest = check_approval(plan, approved, identity)
    jobs = {j["job_id"]: j for j in build_dispatch(plan)["jobs"]}
    expected = {"sota-final-batch-"+key: job for key, job in jobs.items()}
    folders = {p.name: p for p in directory.iterdir()}
    require(set(folders) == set(expected) and all(p.is_dir() for p in folders.values()),
            "missing or extra batch artifacts")
    require(not normalized.exists(), "normalized directory already exists")
    # Validate all batch envelopes and folder coverage before moving anything.
    for name, job in expected.items():
        folder = folders[name]
        require({p.name for p in folder.iterdir()} == {"job.json", "stages"},
                "unexpected batch files")
        require(read(folder/"job.json") == batch_record(plan, job, approved),
                "batch binding mismatch")
        stages = {p.name: p for p in (folder/"stages").iterdir()}
        require(set(stages) == set(job["stage_ids"]) and all(p.is_dir() for p in stages.values()),
                "missing or extra batch stages")
    for name, job in expected.items():
        root = normalized/job["arm_id"]
        root.mkdir(parents=True, exist_ok=True)
        for stage in job["stage_ids"]:
            require(not (root/stage).exists(), "duplicate stage")
            shutil.move(str(folders[name]/"stages"/stage), str(root/stage))
    return collect(plan, normalized, digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--authorize", action="store_true")
    mode.add_argument("--batch")
    mode.add_argument("--collect", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--artifacts", type=Path)
    args = parser.parse_args()
    plan = trusted_plan()
    if args.plan:
        require(args.approval is None and args.artifacts is None, "plan-only inputs")
        dispatch = build_dispatch(plan)
        args.output.mkdir(parents=True, exist_ok=False)
        for name, value in (("plan.json", plan), ("dispatch.json", dispatch),
                            ("approval-request.json", approval_request(plan, dispatch))):
            write(args.output/name, value)
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                print("matrix="+json.dumps(dispatch["matrix"], separators=(",", ":")), file=f)
        print(json.dumps({k: dispatch[k] for k in
              ("source_tree", "plan_sha256", "planned_jobs", "planned_rollouts",
               "new_rollouts", "final_accessed", "final_authorized")}))
        print("proposal_only_sha256="+approval_request(plan, dispatch)["proposed_envelope_sha256"])
    elif args.authorize:
        require(args.approval is None and args.artifacts is None, "authorization inputs")
        # Never copy the proposal hash into the secret; it comes from the custodian.
        record = approved_record(plan, os.environ.get(SECRET_ENV), run_identity())
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write(args.output, record)
    elif args.batch:
        require(args.approval is not None and args.artifacts is None, "batch inputs")
        execute_batch(plan, read(args.approval), args.batch, args.output)
    else:
        require(args.approval is not None and args.artifacts is not None, "collector inputs")
        args.output.mkdir(parents=True, exist_ok=False)
        result = collect_batches(plan, read(args.approval), args.artifacts,
                                 args.output/"normalized", run_identity())
        write(args.output/"analysis.json", result)


if __name__ == "__main__":
    main()
