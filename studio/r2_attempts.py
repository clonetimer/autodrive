"""Read-only attempt breakdown for audited Stage B replay ZIPs."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile


def attempts(events):
    rows = []
    previous = -1
    for event in events:
        step = event["step"]
        if step <= previous:
            raise ValueError("unordered transitions")
        previous = step
        reason = event["reason"]
        if reason == "lc2_candidate_selected":
            rows.append(dict(selected=step, outbound="incomplete", return_status="none"))
            continue
        if (event.get("from") in ("change_left", "change_right") and event.get("to") == "keep"
                and reason != "target_lane_stable_completion"):
            if not rows or rows[-1]["outbound"] != "incomplete":
                raise ValueError("unexpected cancellation")
            rows[-1].update(outbound="cancelled", cancelled_step=step, cancel_reason=reason)
            continue
        if reason not in {"maneuver_timeout", "target_lane_stable_completion",
                          "lc2_return_candidate_selected", "returned_to_origin_lane"}:
            continue
        if not rows:
            raise ValueError("missing outbound selection")
        row = rows[-1]
        if reason == "maneuver_timeout":
            if row["return_status"] == "active":
                row["return_status"] = "timeout"
            elif row["outbound"] == "incomplete":
                row["outbound"] = "timeout"
            else:
                raise ValueError("unexpected timeout")
            row["timeout_step"] = step
        elif reason == "lc2_return_candidate_selected":
            if row["outbound"] != "stable":
                raise ValueError("return without stable outbound")
            row["return_status"] = "active"
            row["return_selected"] = step
        else:
            if event["stable_frames"] < 8:
                raise ValueError("short hold")
            if reason == "target_lane_stable_completion":
                if row["outbound"] != "incomplete":
                    raise ValueError("unexpected completion")
                row.update(outbound="stable", completed=step)
            elif row["return_status"] == "active":
                row.update(return_status="stable", returned=step)
            else:
                row["recovery"] = step
    return rows


def report(path):
    with ZipFile(path) as archive:
        data = json.loads(archive.read("studio_runs/directional-paired/unified_reference.json"))
    results = []
    for direction in ("left", "right"):
        for arm in ("primary", "probe"):
            source = data["directions"][direction][arm]
            rows = attempts(source["transitions"])
            if (sum(r["return_status"] == "stable" for r in rows)
                    != source["verified_stable_returns"]):
                raise ValueError("return count differs from replay audit")
            results.append(dict(direction=direction, arm=arm, scene=source["scene"],
                                seed=source["seed"], attempts=rows,
                                clear_steps=source["clear_return_steps"]))
    with path.open("rb") as stream:
        hasher = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1048576), b""):
            hasher.update(chunk)
        digest = hasher.hexdigest()
    return dict(sha256=digest, scope="exploratory only", results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    print(json.dumps(report(parser.parse_args().zip), indent=2))
