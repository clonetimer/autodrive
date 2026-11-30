"""Fixed training-only branch intervention protocol; never emits training labels."""
import math
import numpy as np

CASES = (
    (101,51807,309,"unflagged_control"),
    (202,50807,458,"full_scene_witness"),
    (202,51806,477,"full_scene_witness"),
    (202,51804,222,"unflagged_control"),
    (303,51804,252,"unflagged_control"),
)
ARMS=("frozen","wait","moderate","maximum")
INTERVENTION_STEPS=30
FOLLOWUP_STEPS=30
DENSE_SUMMARY={"id":15338723336,"sha256":"5256c9693f96509770821354ce6b8caa09dd9840e244c920baa208dd1f650ade"}
STATE_ATOL=.005
POSITION_ATOL=.05
SPEED_ATOL=.05
YAW_ATOL=.01
ROUTE_ATOL=.05

def require(ok,msg):
    if not ok: raise ValueError(msg)

def yaw_delta(a,b):
    return abs((a-b+math.pi)%(2*math.pi)-math.pi)

def physical_match(a,b):
    """Ignore ephemeral object IDs, compare actual scene geometry, not just seed."""
    diffs=[]
    def vehicle_match(x,y):
        return (math.hypot(x["x"]-y["x"],x["y"]-y["y"])<=POSITION_ATOL
                and abs(x["speed"]-y["speed"])<=SPEED_ATOL
                and yaw_delta(x["yaw"],y["yaw"])<=YAW_ATOL
                and abs(x["length"]-y["length"])<=1e-4 and abs(x["width"]-y["width"])<=1e-4)
    if not vehicle_match(a["ego"],b["ego"]):diffs.append("ego")
    # One-to-one match with unique physical correspondence; ambiguity blocks.
    x=a["traffic"];y=b["traffic"]
    edges=[[i for i,v in enumerate(y) if vehicle_match(u,v)] for u in x]
    if len(x)!=len(y) or any(len(e)!=1 for e in edges) or len({e[0] for e in edges if len(e)==1})!=len(x):
        diffs.append("traffic")
    p=np.asarray(a["route"]);q=np.asarray(b["route"])
    if p.shape!=q.shape or np.max(np.abs(p-q))>ROUTE_ATOL:diffs.append("route")
    if yaw_delta(a["road_heading"],b["road_heading"])>YAW_ATOL or abs(a["lane_offset"]-b["lane_offset"])>POSITION_ATOL or abs(a["completion"]-b["completion"])>.001:diffs.append("road")
    return diffs

def match_entry(state,geometry,reference_state,reference_geometry):
    diff=float(np.max(np.abs(np.asarray(state)-np.asarray(reference_state))))
    reasons=physical_match(geometry,reference_geometry)
    if diff>STATE_ATOL:reasons.append("state")
    return {"match":not reasons,"differences":reasons,"state_max_abs_delta":diff}

def branch_action(action,arm,offset):
    a=np.asarray(action,dtype=np.float32).copy()
    require(a.shape==(2,) and np.isfinite(a).all() and (np.abs(a)<=1).all(),"invalid frozen action")
    require(arm in ARMS and 0<=offset<INTERVENTION_STEPS+FOLLOWUP_STEPS,"invalid branch")
    if offset<INTERVENTION_STEPS and arm!="frozen":
        a[1]={"wait":-.2,"moderate":.25,"maximum":1.0}[arm]
    return a

def actual_clearance(g):
    ego=g["ego"]
    radius=.5*math.hypot(ego["length"],ego["width"])
    return min((math.hypot(v["x"]-ego["x"],v["y"]-ego["y"])-radius-.5*math.hypot(v["length"],v["width"]) for v in g["traffic"]),default=None)

def branch_metrics(frames,entry):
    require(0<len(frames)<=60,"wrong branch duration")
    require([f["offset"] for f in frames]==list(range(len(frames))),"noncontiguous branch")
    clear=[f["clearance_m"] for f in frames if f["clearance_m"] is not None]
    return {"steps":len(frames),"collision":any(f["collision"] for f in frames),
            "offroad":any(f["offroad"] for f in frames),"success":any(f["success"] for f in frames),
            "route_completion_delta":frames[-1]["completion"]-entry["completion"],
            "signed_progress_m":sum(f["progress_m"] for f in frames),
            "end_speed_mps":frames[-1]["speed"],"minimum_circle_clearance_m":min(clear) if clear else None}
