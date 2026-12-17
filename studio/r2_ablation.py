"""Single-source veto trials. Shadow is always the unmodified cubic comparator."""
import math
from r2_window import lane_key, project

MODES = ("shadow", "target", "successor", "arc", "crossing", "dual", "coordinate", "steering_only", "support_only")
EXTRA = (("dense_progress", 58341, .36, 9.), ("dense_progress", 58342, .36, 9.),
         ("ramp_merge", 58343, .18, 9.), ("bottleneck_yield", 58344, .20, 9.),
         ("dense_progress", 58451, .28, 10.), ("dense_progress", 58452, .28, 10.),
         ("ramp_merge", 58453, .14, 10.), ("intersection_yield", 58454, .08, 9.))


def centerline(ego, traffic, observation, previous):
    """Only use the unique native successor and actors also seen on it last tick."""
    prior = (previous or {}).get("native_traffic_diagnostic", {}).get("native_traffic_lanes", [])
    identities = {x["vehicle_id"]: lane_key(x["lane_id"]) for x in prior}
    result = {}
    for side in ("left", "right"):
        obs = observation.get(side) or {}
        links = obs.get("connected_next_lane_ids")
        if not isinstance(links, list) or len(links) != 1 or not links[0]:
            continue
        key = lane_key(links[0])
        try:
            lane, = [v for v in ego.navigation.current_ref_lanes
                     if lane_key(v.index) == lane_key(obs.get("lane_id"))]
            nxt, = [v for v in ego.navigation.next_ref_lanes if lane_key(v.index) == key]
            if not lane.is_previous_lane_of(nxt):
                continue
            station = float(lane.local_coordinates(ego.position)[0])
            remaining = float(lane.length) - station
            if not 0 <= station <= lane.length:
                continue
            speed = float(ego.speed)*math.cos(ego.heading_theta-lane.heading_theta_at(station))
            rows = []
            for actor in traffic:
                if lane_key(getattr(getattr(actor, "lane", None), "index", None)) != key:
                    continue
                uid = str(actor.id)
                pos = float(nxt.local_coordinates(actor.position)[0])
                if not 0 <= pos <= nxt.length:
                    continue
                other = float(actor.speed)*math.cos(actor.heading_theta-nxt.heading_theta_at(pos))
                gap = remaining + pos - .5*(float(ego.LENGTH)+float(actor.LENGTH))
                if all(math.isfinite(x) for x in (gap, speed, other)):
                    rows.append(dict(id=uid, continuous=identities.get(uid)==key,
                                     gap_m=max(0.,gap), closing_mps=speed-other))
            result[side] = dict(target=obs["lane_id"], successor=links[0], actors=rows)
        except (ValueError, TypeError, AttributeError, IndexError, KeyError):
            continue
    return result


def triggers(info, window, frame, side, target):
    sources = {p["source"] for p in window["projections"] if p["blocked"]}
    flags = dict(target=bool(sources & {"front","rear"}), successor="successor" in sources,
                 crossing="crossing" in sources, dual=info["advice"]=="defer", arc=False)
    route = (frame.get("r2_centerline") or {}).get(side)
    checks = []
    if route and route["target"] == target and "duration_s" in window:
        for actor in route["actors"]:
            if not actor["continuous"]:
                continue
            check = project("front", actor["gap_m"], actor["closing_mps"], window["duration_s"])
            if check:
                flags["arc"] |= check["blocked"]
                checks.append(dict(check, id=actor["id"]))
    return sorted(k for k,v in flags.items() if v), checks
