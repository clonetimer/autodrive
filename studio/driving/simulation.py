"""MetaDrive closed loop used by Studio, the Windows smoke test and local validation."""

import random
from math import hypot
from statistics import mean

import cases_f23
import cases_h23

# Keep the traffic injection point used by the historical paired trials.
import flow_o23 as flow_k23
import route_f23
import route_g23
from planner_p23 import CorridorPlanner as CooperativePlanner, ShortPlanner
from retention import retention
from score_f23 import measure
from sensing import Sensing


def settings(request):
    seed, km = request["seed"], request["km"]
    index = cases_f23.FAMILIES.index(request["scene"])
    if km:
        return cases_h23.sample(random.Random(seed), index, km)
    return cases_f23.sample(random.Random(seed), index, False)


def planner_class(long, planner="P"):
    if planner == "P":
        return CooperativePlanner if long else ShortPlanner
    if planner == "Q":
        from planner_q23 import CorridorPlanner, ShortPlanner as ShortQ

        return CorridorPlanner if long else ShortQ
    if planner == "R":
        from planner_r23 import CorridorPlanner, ShortPlanner as ShortR

        return CorridorPlanner if long else ShortR
    raise ValueError("Unknown planner")


def drive(seed, p, consumer=None, *, planner="P"):
    long = "start_position" in p
    controller = planner_class(long, planner)
    traffic = flow_k23
    if planner == "R" and long:
        import flow_r23 as traffic
    env, road = route_g23.world(seed, p, traffic) if long else route_f23.world(seed, p)
    try:
        road["goal_lane"] = p["goal_lane"]
        road["goal_s"] = (
            road["finish"] - p["goal_buffer"] if p["goal_lane"] is not None else None
        )
        if abs(road["finish"] - p["expected_m"]) > 0.02:
            raise ValueError("Route length mismatch")
        plan = controller.from_map(road)
        if long:
            plan.road = route_g23.CorridorRoad(road)
        observer = Sensing(seed, p["lagged"])
        tm = env.engine.traffic_manager
        actors = list(tm._traffic_vehicles)
        ego = env.agent
        rows, bad, predictions, npc = [], [], [], set()
        event_count = 0
        if consumer:
            consumer.open(road)
        for i in range(p["steps"]):
            now = [
                [
                    float(a.position[0]),
                    float(a.position[1]),
                    float(a.speed),
                    float(a.heading_theta),
                ]
                for a in actors
            ]
            q = plan.frame(
                i,
                *map(float, ego.position),
                float(ego.heading_theta),
                float(ego.speed),
                observer.read(now),
            )
            if observer.delayed:
                q[9] = [
                    [s - q[0], d, v, x, y, h]
                    for x, y, v, h in now
                    for s, d, _, _ in [plan.road.locate(x, y)]
                ]
            rows.append(q)
            indications = [
                [j, t.destination, round(t.evidence, 4)]
                for j, t in enumerate(plan.intents)
                if t.evidence >= 0.2 and t.destination != t.lane
            ]
            predictions.append(indications)
            if consumer:
                consumer.step(
                    i, q, plan.lane, indications, plan.events[event_count:], plan.flags
                )
                event_count = len(plan.events)
            _, _, term, trunc, info = env.step([q[5], q[2]])
            bad.extend(
                key
                for key in (
                    "crash_vehicle",
                    "crash_object",
                    "crash_human",
                    "crash_sidewalk",
                    "out_of_road",
                )
                if info.get(key)
            )
            npc.update(j for j, a in enumerate(actors) if a.crash_vehicle)
            if tm._traffic_vehicles != actors:
                bad.append("lost_actor")
            if term or trunc:
                bad.append("terminated")
            if bad or q[0] >= road["finish"]:
                break
        data = dict(
            seed=seed,
            params=p,
            route=road,
            rows=rows,
            bad=bad,
            npc=sorted(npc),
            responses=[a.responses for a in actors],
            events=plan.events,
            predictions=predictions,
        )
        if long:
            data["flow_events"] = tm.flow_events
    finally:
        env.close()
    data["metrics"] = evaluate(data)
    return data


def evaluate(data):
    p, rows = data["params"], data["rows"]
    m = measure(data)
    m.update(bad=data["bad"], npc=data["npc"])
    if p["stops"]:
        holds = retention(dict(data, metrics=m))
        m["retention"] = holds
        m["checks"]["retention"] = len(holds) == len(p["stops"]) and all(
            a["ok"] for a in holds
        )
    # Match direction, vehicle and observed line crossing. A sustained indication
    # in the preceding two seconds counts once, even on repeated observations.
    lanes = [o["lane"] for o in p["traffic"]]
    changed, intent = [], {}
    density = [[], [], []]
    late = [0, 0, 0]
    for i, row in enumerate(rows):
        part = max(0, min(2, int(row[0] * 3 / data["route"]["finish"])))
        density[part].append(sum(abs(car[0]) < 60 for car in row[9]))
        for j, (_, offset, *_) in enumerate(row[9]):
            lane = round(-offset / 3.5)
            if lane != lanes[j]:
                warning = intent.get((j, lane))
                lead = (
                    (i - warning[0]) / 10 if warning and i - warning[1] <= 4 else None
                )
                changed.append([i, j, lane, lead])
                if i >= 850:
                    late[part] += 1
                lanes[j] = lane
        for j, target, score in data["predictions"][i]:
            old = intent.get((j, target))
            start = old[0] if old and i - old[1] <= 3 else i
            intent[j, target] = (max(i - 19, start), i)
    m["warnings"] = changed
    m["near_thirds"] = [mean(t) if t else 0 for t in density]
    m["dynamic_thirds"] = late
    m["checks"]["continuity"] = all(
        hypot(a[10] - b[10], a[11] - b[11]) < 2.0 for a, b in zip(rows, rows[1:])
    )
    m["ok"] = all(m["checks"].values())
    return m
