"""Restore dependency constraints from the existing, byte-verified freeze.

Never changes the frozen runtime or grants execution authorization.
The stage worker still compares the entire actual pip freeze byte for byte.
"""
import argparse
import hashlib
from pathlib import Path
import re
import tempfile

from sota_final_checkpoint_audit import fetch, require
from sota_final_input_freeze import read_verified_zip

FREEZE = dict(artifact_id=15310590112, archive_sha256="b2300324956016292b1b93db6ff862cd34ba39901a5934148fd73a4407d1fa99")


def constraints(runtime):
    lock = runtime["pip_freeze"]
    require(hashlib.sha256(lock.encode()).hexdigest() == runtime["pip_freeze_sha256"],
            "frozen lock digest mismatch")
    rows = {}
    for line in lock.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^\s]+)", line)
        if match:
            name, version = match.groups()
        else:
            # The original local MetaDrive wheel is independently pinned by
            # SHA-256 and installed at the original path in both workflows.
            direct = re.fullmatch(r"([A-Za-z0-9_.-]+) @ file://.+/metadrive_simulator-0\.4\.3-py3-none-any\.whl(?:#sha256=[0-9a-f]{64})?", line)
            require(direct is not None and re.sub(r"[-_.]+", "-", direct.group(1)).lower() == "metadrive-simulator",
                    "unsupported frozen dependency reference: " + line)
            name, version = direct.group(1), "0.4.3"
        canonical = re.sub(r"[-_.]+", "-", name).lower()
        require(canonical not in rows, "duplicate dependency: " + canonical)
        rows[canonical] = version
    require(rows.get("metadrive-simulator") == "0.4.3" and rows.get("numpy") == "1.26.4"
            and rows.get("lxml") == "6.2.0", "unexpected original runtime pins")
    return "".join(f"{name}=={version}\n" for name, version in sorted(rows.items()))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"freeze.zip"
        fetch(FREEZE, path)
        frozen = read_verified_zip(path, FREEZE, "sota_final_input_pre_freeze.json")
    require(frozen["final_accessed"] is False and frozen["final_authorized"] is False,
            "expected original sealed freeze")
    runtime = frozen["runtime"]
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(constraints(runtime), encoding="utf-8")
    print("Original runtime SHA256:", runtime["pip_freeze_sha256"])


if __name__ == "__main__":
    main()
