"""Capture actual MetaDrive map/snapshot geometry, independent of R1 control.

All coordinates are the same world frame as the original evaluation telemetry.
Map sampling is 2 m, not a surveyed road map. Actors are active BaseVehicle
snapshots only, not every possible simulator object. Never fill missing data.
"""
from __future__ import annotations
import json,math
from pathlib import Path
from contract import require,read,write,sha,verify_any_report,SOURCE_COMMIT,SOURCE_TREE
from live import LIVE_FILE,LIVE_SCHEMA,MAX_TRAIL,live_map_filename
from lane_change_diagnostics import diagnose_neighbors,diagnose_lane_topology,diagnose_lane_change_candidates,build_lane_change_observation_v5,lane_tracking_error,diagnose_collision_geometry,DynamicCutInMonitor
from lane_change_policy import DEFAULT_SCREENING,decide_lane_change,decide_return_to_origin
from lane_change_controller import LC3Maneuver,LC3Config,adapt_v5_for_lc3,select_lc3_tracking_reference
from lane_change_action_adapter import LC3PreStepGate, assist_front_screen, _lane_key
from lane_change_hazard_response import HazardConfig,HazardResponse,online_hazard_inputs

SCENE_FILE="scene_record.json"
SCENE_MARKER="scene.complete.json"
SCHEMA="r1_studio_scene_v1"
MAP_INTERVAL=2.
KINDS={"lane","marking","boundary","crosswalk","sidewalk"}
MAX_BYTES=80_000_000

def number(v):return type(v) in (int,float) and math.isfinite(v)
def points(value,min_count=2):
    require(isinstance(value,list) and min_count<=len(value)<=20000 and all(
        isinstance(p,list) and len(p)==2 and all(number(x) for x in p) for p in value),"invalid map or route points")
    return value
def same(a,b):
    return number(a) and number(b) and abs(a-b)<=1e-7
def vehicle(v):
    d={"id":str(v.id),**{k:float(getattr(v,k)) for k in ("x","y","yaw","speed","length","width")}}
    check_vehicle(d)
    return d
def check_vehicle(v):
    require(isinstance(v,dict) and set(v)=={"id","x","y","yaw","speed","length","width"}
        and isinstance(v["id"],str) and 0<len(v["id"])<=256 and all(number(v[k]) for k in ("x","y","yaw","speed","length","width"))
        and v["speed"]>=0 and v["length"]>0 and v["width"]>0,"invalid recorded vehicle")
def capture_map(world):
    from metadrive.type import MetaDriveType as T
    import numpy as np
    raw=world.env.current_map.get_map_features(interval=MAP_INTERVAL)
    features=[];omitted={}
    def xy(v):
        a=np.asarray(v,dtype=float)
        require(a.ndim==2 and a.shape[1]>=2,"unexpected simulator geometry")
        return a[:,:2].tolist()
    for key,d in sorted(raw.items(),key=lambda v:str(v[0])):
        t=d["type"]
        if T.is_lane(t):kind="lane"
        elif T.is_road_boundary_line(t):kind="boundary"
        elif T.is_road_line(t):kind="marking"
        elif T.is_crosswalk(t):kind="crosswalk"
        elif T.is_sidewalk(t):kind="sidewalk"
        else:omitted[str(t)]=omitted.get(str(t),0)+1;continue
        f={"id":str(key),"kind":kind,"type":str(t)}
        if kind in ("lane","crosswalk","sidewalk"):
            if d.get("polygon") is None:
                require(kind!="lane","native lane has no polygon")
                omitted[str(t)]=omitted.get(str(t),0)+1;continue
            f["polygon"]=xy(d["polygon"])
            if kind=="lane":f["polyline"]=xy(d["polyline"])
        else:
            f["polyline"]=xy(d["polyline"])
            f["broken"]=bool(T.is_broken_line(t));f["yellow"]=bool(T.is_yellow_line(t))
        features.append(f)
    result={"source":"MetaDrive.current_map.get_map_features","interval_m":MAP_INTERVAL,
            "raw_feature_count":len(raw),"omitted_types":omitted,"features":features}
    check_map(result);return result
def check_map(m):
    require(m["source"]=="MetaDrive.current_map.get_map_features" and m["interval_m"]==MAP_INTERVAL
        and isinstance(m["features"],list) and 0<len(m["features"])<=10000,"map provenance invalid")
    ids=set();lanes=lines=vertices=0
    for f in m["features"]:
        require(isinstance(f["id"],str) and f["id"] not in ids and f["kind"] in KINDS and isinstance(f["type"],str),"map feature invalid")
        ids.add(f["id"]);kind=f["kind"]
        if kind in ("lane","crosswalk","sidewalk"):vertices+=len(points(f["polygon"],3))
        if kind=="lane":lanes+=1;vertices+=len(points(f["polyline"]))
        if kind in ("marking","boundary"):
            lines+=1;vertices+=len(points(f["polyline"]))
            require(type(f["broken"]) is bool and type(f["yellow"]) is bool,"road line style invalid")
    require(lanes>0 and lines>0 and vertices<=300000,"actual lane/road line geometry missing or excessive")
    omitted=m["omitted_types"]
    require(isinstance(omitted,dict) and all(isinstance(k,str) and type(v) is int and v>0 for k,v in omitted.items())
            and m["raw_feature_count"]==len(ids)+sum(omitted.values()),"map feature accounting mismatch")
    return {"lane_features":lanes,"road_line_features":lines,"recorded_features":len(ids),"omitted_types":omitted}

def capture_reset_order(snapshot, model_input):
    """Copy the returned state before step one. Never re-observe or reorder it."""
    state=list(model_input)
    require(len(state)==62 and all(number(v) for v in state),"invalid 62-value reset state")
    ego=snapshot.ego
    # Mirror frozen build_state's distance then ID key on a separate list.
    nearby=sorted((((v.x-ego.x)**2+(v.y-ego.y)**2,v.id,v)
                   for v in snapshot.vehicles if v.active and v.id!=ego.id),
                  key=lambda item:item[:2])
    neighbors=[]
    groups={}
    for slot,(dist,key,v) in enumerate(nearby,1):
        if slot>6 and dist!=nearby[5][0]:
            break
        groups.setdefault(dist,[]).append(slot)
        neighbors.append({"id":str(key),"distance_squared":float(dist),"x":float(v.x),"y":float(v.y)})
    return {"input":state,"neighbors":neighbors,
            "tie_slots":[slots for slots in groups.values() if len(slots)>1]}


