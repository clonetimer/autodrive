"""Conservative ego-relative traffic geometry for lane-change diagnosis.

This module reports measured relative kinematics only. It does not decide that a
lane is legally available or recommend a lane change; adjacent lateral bands are
proxies until lane-connectivity and lane-boundary validation are added.
"""
from __future__ import annotations
import math


class DynamicCutInMonitor:
    """Shadow-only actor trajectory monitor for adjacent-lane cut-in forensics.

    It reports time-to-lateral-overlap and time-to-longitudinal-overlap from
    consecutive snapshots. It never changes an action or labels a maneuver safe.
    """
    def __init__(self):
        self.previous={}

    def reset(self):
        self.previous={}

    def update(self, ego, traffic, ego_lane_id, actor_lane_ids, dt):
        if type(dt) not in (int,float) or not math.isfinite(dt) or dt<=0:
            raise ValueError("cut-in monitor dt must be positive")
        ego_yaw=float(ego["yaw"]);c=math.cos(ego_yaw);s=math.sin(ego_yaw)
        ego_half_w=float(ego["width"])*0.5
        ego_half_l=float(ego["length"])*0.5
        ego_lane_ord=(ego_lane_id[-1] if isinstance(ego_lane_id,(list,tuple)) and ego_lane_id else None)
        records=[]
        current={}
        for actor in traffic:
            actor_id=actor["id"]
            dx=float(actor["x"])-float(ego["x"])
            dy=float(actor["y"])-float(ego["y"])
            longitudinal=dx*c+dy*s
            lateral=-dx*s+dy*c
            rel_yaw=float(actor["yaw"])-ego_yaw
            cr=abs(math.cos(rel_yaw));sr=abs(math.sin(rel_yaw))
            actor_half_l=float(actor["length"])*0.5
            actor_half_w=float(actor["width"])*0.5
            actor_lat_extent=sr*actor_half_l+cr*actor_half_w
            actor_long_extent=cr*actor_half_l+sr*actor_half_w
            lateral_clearance=max(0.0,abs(lateral)-ego_half_w-actor_lat_extent)
            longitudinal_clearance=max(0.0,abs(longitudinal)-ego_half_l-actor_long_extent)
            old=self.previous.get(actor_id)
            lateral_closing=None;longitudinal_closing=None
            t_lat=None;t_long=None
            if old is not None:
                lateral_closing=(abs(old["lateral"])-abs(lateral))/dt
                longitudinal_closing=(old["longitudinal"]-longitudinal)/dt
                if lateral_closing>1e-6:
                    t_lat=lateral_clearance/lateral_closing
                if longitudinal>0 and longitudinal_closing>1e-6:
                    t_long=longitudinal_clearance/longitudinal_closing
            lane_id=actor_lane_ids.get(actor_id)
            lane_ord=lane_id[-1] if isinstance(lane_id,(list,tuple)) and lane_id else None
            adjacent=(type(lane_ord) is int and type(ego_lane_ord) is int
                      and abs(lane_ord-ego_lane_ord)==1)
            records.append({
                "vehicle_id":actor_id,"lane_id":lane_id,"adjacent_lane_ordinal":adjacent,
                "longitudinal_m":longitudinal,"lateral_m":lateral,
                "lateral_clearance_m":lateral_clearance,
                "longitudinal_clearance_m":longitudinal_clearance,
                "lateral_closing_speed_mps":lateral_closing,
                "longitudinal_closing_speed_mps":longitudinal_closing,
                "time_to_lateral_overlap_s":t_lat,
                "time_to_longitudinal_overlap_s":t_long,
                "ego_lane_ordinal":ego_lane_ord,
            })
            current[actor_id]={"lateral":lateral,"longitudinal":longitudinal}
        self.previous=current
        records.sort(key=lambda r:(
            float("inf") if r["time_to_lateral_overlap_s"] is None else r["time_to_lateral_overlap_s"],
            float("inf") if r["time_to_longitudinal_overlap_s"] is None else r["time_to_longitudinal_overlap_s"]))
        return {"schema":"r1_dynamic_cut_in_shadow_v1",
                "classification":"shadow_diagnostic_not_safety_supervisor",
                "actors":records,
                "limitations":["constant one-step relative-motion projection",
                               "not a collision guarantee or safety controller",
                               "lane ordinal adjacency is diagnostic only"]}


