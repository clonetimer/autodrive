"""Phase 7: paired steering-only replication with no seed filtering."""
from r2_low_speed import audit_low_speed

REGRESSION = (58007, 58451, 58452)
NEW = (tuple(("dense_progress", s, .28, 10.) for s in range(58501, 58509))
       + tuple(("ramp_merge", s, .14, 9.) for s in range(58509, 58513)))


def breakdown(frames, attempts):
    """Use observation t through the last applied command, excluding recovery."""
    result = []
    for i, row in enumerate(attempts):
        start = row["selected"]
        end = next((row[k] for k in ("completed", "timeout_step", "cancelled_step")
                    if k in row), frames[-1]["step"])
        window = frames[start-1:end]
        if len(window) != end-start+1 or window[0]["step"] != start or window[-1]["step"] != end:
            raise ValueError("non-contiguous attempt")
        low = audit_low_speed(window)
        longest = current = 0
        for prev, frame in zip(window, window[1:]):
            meta = frame["lc3_pre_step"]["provenance"]
            if prev["ego"]["speed"] < .5 and meta.get("longitudinal_assist_applied") and (
                    not frame["hazard_response_pre_step"]["applied"] and abs(frame["action"][1]-.08)<1e-6):
                current += 1
                longest = max(current, longest)
            else:
                current = 0
        kind = "first" if not i else ("retry" if attempts[i-1]["outbound"] in
                                      ("timeout","cancelled") else "subsequent")
        result.append(dict(kind=kind, start=start, end=end, outcome=row["outbound"],
                           low=low, longest_ceiling_frames=longest))
    return result


def check_isolation(frames):
    for f in frames:
        p = f["lc3_pre_step"]["provenance"]
        c = p.get("coordination")
        if c and (c["mode"] not in ("steering_only","conditional") or c["original_pedal"] != c["planned_pedal"]
                  or abs(c["original_pedal"] - p["pre_hazard_longitudinal"]) > 1e-6):
            raise ValueError("unexpected pedal change in steering-only trial")
