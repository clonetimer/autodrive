"""Conservative ego-relative traffic geometry for lane-change diagnosis.

This module reports measured relative kinematics only. It does not decide that a
lane is legally available or recommend a lane change; adjacent lateral bands are
proxies until lane-connectivity and lane-boundary validation are added.
"""
from __future__ import annotations
import math


def diagnose_neighbors(ego: dict, traffic: list[dict], lane_width_m: float) -> dict:
    if not isinstance(lane_width_m,(int,float)) or not math.isfinite(lane_width_m) or lane_width_m<2.5:
        raise ValueError("lane width must be finite and >= 2.5 m")
    yaw=float(ego["yaw"]);c=math.cos(yaw);s=math.sin(yaw)
    ego_vx=float(ego["speed"])*c;ego_vy=float(ego["speed"])*s
    ego_lane_center_y=-float(ego.get("lane_offset_m",0.0))
    actors=[]
    for v in traffic:
        dx=float(v["x"])-float(ego["x"]);dy=float(v["y"])-float(ego["y"])
        rx=dx*c+dy*s;ry=-dx*s+dy*c
        ovx=float(v["speed"])*math.cos(float(v["yaw"]))
        ovy=float(v["speed"])*math.sin(float(v["yaw"]))
        rvx=(ovx-ego_vx)*c+(ovy-ego_vy)*s
        actors.append({"id":v["id"],"longitudinal_m":rx,"lateral_m":ry,
                       "relative_longitudinal_speed_mps":rvx,
                       "length_m":float(v["length"]),"speed_mps":float(v["speed"])})
    bands={}
    for side,name in ((1,"left"),(-1,"right")):
        center=ego_lane_center_y+side*lane_width_m
        candidates=[a for a in actors if abs(a["lateral_m"]-center)<=lane_width_m*.5]
        front=[a for a in candidates if a["longitudinal_m"]>0]
        rear=[a for a in candidates if a["longitudinal_m"]<=0]
        f=min(front,key=lambda a:a["longitudinal_m"],default=None)
        r=max(rear,key=lambda a:a["longitudinal_m"],default=None)
        def gap(a,front):
            if a is None:return None
            return max(0.0,abs(a["longitudinal_m"])-(float(ego["length"])+a["length_m"])*.5)
        fg=gap(f,True);rg=gap(r,False)
        # Use the already projected ego-frame relative velocity. Scalar speed
        # subtraction is only correct for perfectly parallel vehicles and can
        # hide closing motion on curves or during lane changes.
        fc=(-f["relative_longitudinal_speed_mps"]) if f else 0.0
        rc=(r["relative_longitudinal_speed_mps"]) if r else 0.0
        bands[name]={"classification":"adjacent_lateral_band_proxy",
            "observed_actor_count":len(candidates),
            "front_vehicle_id":f["id"] if f else None,"rear_vehicle_id":r["id"] if r else None,
            "front_gap_m":fg,"rear_gap_m":rg,
            "front_closing_speed_mps":fc if f else None,
            "rear_closing_speed_mps":rc if r else None,
            "front_ttc_s":fg/fc if fg is not None and fc>1e-6 else None,
            "rear_ttc_s":rg/rc if rg is not None and rc>1e-6 else None}
    return {"schema":"r1_adjacent_gap_proxy_v1","lane_width_m":float(lane_width_m),
            "ego_lane_center_lateral_m":ego_lane_center_y,"left":bands["left"],"right":bands["right"],
            "actors_in_ego_frame":actors,
            "limitations":["lateral bands are not proof of a connected/legal target lane",
                           "TTC is constant-velocity longitudinal projection, not a collision guarantee",
                           "no maneuver recommendation is produced"]}