def diagnose_collision_geometry(ego: dict, traffic: list[dict]) -> dict:
    """Approximate oriented-rectangle separation in the ego body frame.

    This is forensic geometry only, not a replacement for MetaDrive contact
    events or a safety-certified collision predictor.
    """
    yaw=float(ego["yaw"]);c=math.cos(yaw);s=math.sin(yaw)
    actors=[]
    for v in traffic:
        dx=float(v["x"])-float(ego["x"]);dy=float(v["y"])-float(ego["y"])
        longitudinal=dx*c+dy*s
        lateral=-dx*s+dy*c
        relative_yaw=float(v["yaw"])-yaw
        cr=abs(math.cos(relative_yaw));sr=abs(math.sin(relative_yaw))
        ego_half_l=float(ego["length"])*0.5
        ego_half_w=float(ego["width"])*0.5
        actor_half_l=float(v["length"])*0.5
        actor_half_w=float(v["width"])*0.5
        actor_extent_l=cr*actor_half_l+sr*actor_half_w
        actor_extent_w=sr*actor_half_l+cr*actor_half_w
        longitudinal_gap=max(0.0,abs(longitudinal)-ego_half_l-actor_extent_l)
        lateral_gap=max(0.0,abs(lateral)-ego_half_w-actor_extent_w)
        actors.append({
            "vehicle_id":v["id"],"longitudinal_m":longitudinal,"lateral_m":lateral,
            "relative_yaw_rad":relative_yaw,
            "longitudinal_separation_m":longitudinal_gap,
            "lateral_separation_m":lateral_gap,
            "rectangles_overlap_in_ego_frame":longitudinal_gap==0.0 and lateral_gap==0.0,
            "relative_speed_mps":float(v["speed"])-float(ego["speed"]),
        })
    actors.sort(key=lambda x:(x["longitudinal_separation_m"]**2+x["lateral_separation_m"]**2,
                              abs(x["longitudinal_m"]),abs(x["lateral_m"])))
    return {"schema":"r1_collision_geometry_forensics_v1",
            "classification":"approximate_obb_screen_not_contact_authority",
            "overlap_candidates":[x for x in actors if x["rectangles_overlap_in_ego_frame"]],
            "nearest_actors":actors[:5]}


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


def _same_lane(left, right):
    """Compare native lane identity by stable road-network index, not Python object identity.

    MetaDrive may expose equivalent lane wrappers through a vehicle and the
    navigation reference-lane roster. Those wrappers need not be object-identical.
    """
    left_id=_lane_id(left)
    right_id=_lane_id(right)
    return left_id is not None and left_id==right_id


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
            route_connectivity_known=True
            lane_successor_connectivity_known=False
            connected_to_next=None
        else:
            route_connectivity_known=road_network is not None and hasattr(road_network,"has_connection")
            lane_successor_connectivity_known=callable(getattr(lane,"is_previous_lane_of",None))
            route_connected=False
            for nxt in next_lanes:
                # MetaDrive's is_previous_lane_of compares lane-end to lane-start
                # geometry and therefore identifies a lane-level successor.
                # road_network.has_connection is only road-level connectivity;
                # using it to populate lane IDs creates an all-to-all false map.
                if lane_successor_connectivity_known:
                    try:
                        if lane.is_previous_lane_of(nxt):
                            connected.append(_lane_id(nxt))
                    except (AttributeError,TypeError,ValueError):
                        lane_successor_connectivity_known=False
                        connected=[]
                if route_connectivity_known:
                    try:
                        route_connected=route_connected or bool(
                            road_network.has_connection(lane.index,nxt.index))
                    except (AttributeError,TypeError,ValueError):
                        route_connectivity_known=False
            if route_connectivity_known:
                connected_to_next=route_connected
            elif lane_successor_connectivity_known:
                connected_to_next=bool(connected)
            else:
                connected_to_next=None
        connection_known=route_connectivity_known or lane_successor_connectivity_known
        assigned=[v for v in traffic if _same_lane(getattr(v,"lane",None),lane)]
        lane_id=_lane_id(lane)
        return {"reference_order_index":idx,"lane_id":lane_id,
                "lane_index":lane_id[-1] if lane_id else None,
                "connected_next_lane_ids":connected if lane_successor_connectivity_known else None,
                "lane_successor_connectivity_known":lane_successor_connectivity_known,
                "connected_to_next_route":connected_to_next,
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
                           "road-level connectivity does not identify a specific successor lane",
            "lane-level successor IDs require MetaDrive geometric previous-lane continuity"]}


