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

def _lane_id(lane):
    value=getattr(lane,"index",None)
    if value is None:return None
    if isinstance(value,(tuple,list)):return [str(x) for x in value]
    return [str(value)]


def diagnose_lane_topology(ego, traffic):
    """Read native MetaDrive reference-lane topology; never infer it from lateral bands."""
    navigation=getattr(ego,"navigation",None)
    if navigation is None or not hasattr(navigation,"current_ref_lanes"):
        return {"schema":"r1_native_lane_topology_v1","status":"unavailable",
                "reason":"MetaDrive navigation reference lanes are unavailable"}
    lanes=list(navigation.current_ref_lanes or [])
    ego_lane=getattr(ego,"lane",None)
    if not lanes or ego_lane not in lanes:
        return {"schema":"r1_native_lane_topology_v1","status":"unavailable",
                "reason":"ego lane is not present in current reference-lane roster"}
    current_index=lanes.index(ego_lane)
    next_ref=navigation.next_ref_lanes
    next_lanes=list(next_ref or [])
    road_network=getattr(getattr(navigation,"map",None),"road_network",None)
    def describe(lane,idx):
        connected=[]
        if next_ref is None:
            connection_known=True
            connected_to_next=None
        else:
            connection_known=road_network is not None and hasattr(road_network,"has_connection")
            if connection_known:
                for nxt in next_lanes:
                    try:
                        linked=bool(lane.is_previous_lane_of(nxt) or road_network.has_connection(lane.index,nxt.index))
                    except (AttributeError,TypeError,ValueError):
                        linked=False
                    if linked:connected.append(_lane_id(nxt))
                connected_to_next=bool(connected)
            else:
                connected_to_next=None
        assigned=[v for v in traffic if getattr(v,"lane",None) is lane]
        lane_id=_lane_id(lane)
        return {"reference_order_index":idx,"lane_id":lane_id,
                "lane_index":lane_id[-1] if lane_id else None,
                "connected_next_lane_ids":connected,"connected_to_next_route":connected_to_next,
                "connectivity_known":connection_known,
                "assigned_vehicle_count":len(assigned),
                "assigned_vehicle_ids":[str(getattr(v,"id","")) for v in assigned]}
    left=describe(lanes[current_index-1],current_index-1) if current_index>0 else None
    right=describe(lanes[current_index+1],current_index+1) if current_index+1<len(lanes) else None
    current=describe(ego_lane,current_index)
    return {"schema":"r1_native_lane_topology_v1","status":"available",
            "ordering_source":"MetaDrive IDMPolicy: current_ref_lanes index-1 is left; index+1 is right",
            "current_lane":current,"current_ref_lane_count":len(lanes),
            "left":left,"right":right,"next_ref_lane_ids":[_lane_id(x) for x in next_lanes],
            "route_end":next_ref is None,
            "limitations":["topology describes simulator route lanes, not a legal road-traffic certification",
                           "connectivity is unknown when MetaDrive road-network API is unavailable"]}