def canonical_reset(record, expanded):
    """Stage B only. Preserve native UUID order and permute exact distance ties."""
    groups = record["tie_slots"]
    n = max([6] + [group[-1] for group in groups])
    require(len(expanded)==20+7*n and expanded[:62]==record["input"]
            and all(number(x) for x in expanded), "inconsistent expanded reset")
    blocks = [expanded[i:i+7] for i in range(20,len(expanded),7)]
    slots = list(range(1,n+1))
    for group in groups:
        slots[group[0]-1:group[-1]] = sorted(group,key=lambda i:blocks[i-1])
    record.update(native_input=record["input"], source_slots=slots[:6],
                  ordering="exact_distance_then_state_v4_block",
                  boundary_extra=expanded[62:],
                  input=expanded[:20]+[x for i in slots[:6] for x in blocks[i-1]])


def capture_frame(world,info,action,terminated,truncated,target_speed_mps,*,previous=None):
    snapshot=world._last_snapshots["agent0"]
    ego=vehicle(snapshot.ego)
    traffic=[vehicle(v) for v in snapshot.vehicles if v.active and v.id!=snapshot.ego.id]
    traffic.sort(key=lambda x:x["id"])
    result={"step":int(info["step"]),"time":float(info["time"]),"ego":ego,"traffic":traffic,
            "route":snapshot.route.tolist(),"action":[float(x) for x in action],
            "lane_index":int(snapshot.lane_index),"lane_count":int(snapshot.num_lanes),
            "lane_width_m":float(snapshot.lane_width),
            "lane_offset_m":float(snapshot.lane_offset),"road_offset_m":float(snapshot.road_offset)}
    for key in ("x","y","yaw","speed","lane_offset","route_completion",
                "learned_adapter_base_steering","learned_adapter_applied_steering",
                "learned_adapter_base_longitudinal","learned_adapter_applied_longitudinal",
                "learned_adapter_longitudinal_authority","learned_adapter_gate_probability",
                "collision","out_of_road","success"):
        if key in info:result[key]=info[key]
    result["neighbor_geometry"]=diagnose_neighbors({**ego,"lane_offset_m":float(snapshot.lane_offset)},traffic,float(snapshot.lane_width))
    result["collision_geometry"]=diagnose_collision_geometry(ego,traffic)
    # Snapshot Vehicle records are serialization DTOs and do not expose the
    # native MetaDrive lane/navigation API. Resolve live engine objects explicitly.
    engine=getattr(world.env,"engine",None)
    # MetaDrive multi-agent vehicles are registered in engine.agents; get_objects()
    # is a scene-object registry and may omit agent vehicles on some releases.
    agent_registry=getattr(engine,"agents",{}) if engine is not None else {}
    native_agents=list(agent_registry.values()) if isinstance(agent_registry,dict) else []
    if not native_agents:
        env_agents=getattr(world.env,"agents",{})
        native_agents=list(env_agents.values()) if isinstance(env_agents,dict) else []
    native_objects=engine.get_objects() if engine is not None and hasattr(engine,"get_objects") else {}
    scene_objects=list(native_objects.values()) if isinstance(native_objects,dict) else []
    traffic_manager=getattr(engine,"traffic_manager",None) if engine is not None else None
    manager_traffic=list(getattr(traffic_manager,"traffic_vehicles",[]) or []) if traffic_manager is not None else []
    # Prefer the stable multi-agent identity, then verify it against the immutable
    # post-step snapshot. Do not assume the scene-object registry uses agent IDs.
    direct_agent=agent_registry.get("agent0") if isinstance(agent_registry,dict) else None
    if direct_agent is None and isinstance(getattr(world.env,"agents",None),dict):
        direct_agent=world.env.agents.get("agent0")
    sx,sy=float(snapshot.ego.x),float(snapshot.ego.y)
    def valid_native(obj):
        return (obj is not None and hasattr(obj,"navigation") and hasattr(obj,"position")
                and hasattr(obj,"lane") and hasattr(obj,"heading_theta"))
    native_ego=None
    if valid_native(direct_agent):
        try:
            dx=float(direct_agent.position[0])-sx
            dy=float(direct_agent.position[1])-sy
            if dx*dx+dy*dy<=1e-4:
                native_ego=direct_agent
        except (TypeError,ValueError,IndexError):
            native_ego=None
    roster=[]
    seen=set()
    for obj in native_agents+manager_traffic+scene_objects:
        if id(obj) in seen or not valid_native(obj):
            continue
        seen.add(id(obj))
        try:
            px,py=float(obj.position[0]),float(obj.position[1])
        except (TypeError,ValueError,IndexError):
            continue
        distance=(px-sx)**2+(py-sy)**2
        roster.append((distance,obj))
    roster.sort(key=lambda item:item[0])
    if native_ego is None and roster and roster[0][0]<=1e-4:
        native_ego=roster[0][1]
    native_traffic=[obj for _,obj in roster if obj is not native_ego
                    and getattr(obj,"active",True)]
    if native_ego is not None:
        result["native_collision_flags"]={
            "crash_vehicle":bool(getattr(native_ego,"crash_vehicle",False)),
            "crash_object":bool(getattr(native_ego,"crash_object",False)),
            "crash_human":bool(getattr(native_ego,"crash_human",False)),
            "crash_building":bool(getattr(native_ego,"crash_building",False)),
            "traffic_vehicle_crash_flags":[
                {"vehicle_id":str(getattr(v,"id",getattr(v,"name","unknown"))),
                 "crash_vehicle":bool(getattr(v,"crash_vehicle",False)),
                 "crash_object":bool(getattr(v,"crash_object",False))}
                for v in native_traffic
                if any(bool(getattr(v,key,False)) for key in ("crash_vehicle","crash_object"))
            ],
        }
    result["native_traffic_diagnostic"]={
        "ego_lane_id":list(getattr(getattr(native_ego,"lane",None),"index",()))
                      if native_ego is not None and isinstance(getattr(getattr(native_ego,"lane",None),"index",None),(tuple,list))
                      else None,
        "manager_traffic_vehicle_count":len(manager_traffic),
        "scene_object_count":len(scene_objects),
        "native_roster_count":len(roster),
        "native_traffic_count":len(native_traffic),
        "snapshot_traffic_count":len(traffic),
        "native_lane_ids":sorted(set(str(getattr(getattr(v,"lane",None),"index",None)) for v in native_traffic)),
        "native_traffic_lanes":[
            {"vehicle_id":str(getattr(v,"id",getattr(v,"name","unknown"))),
             "lane_id":list(getattr(getattr(v,"lane",None),"index",()))
                       if isinstance(getattr(getattr(v,"lane",None),"index",None),(tuple,list))
                       else ([str(getattr(getattr(v,"lane",None),"index"))]
                             if getattr(getattr(v,"lane",None),"index",None) is not None else None)}
            for v in native_traffic
        ],
    }
    if native_ego is None:
        result["native_agent_lookup"]={
            "status":"unavailable",
            "agent_registry_keys":sorted(str(k) for k in agent_registry) if isinstance(agent_registry,dict) else [],
            "candidate_vehicle_count":len(roster),
            "nearest_snapshot_distance_squared":roster[0][0] if roster else None,
        }
    else:
        result["native_agent_lookup"]={"status":"matched","agent_id":"agent0",
            "candidate_vehicle_count":len(roster),"snapshot_match_distance_squared":
            (float(native_ego.position[0])-sx)**2+(float(native_ego.position[1])-sy)**2}
    if native_ego is not None and hasattr(native_ego,"lane"):
        result["lane_topology"]=diagnose_lane_topology(native_ego,native_traffic)
        result["lane_change_candidates"]=diagnose_lane_change_candidates(native_ego,native_traffic)
        result["lane_change_observation_v5"]=build_lane_change_observation_v5(native_ego,native_traffic,target_speed_mps)
        if previous is not None:
            from r2_ablation import centerline
            result["r2_centerline"]=centerline(native_ego,native_traffic,result["lane_change_observation_v5"],previous)
        result["lane_change_decision_lc2"]=decide_lane_change(result["lane_change_observation_v5"])
        ref_lanes=list(getattr(getattr(native_ego,"navigation",None),"current_ref_lanes",[]) or [])
        try: current_index=ref_lanes.index(native_ego.lane)
        except ValueError: current_index=-1
        result["lane_tracking_errors"]={
            "current":lane_tracking_error(native_ego,native_ego.lane),
            "left":lane_tracking_error(native_ego,ref_lanes[current_index-1] if current_index>0 else None),
            "right":lane_tracking_error(native_ego,ref_lanes[current_index+1] if 0<=current_index<len(ref_lanes)-1 else None)}
    else:
        result["lane_topology"]={"schema":"r1_native_lane_topology_v1","status":"unavailable",
                                 "reason":"native MetaDrive agent object unavailable"}
        result["lane_change_candidates"]={"schema":"r1_lane_change_candidate_kinematics_v1","status":"unavailable",
                                          "reason":"native MetaDrive agent object unavailable"}
        result["lane_change_observation_v5"]={"schema":"r1_lane_change_observation_v5","status":"unavailable",
                                              "reason":"native MetaDrive agent object unavailable"}
        result["lane_change_decision_lc2"]={"schema":"r1_lane_change_decision_lc2_v1",
                                            "action":"keep","selected_lane_id":None,
                                            "execution":"not_executed","reason":"observation_unavailable"}
        result["lane_tracking_errors"]={"status":"unavailable","reason":"native MetaDrive agent object unavailable"}
    result["terminated"]=bool(terminated);result["truncated"]=bool(truncated)
    check_frame(result,info);return result
