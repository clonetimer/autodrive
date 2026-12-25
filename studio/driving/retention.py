"""Measure displacement across the *entire* queue hold."""


def retention(d):
    # Relate the beginning of the first sustained standstill to the actual
    # motion before the direct leader is commanded to restart.
    rows = d["rows"]
    windows = d["params"]["stops"]
    marks = d["metrics"]["stops"]
    details = []
    for begin, end in windows:
        tick = next((i for i, j, k in marks if begin <= i < end), None)
        record = dict(
            begin=begin, end=end, first=tick, drift_m=None, peak_speed=None, ok=False
        )
        if tick is not None and end < len(rows):
            span = rows[tick : end + 1]
            record["drift_m"] = max(abs(q[0] - span[0][0]) for q in span)
            record["peak_speed"] = max(q[1] for q in span)
            record["ok"] = record["drift_m"] <= 0.30 and record["peak_speed"] <= 0.35
        details.append(record)
    return details