def _lane_local_neighbor_state(ego, traffic, lane):
    """Project same-lane actors into the candidate lane's native longitudinal axis."""
    if lane is None:
        return {"status":"no_candidate_lane","lane_id":None,"front":None,"rear":None}
    try:
        ego_s,_=lane.local_coordinates(ego.position)
        lane_heading=float(lane.heading_theta_at(ego_s))
        import math
        ego_speed=float(ego.speed)*math.cos(float(ego.heading_theta)-lane_heading)
        actors=[]
        for actor in traffic:
            if not _same_lane(getattr(actor,"lane",None),lane):
                continue
            actor_s,_=lane.local_coordinates(actor.position)
            actor_heading=float(actor.heading_theta)
            actor_speed=float(actor.speed)*math.cos(actor_heading-lane_heading)
            delta=float(actor_s)-float(ego_s)
            actors.append({"id":str(actor.id),"delta_s_m":delta,
                           "speed_along_lane_mps":actor_speed,
                           "length_m":float(actor.LENGTH if hasattr(actor,"LENGTH") else actor.length)})
        front=min((a for a in actors if a["delta_s_m"]>0),key=lambda a:a["delta_s_m"],default=None)
        rear=max((a for a in actors if a["delta_s_m"]<=0),key=lambda a:a["delta_s_m"],default=None)
        def pack(actor,front_side):
            if actor is None:return None
            gap=max(0.0,abs(actor["delta_s_m"])-(float(ego.LENGTH if hasattr(ego,"LENGTH") else ego.length)+actor["length_m"])*0.5)
            closing=(ego_speed-actor["speed_along_lane_mps"]) if front_side else (actor["speed_along_lane_mps"]-ego_speed)
            return {"vehicle_id":actor["id"],"net_gap_m":gap,
                    "vehicle_speed_along_lane_mps":actor["speed_along_lane_mps"],
                    "closing_speed_mps":closing,
                    "ttc_s":gap/closing if closing>1e-6 else None}
        return {"status":"measured","lane_id":_lane_id(lane),
                "ego_speed_along_lane_mps":ego_speed,
                "observed_same_lane_actor_count":len(actors),
                "front":pack(front,True),"rear":pack(rear,False),
                "limitations":["only actors assigned to this exact native lane are included",
                               "lane-local constant-speed TTC is a diagnostic projection, not a safety guarantee"]}
    except (AttributeError,TypeError,ValueError,ZeroDivisionError) as exc:
        return {"status":"unavailable","lane_id":_lane_id(lane),"reason":str(exc)}


def diagnose_lane_change_candidates(ego, traffic):
    """Lane-local front/rear gap and TTC for actual MetaDrive left/right reference lanes."""
    topology=diagnose_lane_topology(ego,traffic)
    if topology.get("status")!="available":
        return {"schema":"r1_lane_change_candidate_kinematics_v1","status":"unavailable",
                "reason":topology.get("reason","native topology unavailable")}
    lanes=list(ego.navigation.current_ref_lanes)
    index=lanes.index(ego.lane)
    left=lanes[index-1] if index>0 else None
    right=lanes[index+1] if index+1<len(lanes) else None
    return {"schema":"r1_lane_change_candidate_kinematics_v1","status":"measured",
            "current":_lane_local_neighbor_state(ego,traffic,ego.lane),
            "left":_lane_local_neighbor_state(ego,traffic,left),
            "right":_lane_local_neighbor_state(ego,traffic,right),
            "limitations":["lane topology and exact native lane assignment are required",
                           "next-road lane connectivity is reported separately by r1_native_lane_topology_v1",
                           "this diagnostic does not issue a maneuver recommendation"]}