def check_frame(f,t):
    require(type(f["step"]) is int and f["step"]==t["step"] and same(f["time"],t["time"]),"scene/telemetry time mismatch")
    ego=f["ego"];check_vehicle(ego)
    require(ego["id"]=="agent0" and all(same(ego[k],t[k]) for k in ("x","y","yaw","speed")),"scene ego differs from actual telemetry")
    require(isinstance(f["traffic"],list) and len(f["traffic"])<=512,"invalid actor roster")
    if "native_agent_lookup" in f:
        lookup=f["native_agent_lookup"]
        require(isinstance(lookup,dict) and lookup.get("status") in ("matched","unavailable"),
                "invalid native agent lookup diagnostic")
        if lookup["status"]=="matched":
            require(lookup.get("agent_id")=="agent0" and number(lookup.get("snapshot_match_distance_squared"))
                    and lookup["snapshot_match_distance_squared"]<=1e-4,
                    "native agent snapshot identity mismatch")
    if "lc3_pre_step" in f:
        pre=f["lc3_pre_step"];prov=pre.get("provenance",{})
        require(type(pre.get("enabled")) is bool and type(pre.get("applied_before_world_step")) is bool
                and pre["applied_before_world_step"] is bool(prov.get("applied"))
                and prov.get("schema")=="r1_studio_lc3_action_adapter_v1"
                and prov.get("final_action")==f["action"]
                and isinstance(f.get("model_action"),list) and len(f["model_action"])==2
                and all(number(v) for v in f["model_action"])
                and prov.get("model_action")==f["model_action"]
                and (not pre["enabled"] or not pre["applied_before_world_step"]
                     or (prov.get("steering_sign") in (-1,1)
                         and prov.get("receipt_state") in ("change_left","change_right","return"))),
                "invalid LC-3 pre-step action provenance")
    ids={ego["id"]}
    for v in f["traffic"]:
        check_vehicle(v);require(v["id"] not in ids,"duplicate active vehicle");ids.add(v["id"])
    points(f["route"])
    if "lane_index" in f:
        require(type(f["lane_index"]) is int and type(f["lane_count"]) is int
                and f["lane_count"]>=1 and -1<=f["lane_index"]<f["lane_count"]
                and number(f["lane_width_m"]) and f["lane_width_m"]>=2.5
                and number(f["lane_offset_m"]) and number(f["road_offset_m"])
                and isinstance(f["neighbor_geometry"],dict)
                and f["neighbor_geometry"].get("schema")=="r1_adjacent_gap_proxy_v1"
                # Older accepted scene archives predate native lane topology.
                and ("lane_topology" not in f or
                     (isinstance(f["lane_topology"],dict)
                      and f["lane_topology"].get("schema")=="r1_native_lane_topology_v1")),
                "invalid lane-position diagnostics")
    if "lane_change_candidates" in f:
        require(isinstance(f["lane_change_candidates"],dict)
                and f["lane_change_candidates"].get("schema")=="r1_lane_change_candidate_kinematics_v1",
                "invalid lane-change candidate kinematics")
    if "lane_change_observation_v5" in f:
        obs=f["lane_change_observation_v5"]
        require(isinstance(obs,dict) and obs.get("schema")=="r1_lane_change_observation_v5"
                and obs.get("status") in ("measured","unavailable"),
                "invalid state-v5 lane-change observation")
        if obs["status"]=="measured":
            require(obs.get("units")=={"speed":"m/s","gap":"m","ttc":"s"}
                    and all(side in obs for side in ("current_lane","left","right"))
                    and "action" not in obs,
                    "state-v5 units, candidate roster, or action boundary invalid")
    if "lane_change_decision_lc2" in f:
        decision=f["lane_change_decision_lc2"]
        require(isinstance(decision,dict)
                and decision.get("schema")=="r1_lane_change_decision_lc2_v1"
                and decision.get("action") in ("keep","change_left","change_right")
                and (decision.get("selected_lane_id") is None if decision.get("action")=="keep"
                     else isinstance(decision.get("selected_lane_id"),list) and len(decision["selected_lane_id"])==3)
                and decision.get("execution")=="not_executed",
                "invalid LC-2 reference decision")
    if "lane_change_lc3_candidate" in f:
        receipt=f["lane_change_lc3_candidate"]
        require(isinstance(receipt,dict)
                and receipt.get("schema")=="r1_lane_change_lc3_candidate_v1"
                and receipt.get("state") in ("keep","change_left","change_right","return")
                and receipt.get("actuator_execution")=="not_executed"
                and (receipt.get("steering_candidate") is None or
                     (number(receipt.get("steering_candidate")) and abs(receipt["steering_candidate"])<=0.35))
                and isinstance(receipt.get("transitions"),list)
                and isinstance(receipt.get("limitations"),list),
                "invalid LC-3 offline candidate receipt")
