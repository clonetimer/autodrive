"""Native three-lane PGMap corridors with closed-loop traffic at 10 Hz.

Only the traffic policies know their own schedules. Every vehicle moves by
steering and pedal commands. No prescribed positions after initial spawn.
"""

import logging
from math import atan, atan2, ceil, radians, remainder, sin, sqrt, tau

from planner_a23 import clip, profile
from route_e23 import OFFSET, WIDTH, Road, _layout, _read, _spawn


def reference(script, tick):
    """Desired lateral offset, velocity, acceleration and free-flow speed."""
    d = -WIDTH * script["lane"]
    rate = acc = 0.0
    for start, lane, duration in script.get("moves", ()):
        if tick < start:
            break
        dst = -WIDTH * lane
        if tick < start + duration:
            pos, vel, accel = profile((tick - start) / duration)
            dt = duration * 0.1
            rate, acc = (dst - d) * vel / dt, (dst - d) * accel / dt**2
            d += (dst - d) * pos
            break
        d = dst
    speed = script["v"]
    for start, target in script.get("speeds", ()):
        if tick < start:
            break
        speed = target
    return d, rate, acc, speed


def command(road, state, ref, surrounding):
    """Track the nominal path while reacting to actual same-corridor traffic."""
    s, d, h, v = state
    offset, rate, lateral_acc, goal = ref
    kff = road.avg_curvature(s - 0.035 * v, max(1.5, 0.36 * v), d)
    slope = atan2(rate, max(2.5, v))
    turn = atan(2.05 * (kff + lateral_acc / max(25.0, v * v)))
    steer = clip((turn + 1.08 * (slope - h) + 0.21 * (offset - d)) / 0.7, -0.48, 0.48)
    # Never approach the end of the physical map at speed, even when the
    # ego is held in a stop-and-go queue well behind fast through traffic.
    goal = min(goal, sqrt(max(0.0, 4 * (road.edges[-1] - s - 28))))
    for a, b, k in road.geometry:
        if k and s < b:
            goal = min(
                goal, sqrt(2.7 * abs(1 / k - d) + 4 * max(0.0, a - s - 0.65 * v))
            )
    pedal = clip((goal - v) * 0.40, -0.72, 0.75)
    adjusted = pedal
    for lead_s, lead_d, lead_h, u in surrounding:
        ds = lead_s - s
        if ds <= 0 or ds > 55:
            continue
        # Treat the swept area of a vehicle beginning a lane change as
        # occupied. A driver does not see other participants' schedules.
        lateral = lead_d - d
        future = lateral + 0.75 * (u * sin(lead_h) - v * sin(h))
        if abs(lateral) > 2.25 and (abs(future) > 2.25 or abs(lateral) > 3.35):
            continue
        gap = ds * (1 - d * road.pose(s)[3])
        follow = max(0.0, u + 0.45 * (gap - 8.0 - 0.95 * v))
        adjusted = min(adjusted, clip((follow - v) * 0.38, -0.75, 0.75))
        # Avoid asymptotic creeping into a queue that has come to rest.
        # Resume the ordinary gap controller once the leader starts moving.
        if u < 0.08 and v < 0.8 and gap < 11.5:
            adjusted = min(adjusted, -0.12 if v > 0.025 else 0.0)
        if gap < 6.0 + max(0.0, v * v - u * u) / 11 and v > u:
            adjusted = min(adjusted, -0.78)
    return [steer, adjusted], adjusted < pedal - 1.0e-6


def blocks_for(p):
    blocks = _layout(dict(p, layout="plain"))
    # The E helper takes radii for an outer lane of a two-lane road.
    # Restore the requested lane-zero radius with three native lanes.
    for block, (radius, angle, tangent) in zip(blocks[1:], p["arcs"]):
        if abs(radius) <= 3 * WIDTH:
            raise ValueError("Invalid curve radius")
        block["radius"] = abs(radius + 2 * WIDTH)
    # Append enough road that faster actors normally remain in motion.
    length = (
        p["approach"]
        + sum(abs(r) * radians(a) for r, a, _ in p["arcs"])
        + sum(t for _, _, t in p["arcs"][:-1])
    )
    runout = max(0.0, p["steps"] * 0.1 * 12.0 + 190.0 - length - 800)
    blocks.extend(
        {"id": "S", "pre_block_socket_index": 0, "length": 80.0}
        for _ in range(ceil(runout / 80.0))
    )
    return blocks