def build_lane_change_observation_v5(ego, traffic, target_speed_mps):
    """Versioned, unit-explicit tactical observation; no action or safety verdict."""
    import math
    if not isinstance(target_speed_mps,(int,float)) or not math.isfinite(target_speed_mps) or target_speed_mps<=0:
        raise ValueError("target speed must be finite and positive")
    topology=diagnose_lane_topology(ego,traffic)
    candidates=diagnose_lane_change_candidates(ego,traffic)
    if topology.get("status")!="available" or candidates.get("status")!="measured":
        return {"schema":"r1_lane_change_observation_v5","status":"unavailable",
                "reason":"native lane topology or candidate-lane kinematics unavailable"}
    current=candidates["current"]
    def candidate(side):
        lane=topology[side]
        kinematics=candidates[side]
        if lane is None:
            return {"availability":"no_adjacent_reference_lane","lane_id":None}
        connected=lane.get("connected_to_next_route")
        route_compatible=(True if topology["route_end"] else connected is True)
        front=kinematics.get("front")
        rear=kinematics.get("rear")
        current_front=current.get("front")
        speed_gain=None
        speed_gain_basis="unavailable"
        if current_front is not None and front is not None:
            speed_gain=front["vehicle_speed_along_lane_mps"]-current_front["vehicle_speed_along_lane_mps"]
            speed_gain_basis="measured_front_vehicle_speed_difference"
        elif current_front is not None and front is None:
            speed_gain=float(target_speed_mps)-current_front["vehicle_speed_along_lane_mps"]
            speed_gain_basis="target_speed_free_flow_assumption"
        return {"availability":"candidate","lane_id":lane.get("lane_id"),
                "connected_next_lane_ids":(lane.get("connected_next_lane_ids")
                                           if lane.get("lane_successor_connectivity_known") else None),
                "route_connectivity_known":lane.get("connectivity_known"),
                "connected_to_next_route":connected,"route_compatible":route_compatible,
                "observed_same_lane_actor_count":kinematics.get("observed_same_lane_actor_count",0),
                "front_gap_m":front["net_gap_m"] if front else None,
                "front_ttc_s":front["ttc_s"] if front else None,
                "front_speed_mps":front["vehicle_speed_along_lane_mps"] if front else None,
                "rear_gap_m":rear["net_gap_m"] if rear else None,
                "rear_ttc_s":rear["ttc_s"] if rear else None,
                "rear_closing_speed_mps":rear["closing_speed_mps"] if rear else None,
                "front_speed_gain_vs_current_mps":speed_gain,"front_speed_gain_basis":speed_gain_basis,
                "field_validity":{"front":front is not None,"rear":rear is not None,
                                  "route_connectivity":lane.get("connectivity_known",False)}}
    return {"schema":"r1_lane_change_observation_v5","status":"measured",
            "units":{"speed":"m/s","gap":"m","ttc":"s"},
            "ego":{"speed_mps":float(ego.speed),"target_speed_mps":float(target_speed_mps),
                   "lane_id":_lane_id(ego.lane)},
            "current_lane":{"lane_id":topology["current_lane"].get("lane_id"),
                            "connected_next_lane_ids":(
                                topology["current_lane"].get("connected_next_lane_ids")
                                if topology["current_lane"].get("lane_successor_connectivity_known") else None),
                            "front_gap_m":current["front"]["net_gap_m"] if current.get("front") else None,
                            "front_ttc_s":current["front"]["ttc_s"] if current.get("front") else None,
                            "front_speed_mps":current["front"]["vehicle_speed_along_lane_mps"] if current.get("front") else None,
                            "observed_same_lane_actor_count":current.get("observed_same_lane_actor_count",0)},
            "left":candidate("left"),"right":candidate("right"),
            "route_end":topology["route_end"],
            "limitations":["raw unit-explicit observation; normalization belongs to the model input adapter",
                           "same-lane actor assignment may omit vehicles on connected predecessor/successor lanes",
                           "not a maneuver decision, collision guarantee, or legal/safety certification"]}


def lane_tracking_error(ego, target_lane):
    """Measure ego lateral/heading error in a specific native MetaDrive lane frame."""
    import math
    if target_lane is None:
        return {"status":"unavailable","reason":"target reference lane is absent"}
    try:
        longitudinal,lateral=target_lane.local_coordinates(ego.position)
        lane_heading=float(target_lane.heading_theta_at(float(longitudinal)))
        ego_heading=float(ego.heading_theta)
        heading_error=(ego_heading-lane_heading+math.pi)%(2*math.pi)-math.pi
        lateral=float(lateral)
        if not math.isfinite(lateral) or not math.isfinite(heading_error):
            raise ValueError("non-finite lane tracking geometry")
        return {"status":"measured","lane_id":_lane_id(target_lane),
                "lateral_error_m":lateral,"heading_error_rad":heading_error,
                "source":"native_meta_drive_lane_local_coordinates",
                "limitations":["geometric tracking error only; not a safety or completion certificate"]}
    except (AttributeError,TypeError,ValueError,ZeroDivisionError) as exc:
        return {"status":"unavailable","lane_id":_lane_id(target_lane),"reason":str(exc)}