def summarize_lc3_maneuvers(frames):
    """Build event-level offline maneuver summaries with observed exposure metrics."""
    events=[];active=None
    def begin(direction,frame,transition):
        return {"direction":direction,"start_time_s":frame.get("time"),"end_time_s":None,
                "target_lane_id":transition.get("target_lane_id"),"outcome":"in_progress",
                "completion_reason":None,"collision_seen":False,"out_of_road_seen":False,
                "min_front_gap_m":None,"min_rear_gap_m":None,
                "min_front_ttc_s":None,"min_rear_ttc_s":None}
    def observe(event,frame):
        event["collision_seen"]=event["collision_seen"] or bool(frame.get("collision",False))
        event["out_of_road_seen"]=event["out_of_road_seen"] or bool(frame.get("out_of_road",False))
        direction=event["direction"]
        receipt=frame.get("lane_change_lc3_candidate") or {}
        if receipt.get("state")=="return":
            direction="right" if direction=="left" else "left"
        candidates=(frame.get("lane_change_candidates") or {})
        side=candidates.get(direction) or {}
        for source,dest in (("front","min_front_gap_m"),("rear","min_rear_gap_m")):
            item=side.get(source) or {}
            value=item.get("net_gap_m")
            if number(value):
                old=event[dest];event[dest]=value if old is None else min(old,value)
        for source,dest in (("front","min_front_ttc_s"),("rear","min_rear_ttc_s")):
            item=side.get(source) or {}
            value=item.get("ttc_s")
            if number(value) and value>=0:
                old=event[dest];event[dest]=value if old is None else min(old,value)
    for frame in frames:
        if active is not None:observe(active,frame)
        receipt=frame.get("lane_change_lc3_candidate") or {}
        for transition in receipt.get("transitions",[]):
            target=transition.get("to");reason=transition.get("reason")
            if target in ("change_left","change_right"):
                if active is not None:
                    active["outcome"]="superseded_or_interrupted"
                    active["end_time_s"]=frame.get("time");events.append(active)
                active=begin("left" if target=="change_left" else "right",frame,transition)
                observe(active,frame)
            elif target=="return" and active is not None:
                active["return_started_time_s"]=frame.get("time")
                active["completion_reason"]=reason
            elif target=="keep" and active is not None:
                active["end_time_s"]=frame.get("time")
                active["completion_reason"]=reason
                active["outcome"]=("completed" if reason=="target_lane_stable_completion"
                                   else "returned" if reason=="returned_to_origin_lane"
                                   else "aborted")
                if number(active["start_time_s"]) and number(active["end_time_s"]):
                    active["duration_s"]=max(0.0,active["end_time_s"]-active["start_time_s"])
                events.append(active);active=None
    if active is not None:events.append(active)
    counts={key:sum(e["outcome"]==key for e in events)
            for key in ("completed","returned","aborted","in_progress","superseded_or_interrupted")}
    return {"events":events,"counts":counts,
            "interpretation":"event-level summaries of offline LC-3 candidate-state exposure; collision/gap/TTC are observed diagnostics, not executed maneuvers or safety certification"}