def observe(road, obj):
    s, d, h, _ = road.locate(*obj.position)
    return (s, d, remainder(float(obj.heading_theta) - h, tau), float(obj.speed))


def world(seed, p):
    from metadrive import MetaDriveEnv
    from metadrive.component.map.pg_map import MapGenerateMethod
    from metadrive.component.vehicle.vehicle_type import TrafficDefaultVehicle
    from metadrive.constants import DEFAULT_AGENT
    from metadrive.manager.traffic_manager import PGTrafficManager
    from metadrive.policy.base_policy import BasePolicy

    blocks = blocks_for(p)
    names = [b["id"] for b in blocks[1:]]
    cfg = dict(use_render=False, image_observation=False, start_seed=0,
               log_level=logging.ERROR, truncate_as_terminate=False, out_of_road_done=True,
               vehicle_config=dict(lidar=dict(num_lasers=72, distance=50, num_others=4)))
    cfg.update(
        map=3,
        num_scenarios=max(seed + 1, 100000),
        horizon=p["steps"] + 5,
        physics_world_step_size=0.05,
        decision_repeat=2,
        map_region_size=2048,
        map_config={
            "type": MapGenerateMethod.PG_MAP_FILE,
            "config": blocks,
            "lane_num": 3,
            "lane_width": WIDTH,
            "start_position": [-680.0, 0.0],
            "exit_length": 10.0 + OFFSET + p["approach"],
        },
        traffic_density=0.0,
        random_spawn_lane_index=False,
        agent_configs={
            DEFAULT_AGENT: {
                "spawn_lane_index": (">>", ">>>", p["lane"]),
                "spawn_longitude": OFFSET,
                "spawn_velocity": [p["ego_v"], 0.0],
            }
        },
    )

    class Script(BasePolicy):
        def act(self, *args, **kw):
            car = self.control_object
            tm = car.parent_tm
            tick = self.engine.episode_step - 1
            if tick != tm.cache_tick:
                ego = tm.engine.agent_manager.active_agents[DEFAULT_AGENT]
                tm.observed = {
                    o: observe(tm.road, o) for o in [ego, *tm._traffic_vehicles]
                }
                tm.cache_tick = tick
            cmd, reaction = command(
                tm.road,
                tm.observed[car],
                reference(car.script, tick),
                tm.observed.values(),
            )
            car.responses += int(reaction)
            return cmd

    original = PGTrafficManager.reset

    def reset(tm):
        original(tm)
        net = tm.engine.current_map.road_network
        route, edges = _read(net, dict(p, layout="plain"), names)
        tm.corridor = route
        tm.road = Road(route)
        tm.cache_tick = None
        for actor in p["traffic"]:
            cf = dict(tm.engine.global_config["traffic_vehicle_config"])
            cf.update(_spawn(tm.road, edges, net, actor))
            car = tm.spawn_object(TrafficDefaultVehicle, vehicle_config=cf)
            car.script = actor
            car.parent_tm = tm
            car.responses = 0
            tm.add_policy(car.id, Script, car, tm.generate_seed())
            tm._traffic_vehicles.append(car)

    env = None
    PGTrafficManager.reset = reset
    try:
        env = MetaDriveEnv(cfg)
        env.reset(seed=seed)
        tm = env.engine.traffic_manager
        if len(tm._traffic_vehicles) != len(p["traffic"]):
            raise RuntimeError("Unexpected traffic count")
        for car, spec in zip(
            [env.agent, *tm._traffic_vehicles],
            [{"lane": p["lane"], "dx": 0}, *p["traffic"]],
        ):
            s, d, _, _ = observe(tm.road, car)
            if abs(s - spec["dx"]) > 0.02 or abs(d + WIDTH * spec["lane"]) > 0.02:
                raise ValueError(f"Spawn mismatch {s:.3f}/{d:.3f} vs {spec}")
        return env, tm.corridor
    except BaseException:
        if env is not None:
            env.close()
        raise
    finally:
        PGTrafficManager.reset = original
