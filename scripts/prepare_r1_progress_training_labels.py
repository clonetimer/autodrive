"""Verify accepted support audit, old training-only seed membership, and extract exact frozen weights."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from audit_r1_progress_training_support import archive, j, digest, SOURCE, BASE, GPL, FROZEN_ANCHORS, require
from r1_progress_training_label_contract import verify_roster

SUPPORT={"id":15317527798,"sha256":"3bf41550703a2199d08eb51ad758de689094ab0a27fddedf38b1b77c6fcbc1e1"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage",type=int,choices=(101,202,303),required=True)
    p.add_argument("--archives",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();a.archives.mkdir(parents=True,exist_ok=True);a.output.mkdir(parents=True,exist_ok=True)
    source=json.loads(SOURCE.read_text())
    with archive(SUPPORT,a.archives) as z:
        audit=j(z,"r1_progress_training_support.json")
    require(audit["schema"]=="r1_progress_training_support_audit_v1"
            and audit["status"]=="complete_read_only" and audit["source"]==source
            and audit["final_accessed"] is False and audit["new_training"] is False
            and audit["totals"]["bc"]["post_wait_samples"]==0
            and audit["totals"]["gpl"]["post_wait_nonpositive_base"]==8668
            and audit["totals"]["gpl"]["post_wait_nonpositive_to_positive_target"]==0,
            "accepted training support evidence mismatch")
    item=next(r for r in source["lineages"] if r["lineage"]==a.lineage)
    with archive(item["base"],a.archives) as z:
        base=z.read(BASE+"capability/model.pt");curve=z.read(BASE+"curve/curve_route_adapter.pt")
    with archive(item["gpl"],a.archives) as z:
        receipt=j(z,GPL+"result.json")
        require(receipt["split"]=="r1_train" and receipt["status"]=="training_complete_not_evaluated"
                and receipt["validation_accessed"] is False and receipt["release_accessed"] is False,
                "not original GPL training receipt")
        selection=verify_roster(receipt,audit)
        gpl=z.read(GPL+"iteration_2/adapter.pt")
    blobs=(base,curve,gpl);hashes=tuple(digest(x) for x in blobs)
    require(hashes==FROZEN_ANCHORS[a.lineage],"wrong original frozen weights")
    models=a.output/"models";models.mkdir(exist_ok=True)
    for name,blob in zip(("base.pt","curve.pt","longitudinal.pt"),blobs):
        (models/name).write_bytes(blob)
    # Use only dependency lock bytes from the exact accepted runtime archive, never scene data.
    roster=json.loads((SOURCE.parent/"r1_gpl_v43_p3_archive_sources.json").read_text())
    name=f"r1-gpl-v43-dev-{a.lineage}-v42-capability"
    lock_src=next(r for r in roster["evaluations"] if r["name"]==name)
    with archive(lock_src,a.archives) as z:
        lock=z.read("reports/runtime/pip-freeze.txt")
    (a.output/"pip-freeze.txt").write_bytes(lock)
    (a.output/"input_receipt.json").write_text(json.dumps(dict(schema="r1_progress_training_label_input_v1",
        lineage=a.lineage,support_artifact=SUPPORT,original_sources=item,model_sha256=list(hashes),
        selection=selection,runtime_lock_sha256=digest(lock),runtime_lock_source=lock_src,
        development_states_used=False,final_accessed=False),indent=2)+"\n")

if __name__=="__main__": main()