def validate_scene(data,req,telemetry):
    require(data["schema"]==SCHEMA and data["source_commit"]==SOURCE_COMMIT
        and data["request"]==req and data["backend"]=="metadrive" and data["training"] is False
        and data["reserved_access"] is False and data["vehicle_source"]=="post_step_snapshot_active_BaseVehicle",
        "scene provenance mismatch")
    episodes=data["episodes"];seeds=req["profile"]["seeds"]
    lc3_mode=data.get("lc3_execution")
    if lc3_mode is not None:
        require(isinstance(lc3_mode,dict) and type(lc3_mode.get("enabled")) is bool
                and lc3_mode.get("timing")=="previous_post_step_observation_applied_before_next_world_step",
                "LC-3 execution archive metadata invalid")
    require([e["seed"] for e in episodes]==seeds,"scene episode roster mismatch")
    grouped={s:[] for s in seeds}
    for t in telemetry:
        require(t["seed"] in grouped and t["agent"]=="agent0","unknown telemetry actor")
        grouped[t["seed"]].append(t)
    frames=actor_frames=max_actors=0;maps=[];lane_diagnostics=[];gap_diagnostics=[];topology_diagnostics=[];candidate_diagnostics=[];candidate_v5=[];decision_lc2=[];lc3_diagnostics=[]
    for e in episodes:
        s=e["seed"];m=check_map(e["map"]);g=e["frames"];ts=grouped[s]
        require(len(g)==len(ts)>0,"scene frames missing")
        lane_frames=[f for f in g if "lane_index" in f]
        lane_transitions=sum(a["lane_index"]!=b["lane_index"] for a,b in zip(lane_frames,lane_frames[1:]))
        if lane_frames:
            lane_diagnostics.append({"seed":s,"recorded_lane_index_frames":len(lane_frames),
                "lane_index_transitions":lane_transitions,
                "interpretation":"lane-index transitions only; not certified lane-change maneuvers"})
        topology_frames=[f for f in g if f.get("lane_topology",{}).get("status")=="available"]
        if topology_frames:
            topology_diagnostics.append({"seed":s,"frames":len(topology_frames),
                "left_lane_frames":sum(f["lane_topology"]["left"] is not None for f in topology_frames),
                "right_lane_frames":sum(f["lane_topology"]["right"] is not None for f in topology_frames),
                "left_connectivity_known_frames":sum(bool(f["lane_topology"]["left"] and f["lane_topology"]["left"]["connectivity_known"]) for f in topology_frames),
                "right_connectivity_known_frames":sum(bool(f["lane_topology"]["right"] and f["lane_topology"]["right"]["connectivity_known"]) for f in topology_frames),
                "left_connected_frames":sum(bool(f["lane_topology"]["left"] and f["lane_topology"]["left"]["connected_to_next_route"] is True) for f in topology_frames),
                "right_connected_frames":sum(bool(f["lane_topology"]["right"] and f["lane_topology"]["right"]["connected_to_next_route"] is True) for f in topology_frames),
                "route_end_frames":sum(f["lane_topology"]["route_end"] for f in topology_frames),
                "interpretation":"native MetaDrive reference-lane topology; known/unknown connectivity is reported separately; not legal/safety certification"})
        candidate_frames=[f for f in g if f.get("lane_change_candidates",{}).get("status")=="measured"]
        if candidate_frames:
            candidate_diagnostics.append({"seed":s,"frames":len(candidate_frames),
                "left_measured_frames":sum(f["lane_change_candidates"]["left"]["status"]=="measured" for f in candidate_frames),
                "right_measured_frames":sum(f["lane_change_candidates"]["right"]["status"]=="measured" for f in candidate_frames),
                "left_front_observed_frames":sum(bool(f["lane_change_candidates"]["left"].get("front")) for f in candidate_frames),
                "left_rear_observed_frames":sum(bool(f["lane_change_candidates"]["left"].get("rear")) for f in candidate_frames),
                "right_front_observed_frames":sum(bool(f["lane_change_candidates"]["right"].get("front")) for f in candidate_frames),
                "right_rear_observed_frames":sum(bool(f["lane_change_candidates"]["right"].get("rear")) for f in candidate_frames),
                "interpretation":"exact native-lane assigned actors only; not a maneuver decision"})
        v5_frames=[f for f in g if f.get("lane_change_observation_v5",{}).get("status")=="measured"]
        if v5_frames:
            candidate_v5.append({"seed":s,"frames":len(v5_frames),
                "left_gain_observed_frames":sum(f["lane_change_observation_v5"]["left"].get("front_speed_gain_vs_current_mps") is not None for f in v5_frames),
                "right_gain_observed_frames":sum(f["lane_change_observation_v5"]["right"].get("front_speed_gain_vs_current_mps") is not None for f in v5_frames),
                "left_route_compatible_frames":sum(f["lane_change_observation_v5"]["left"].get("route_compatible") is True for f in v5_frames),
                "right_route_compatible_frames":sum(f["lane_change_observation_v5"]["right"].get("route_compatible") is True for f in v5_frames),
                "interpretation":"state-v5 unit-explicit candidate observations; no maneuver decision"})
        decision_frames=[f for f in g if f.get("lane_change_decision_lc2",{}).get("schema")=="r1_lane_change_decision_lc2_v1"]
        if decision_frames:
            counts={action:sum(f["lane_change_decision_lc2"]["action"]==action for f in decision_frames)
                    for action in ("keep","change_left","change_right")}
            decision_lc2.append({"seed":s,"frames":len(decision_frames),"action_counts":counts,
                "execution":"not_executed","interpretation":"offline reference decisions over recorded observations; not actual maneuvers"})
        lc3_frames=[f for f in g if f.get("lane_change_lc3_candidate",{}).get("schema")=="r1_lane_change_lc3_candidate_v1"]
        if lc3_frames:
            states=("keep","change_left","change_right","return")
            state_counts={state:sum(f["lane_change_lc3_candidate"]["state"]==state for f in lc3_frames) for state in states}
            transitions=[tr for f in lc3_frames for tr in f["lane_change_lc3_candidate"]["transitions"]]
            maneuver_summary=summarize_lc3_maneuvers(g)
            lc3_diagnostics.append({"seed":s,"frames":len(lc3_frames),"state_counts":state_counts,
                "transition_count":len(transitions),
                "transition_reasons":[tr.get("reason") for tr in transitions],
                "candidate_steering_frames":sum(number(f["lane_change_lc3_candidate"].get("steering_candidate")) for f in lc3_frames),
                "maneuver_events":maneuver_summary["events"],
                "maneuver_outcome_counts":maneuver_summary["counts"],
                "actuator_execution":"not_executed",
                "interpretation":maneuver_summary["interpretation"]})
        gap_frames=[f for f in g if "neighbor_geometry" in f]
        if gap_frames:
            sides={}
            for side in ("left","right"):
                entries=[f["neighbor_geometry"][side] for f in gap_frames]
                def minimum(key):
                    values=[x[key] for x in entries if number(x.get(key))]
                    return min(values) if values else None
                sides[side]={"frames":len(entries),
                    "frames_with_observed_actors":sum(x["observed_actor_count"]>0 for x in entries),
                    "min_front_gap_m":minimum("front_gap_m"),"min_rear_gap_m":minimum("rear_gap_m"),
                    "min_front_ttc_s":minimum("front_ttc_s"),"min_rear_ttc_s":minimum("rear_ttc_s")}
            gap_diagnostics.append({"seed":s,"classification":"adjacent_lateral_band_proxy",
                                    "sides":sides,
                                    "interpretation":"constant-velocity gap proxy; not a target-lane availability or safety decision"})
        for i,(f,t) in enumerate(zip(g,ts),1):
            require(f["step"]==i,"scene steps out of sequence")
            check_frame(f,t)
            if lc3_mode is not None:
                require(f.get("lc3_pre_step",{}).get("enabled") is lc3_mode["enabled"],
                        "per-frame LC-3 mode differs from scene archive metadata")
            frames+=1;actor_frames+=len(f["traffic"]);max_actors=max(max_actors,len(f["traffic"]))
        maps.append({"seed":s,**m,"frames":len(g)})
    require(frames==len(telemetry),"scene frame count mismatch")
    summary={"frames":frames,"episodes":len(episodes),"traffic_actor_frames":actor_frames,
             "max_active_other_vehicles":max_actors,"maps":maps}
    # Preserve byte-for-byte summary compatibility for archived v1 scene captures.
    if lane_diagnostics:summary["lane_diagnostics"]=lane_diagnostics
    if gap_diagnostics:summary["adjacent_gap_diagnostics"]=gap_diagnostics
    if topology_diagnostics:summary["native_lane_topology_diagnostics"]=topology_diagnostics
    if candidate_diagnostics:summary["lane_change_candidate_diagnostics"]=candidate_diagnostics
    if candidate_v5:summary["lane_change_observation_v5_diagnostics"]=candidate_v5
    if decision_lc2:summary["lane_change_decision_lc2_diagnostics"]=decision_lc2
    if lc3_diagnostics:summary["lane_change_lc3_candidate_diagnostics"]=lc3_diagnostics
    return summary
def load_scene(folder,req):
    folder=Path(folder)
    marker=read(folder/SCENE_MARKER)
    require((folder/SCENE_FILE).stat().st_size<=MAX_BYTES,"scene archive too large")
    require(marker["status"]=="complete" and marker["scene_sha256"]==sha(folder/SCENE_FILE)
            and marker["trajectory_sha256"]==sha(folder/"trajectories.json")
            and marker["request_sha256"]==sha(folder/"request.json"),"scene archive integrity mismatch")
    d=read(folder/SCENE_FILE)
    summary=validate_scene(d,req,read(folder/"trajectories.json"))
    require(marker["summary"]==summary,"scene summary mismatch")
    return d,summary

def predecessor_veto(frame, predecessor):
    """Conservative veto only. Rear approach has negative signed shadow rate."""
    if predecessor is None:
        return None
    key=_lane_key(predecessor)
    actors=(frame.get("dynamic_cut_in_shadow") or {}).get("actors")
    count=(frame.get("native_traffic_diagnostic") or {}).get("native_traffic_count")
    if not key or not isinstance(actors,list) or type(count) is not int or len(actors)!=count:
        return "origin_predecessor_unavailable"
    for actor in actors:
        lane=_lane_key(actor.get("lane_id")) if isinstance(actor,dict) else None
        if lane is None:
            return "origin_predecessor_unavailable"
        if lane!=key:
            continue
        distance,gap,rate=(actor.get(k) for k in (
            "longitudinal_m","longitudinal_clearance_m","longitudinal_closing_speed_mps"))
        if not all(number(v) for v in (distance,gap,rate)) or distance>=0:
            return "origin_predecessor_unavailable"
        if gap<DEFAULT_SCREENING["min_rear_gap_m"]:
            return "origin_predecessor_gap"
        if rate<0 and gap/(-rate)<DEFAULT_SCREENING["min_rear_ttc_s"]:
            return "origin_predecessor_ttc"
    return None


def return_coast(frame, pedal, hazard_clear):
    """Isolated waiting-phase experiment. Never issue a brake or authorize a return."""
    d=frame.get("lc3_return_decision") or {}
    receipt=frame.get("lane_change_lc3_candidate") or {}
    if (hazard_clear is not True or not number(pedal) or not 0 < pedal <= 1
            or receipt.get("state")!="keep" or d.get("pending_return") is not True
            or d.get("action")!="keep" or d.get("side") not in ("left","right")
            or d.get("reason_codes")!=["front_gap_below_return_screen"]):
        return pedal
    lanes=frame.get("lane_change_candidates") or {}
    target=lanes.get(d["side"]) or {}
    current=lanes.get("current") or {}
    if (not d.get("target_lane_id") or target.get("lane_id")!=d["target_lane_id"]
            or not receipt.get("current_lane_id") or current.get("lane_id")!=receipt["current_lane_id"]
            or current["lane_id"]==target["lane_id"]):
        return pedal
    gap=(target.get("front") or {}).get("net_gap_m")
    if not number(gap) or not 0 < gap < 15:
        return pedal
    for lane in (current,target):
        if lane.get("status")!="measured" or "rear" not in lane:
            return pedal
        rear=lane["rear"]
        if rear is None:
            continue
        distance,rate,ttc=(rear.get(k) for k in ("net_gap_m","closing_speed_mps","ttc_s"))
        if (not number(distance) or distance<15 or not number(rate)
                or (rate>0 and (ttc is None or distance<4*rate))
                or (ttc is not None and (not number(ttc) or ttc<4))):
            return pedal
    return max(0.,pedal-.08)


REENTRY_RATE_PER_S = 0.4


def limit_support_reentry(action, meta, previous, dt):
    """Limit only extra positive support. Never delay a veto or model braking."""
    if not meta.get("longitudinal_assist_applied"):
        return action
    base = meta["original_longitudinal"]
    requested = action[1]
    require(math.isfinite(dt) and 0 < dt <= 0.1 and 0 < requested <= 0.08
            and base < requested, "invalid re-entry inputs")
    if previous is not None:
        require(math.isfinite(previous), "invalid previous pedal")
    # Only a fresh, guarded support request may release negative pedal.
    # Never clamp a positive raw model command down to the support ramp.
    if previous is None:
        pedal = base
    elif previous < 0:
        pedal = max(base, 0.0)
    else:
        pedal = max(base, min(requested, previous + REENTRY_RATE_PER_S * dt))
    result = [action[0], pedal]
    meta.update(reentry_requested=requested, reentry_previous=previous,
                reentry_limited=pedal < requested, final_action=result.copy(),
                final_longitudinal=pedal, longitudinal_assist_applied=pedal > base,
                longitudinal_source="r2_zero_release" if pedal > base else "original_model_action")
    return result


class SceneRecorder:
    """Delegation wrapper local to one Studio evaluator process."""
    def __init__(self,world,folder,req,*,lc3_execution_enabled=False,steering_sign=None,steering_blend=0.65,lc3_max_duration_s=8.0,lc3_longitudinal_assist=False,lc3_limit_opposition=False,record_reset_order=False,canonical_reset_ties=False,coast_probe=False,reference_probe=False,reentry_probe=False,timing_probe=False,ablation=None,hazard_response_enabled=False,hazard_pedal_floor=-0.1,hazard_pedal_rate_per_s=0.5,hazard_release_s=0.5):
        self.world=world;self.folder=Path(folder);self.req=req;self.episodes=[];self.current=None
        self.lc3_gate=LC3PreStepGate(enabled=lc3_execution_enabled,steering_sign=steering_sign,steering_blend=steering_blend,
                                     longitudinal_assist=lc3_longitudinal_assist,limit_opposition=lc3_limit_opposition,reference_probe=reference_probe)
        self.lc3_execution_enabled=bool(lc3_execution_enabled)
        self.record_reset_order=record_reset_order
        require(not reentry_probe or (reference_probe and not coast_probe and
                lc3_longitudinal_assist and hazard_response_enabled and lc3_execution_enabled),
                "re-entry requires guarded reference")
        require(not timing_probe or (reference_probe and not coast_probe and not reentry_probe
                and lc3_execution_enabled and lc3_longitudinal_assist and hazard_response_enabled),
                "timing requires isolated cubic control")
        self.ablation=ablation
        self.lc3_gate.pursuit = ablation == "pursuit"
        if ablation in ("coordinate", "steering_only", "support_only", "conditional"):
            require(timing_probe and reference_probe, "coordination requires isolated reference")
        self.timing_probe=timing_probe
        self.reentry_probe=reentry_probe
        self.coast_probe=coast_probe
        self.canonical_reset_ties=canonical_reset_ties
        self.run_id=self.folder.name
        self.live_map_file=None;self.live_map_sha256=None;self.lc3=LC3Maneuver(LC3Config(max_duration_s=float(lc3_max_duration_s)))
        if ablation in ("coordinate", "steering_only", "support_only", "conditional"):
            self.lc3_gate.coordination = (self.lc3.config, float(req.get("simulation_dt_s", .1)), ablation)
        self.cut_in_monitor=DynamicCutInMonitor()
        self.hazard_response_enabled=bool(hazard_response_enabled)
        self.hazard_pedal_floor=float(hazard_pedal_floor)
        self.hazard_pedal_rate_per_s=float(hazard_pedal_rate_per_s)
        self.hazard_release_s=float(hazard_release_s)
        self.hazard_config=HazardConfig(enabled=self.hazard_response_enabled,
            pedal_floor=self.hazard_pedal_floor,
            pedal_rate_per_s=self.hazard_pedal_rate_per_s,
            release_s=self.hazard_release_s)
        self.hazard_response=HazardResponse(self.hazard_config)
        self.origin_predecessor=None
        self.previous_hazard_shadow=None
    def __getattr__(self,name):return getattr(self.world,name)
    def publish_live(self,frame,final=False):
        trail=self.current["frames"][-MAX_TRAIL:]
        live={"schema":LIVE_SCHEMA,"run_id":self.run_id,"source_commit":SOURCE_COMMIT,"source_tree":SOURCE_TREE,
              "backend":"metadrive","status":"complete" if final else "running",
              "episode_seed":self.current["seed"],"step":frame["step"],"time":frame["time"],
              "map_file":self.live_map_file,"map_sha256":self.live_map_sha256,"latest":frame,"trail":trail,
              "events":{k:frame.get(k,False) for k in ("collision","out_of_road","success","terminated","truncated")}}
        write(self.folder/LIVE_FILE,live)
    def reset(self,*,seed=None,options=None):
        require(seed in self.req["profile"]["seeds"] and seed not in [e["seed"] for e in self.episodes],"unexpected recorder seed")
        result=self.world.reset(seed=seed,options=options)
        episode_map=capture_map(self.world)
        self.live_map_file=live_map_filename(seed)
        map_path=self.folder/self.live_map_file
        # Keep earlier maps addressable while an HTTP reader holds an older frame.
        write(map_path,episode_map)
        self.live_map_sha256=sha(map_path)
        self.current={"seed":seed,"map":episode_map,"frames":[]};self.episodes.append(self.current)
        if self.record_reset_order:
            self.current["reset_order"]=capture_reset_order(
                self.world._last_snapshots["agent0"],result[0]["agent0"].tolist())
            if self.canonical_reset_ties:
                record = self.current["reset_order"]
                expanded = record["input"]
                n = len(record["neighbors"])
                if n > 6:
                    from src.envs.observation import build_state
                    expanded = build_state(self.world._last_snapshots["agent0"],
                                           neighbors=n, schema_version=4).tolist()
                canonical_reset(record, expanded)
                state = result[0]["agent0"].copy()
                state[:] = record["input"]
                result = ({**result[0], "agent0":state}, result[1])
        self.lc3.reset();self.lc3_gate.reset();self.cut_in_monitor.reset()
        self.hazard_response=HazardResponse(self.hazard_config)
        self.origin_predecessor=None
        self.previous_hazard_shadow=None
        return result
    def step(self,actions):
        import numpy as np
        model_action=[float(x) for x in actions["agent0"]]
        pre_conflict,pre_rear_clear=(online_hazard_inputs(self.previous_hazard_shadow)
            if self.hazard_response_enabled and self.previous_hazard_shadow is not None else (None,None))
        hazard_clear=(pre_conflict is False and pre_rear_clear is True)
        final_action,action_provenance=self.lc3_gate.prepare(model_action,hazard_clear=hazard_clear)
        if self.reentry_probe:
            frames = self.current["frames"]
            previous = frames[-1]["action"][1] if frames else None
            final_action = limit_support_reentry(final_action, action_provenance, previous,
                                                 float(self.req.get("simulation_dt_s", 0.1)))
        before_coast=final_action[1]
        if self.coast_probe and self.current["frames"] and not action_provenance["applied"]:
            pedal=return_coast(self.current["frames"][-1],before_coast,hazard_clear)
            final_action=[final_action[0],pedal]
        coast_delta=before_coast-final_action[1]
        applied_actions=dict(actions)
        hazard_provenance={"enabled":self.hazard_response_enabled,"applied":False,"reason":"disabled","original_longitudinal":float(final_action[1]),"final_longitudinal":float(final_action[1])}
        if self.hazard_response_enabled:
            conflict,rear_clear=pre_conflict,pre_rear_clear
            pedal,reason=self.hazard_response.update(float(final_action[1]),conflict=conflict,rear_clear=rear_clear,dt=float(self.req.get("simulation_dt_s",0.1)))
            hazard_provenance.update(reason=reason,conflict=conflict,rear_clear=rear_clear,final_longitudinal=float(pedal),applied=bool(pedal!=float(final_action[1])))
            final_action=[float(final_action[0]),float(pedal)]
        if coast_delta or action_provenance["applied"] or hazard_provenance["applied"]:
            applied_array=np.asarray(final_action,dtype=np.float32)
            applied_action=[float(x) for x in applied_array]
            applied_actions["agent0"]=applied_array
        else:
            # Preserve the original model action object and dtype on the default path.
            applied_action=model_action
            applied_actions["agent0"]=actions["agent0"]
        action_provenance["final_action"]=applied_action
        if action_provenance["applied"]:
            action_provenance["pre_hazard_longitudinal"]=action_provenance["final_longitudinal"]
            action_provenance["final_longitudinal"]=applied_action[1]
            if hazard_provenance["applied"]:
                action_provenance["longitudinal_source"]="hazard_response"
        result=self.world.step(applied_actions)
        frame=capture_frame(self.world,result[4]["agent0"],applied_action,result[2]["agent0"],result[3]["agent0"],self.req["profile"]["speed"],
                            previous=self.current["frames"][-1] if self.ablation and self.current["frames"] else None)
        if self.coast_probe:
            frame["return_coast_pre_step"]={"throttle_reduction":coast_delta,
                "before":before_coast,"after":hazard_provenance["original_longitudinal"],
                "hazard_clear":hazard_clear}
        frame["model_action"]=model_action
        frame["hazard_response_pre_step"]=hazard_provenance
        frame["lc3_pre_step"]={
            "enabled":self.lc3_execution_enabled,
            "provenance":action_provenance,
            "applied_before_world_step":bool(action_provenance["applied"]),
            "receipt_source":"previous_post_step_observation",
        }
        native_diag=frame.get("native_traffic_diagnostic") or {}
        actor_lane_ids={item["vehicle_id"]:item.get("lane_id")
                        for item in native_diag.get("native_traffic_lanes",[])}
        frame["dynamic_cut_in_shadow"]=self.cut_in_monitor.update(
            frame["ego"],frame["traffic"],native_diag.get("ego_lane_id"),
            actor_lane_ids,float(self.req.get("simulation_dt_s",0.1)))
        self.previous_hazard_shadow=frame["dynamic_cut_in_shadow"]
        self._observe_maneuver(frame,hazard_clear)
        self.current["frames"].append(frame)
        if frame["step"]%3==0 or frame.get("terminated") or frame.get("truncated"):
            self.publish_live(frame,final=bool(frame.get("terminated") or frame.get("truncated")))
        return result

    def _observe_maneuver(self,frame,hazard_clear):
        """Publish a single-use candidate for the next step from this snapshot."""
        tactical=frame.get("lane_change_observation_v5",{})
        decision=frame.get("lane_change_decision_lc2",{})
        tracking_records=frame.get("lane_tracking_errors") or {}
        current_native_lane=(tactical.get("ego") or {}).get("lane_id")
        if self.lc3.state=="keep" and not self.lc3.return_available:
            self.origin_predecessor=None
        previous_origin=self.lc3.origin_lane_id
        frame["lc3_target_continuation"]={
            "applied":self.lc3.follow_connected_lane_topology(current_native_lane,tactical),
            "current_native_lane_id":current_native_lane,
            "active_origin_lane_id":self.lc3.origin_lane_id,
            "active_target_lane_id":self.lc3.target_lane_id,
            "last_completed_origin_lane_id":self.lc3.last_completed_origin_lane_id,
            "last_completed_target_lane_id":self.lc3.last_completed_target_lane_id,
        }
        if frame["lc3_target_continuation"]["applied"]:
            self.origin_predecessor=previous_origin
        return_decision={"action":"keep","target_lane_id":self.lc3.last_completed_origin_lane_id,
                         "side":None,"reason_codes":["no_completed_pass_return_pending"],
                         "execution":"not_executed"}
        tracking_decision_source=decision
        if self.lc3.state=="keep" and self.lc3.return_available:
            return_decision=decide_return_to_origin(
                tactical,self.lc3.last_completed_origin_lane_id)
            return_decision["pending_return"]=True
            if self.origin_predecessor is not None:
                return_decision["origin_predecessor"]=self.origin_predecessor
                veto=predecessor_veto(frame,self.origin_predecessor)
                if veto:
                    reasons=[] if return_decision["action"]=="return_to_origin" else return_decision["reason_codes"]
                    return_decision.update(action="keep",reason_codes=[*reasons,veto])
            if return_decision["action"]=="return_to_origin":
                screen=assist_front_screen(frame,self.lc3.last_completed_origin_lane_id)
                return_decision["front_screen"]=screen
                if not screen["clear"]:
                    # Keep the original lane pair and defer starting the timer.
                    return_decision.update(action="keep",reason_codes=[screen["reason"]])
            # A pending return obligation blocks unrelated new lane changes.
            tracking_decision_source=(return_decision if return_decision.get("action")=="return_to_origin"
                                      else {"schema":"r1_lane_change_decision_lc2_v1",
                                            "action":"keep","execution":"not_executed",
                                            "reason_codes":return_decision.get("reason_codes",[])})
        frame["lc3_return_decision"]=return_decision
        tracking_key,tracking_decision=select_lc3_tracking_reference(
            self.lc3.state,self.lc3.target_lane_id,self.lc3.origin_lane_id,
            (tactical.get("ego") or {}).get("lane_id"),tracking_records,
            lc2_decision=tracking_decision_source)
        tracking=tracking_records.get(tracking_key,{}) if tracking_key is not None else {}
        active_target=(self.lc3.origin_lane_id if self.lc3.state=="return" else
                       self.lc3.target_lane_id if self.lc3.state in ("change_left","change_right") else None)
        if tactical.get("status")=="measured":
            adapted=adapt_v5_for_lc3(tactical,tracking_decision,tracking,active_target_lane_id=active_target)
        else:
            adapted={"schema":"r1_lane_change_observation_v5","status":"unavailable","reason":"tactical observation unavailable"}
        adapted["lc2_return_reference"]=return_decision
        if self.timing_probe:
            from r2_timing import consider
            adapted, frame["timing_decision"] = consider(
                self.lc3, adapted, tactical, float(frame["ego"]["speed"]), hazard_clear,
                float(self.req.get("simulation_dt_s", 0.1)), frame=frame,mode=self.ablation or "combined")
        lc3_receipt=self.lc3.update(adapted,dt=float(self.req.get("simulation_dt_s",0.1)))
        measured_target=adapted.get("target_lane") or {}
        if measured_target.get("lane_id")!=lc3_receipt["target_lane_id"]:
            measured_target={}
        lc3_receipt.update(
            current_lane_id=(adapted.get("current_lane") or {}).get("lane_id"),
            target_gap_acceptable=measured_target.get("gap_acceptable") is True,
            target_gap_measurements_complete=measured_target.get("gap_measurements_complete") is True,
            ego_speed_mps=float(frame["ego"]["speed"]),
            target_speed_mps=float(self.req["profile"]["speed"]),
            hazard_clear=hazard_clear,
        )
        if self.lc3_gate.longitudinal_assist and lc3_receipt["steering_candidate"] is not None:
            lc3_receipt["assist_front_screen"]=assist_front_screen(frame,lc3_receipt["target_lane_id"])
        frame["lane_change_lc3_candidate"]=lc3_receipt
        if self.ablation == "conditional":
            from r2_coordination import recovery_weight
            lc3_receipt["recovery_weight"] = recovery_weight(
                self.current["frames"] + [frame], float(self.req.get("simulation_dt_s", .1)))
        self.lc3_gate.observe(lc3_receipt)

    def close(self):
        try:
            if (self.folder/"evaluation.complete.json").is_file():
                verify_any_report(self.folder,self.req)
                d={"schema":SCHEMA,"source_commit":SOURCE_COMMIT,"request":self.req,"backend":"metadrive",
                   "training":False,"reserved_access":False,"vehicle_source":"post_step_snapshot_active_BaseVehicle","lc3_execution":{"enabled":self.lc3_execution_enabled,"steering_sign":self.lc3_gate.steering_sign,"steering_blend":self.lc3_gate.steering_blend,"max_duration_s":self.lc3.config.max_duration_s,"longitudinal_assist":self.lc3_gate.longitudinal_assist,
                   "ablation":self.ablation,"timing_probe":self.timing_probe,"reentry_probe":self.reentry_probe,"reference_probe":self.lc3_gate.reference_probe,"coast_probe":self.coast_probe,"limit_opposition":self.lc3_gate.limit_opposition,"timing":"previous_post_step_observation_applied_before_next_world_step"},"hazard_response":{"enabled":self.hazard_response_enabled,"source":"previous_post_step_dynamic_cut_in_shadow","pedal_floor":self.hazard_pedal_floor,"pedal_rate_per_s":self.hazard_pedal_rate_per_s,"release_s":self.hazard_release_s},"episodes":self.episodes}
                summary=validate_scene(d,self.req,read(self.folder/"trajectories.json"))
                blob=json.dumps(d,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
                require(len(blob)<=MAX_BYTES,"scene archive too large")
                p=self.folder/SCENE_FILE;tmp=p.with_suffix(".tmp");tmp.write_bytes(blob);tmp.replace(p)
                write(self.folder/SCENE_MARKER,{"status":"complete","scene_sha256":sha(p),
                     "trajectory_sha256":sha(self.folder/"trajectories.json"),"request_sha256":sha(self.folder/"request.json"),
                     "summary":summary})
        finally:self.world.close()
