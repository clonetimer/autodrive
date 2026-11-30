"""Deterministic synthetic training-only ScenarioEnv fixtures; no learned weights or labels."""
from __future__ import annotations
import math
import numpy as np

LINEAGES=(101,202,303)
PROFILES=("clear","cross_early","cross_late","stopped_lead")
ARMS=("frozen","wait","moderate","maximum","wait_then_moderate")
DT=.1
FRAMES=151
HORIZON=100
EGO_START=np.array([-8.,0.])
# ScenarioDataManager reads with centralize=True. Source origin in runtime
# coordinates is -source ego initial position; only translation, no rotation.
SOURCE_ORIGIN_IN_RUNTIME=-EGO_START
SOURCE={"id":15341860080,"sha256":"c37b561dfbfb79d0e29f7ffc1265642193eb590e0bdb6af4c8bb6556f6048b3c"}


def require(ok,msg):
    if not ok:raise ValueError(msg)


def traffic_track(profile,t):
    t=np.asarray(t,dtype=float)
    if profile=="clear":return None
    if profile=="stopped_lead":
        return np.column_stack([np.full_like(t,2.),np.zeros_like(t)]),np.zeros((len(t),2)),0.
    require(profile in ("cross_early","cross_late"),"unknown profile")
    y0=-8. if profile=="cross_early" else -16.
    return np.column_stack([np.zeros_like(t),y0+4.*t]),np.column_stack([np.zeros_like(t),np.full_like(t,4.)]),math.pi/2


def fixture(profile):
    """Ego track defines reference route only; background is nonreactive replay."""
    require(profile in PROFILES,"unknown profile")
    t=np.arange(FRAMES,dtype=np.float64)*DT
    # Physically continuous ego reference: acceleration 2 m/s² up to 8 m/s.
    # Actual learner starts stationary; this reference is not executed.
    speed=np.minimum(2.*t,8.)
    distance=np.where(t<=4.,t*t,16.+8.*(t-4.))
    xy=np.column_stack([EGO_START[0]+distance,np.zeros_like(t)])
    def track(name,positions,velocities,yaw):
        return {"type":"VEHICLE","metadata":{"type":"VEHICLE","object_id":name,"track_length":FRAMES},
                "state":{"position":np.column_stack([positions,np.zeros(len(t))]).astype(np.float32),
                         "velocity":np.asarray(velocities,np.float32),
                         "heading":np.full(FRAMES,yaw,np.float32),
                         "length":np.full(FRAMES,4.5,np.float32),
                         "width":np.full(FRAMES,1.8,np.float32),
                         "height":np.full(FRAMES,1.5,np.float32),
                         "valid":np.ones(FRAMES,dtype=bool)}}
    tracks={"ego":track("ego",xy,np.column_stack([speed,np.zeros_like(speed)]),0.)}
    other=traffic_track(profile,t)
    if other is not None:tracks["other"]=track("other",*other)
    # Orthogonal straight lane center lines + drivable polygons; no lights or
    # claim of legally assigned right-of-way. All cases share identical map.
    x=np.linspace(-40,130,171);y=np.linspace(-80,80,161)
    maps={
        "ego_lane":{"type":"LANE_SURFACE_STREET","polyline":np.column_stack([x,np.zeros_like(x)]),
                    "polygon":np.array([[-40,-3],[130,-3],[130,3],[-40,3]],dtype=float),
                    "entry_lanes":[],"exit_lanes":[],"left_neighbor":[],"right_neighbor":[]},
        "cross_lane":{"type":"LANE_SURFACE_STREET","polyline":np.column_stack([np.zeros_like(y),y]),
                      "polygon":np.array([[-3,-80],[3,-80],[3,80],[-3,80]],dtype=float),
                      "entry_lanes":[],"exit_lanes":[],"left_neighbor":[],"right_neighbor":[]}}
    return {"id":"r1_synthetic_training_"+profile,"version":"MetaDrive v0.4.3","length":FRAMES,
            "metadata":{"ts":t.astype(np.float32),"metadrive_processed":True,"coordinate":"metadrive",
                        "dataset":"r1_synthetic_training_only","scenario_id":profile,"sdc_id":"ego"},
            "tracks":tracks,"map_features":maps,"dynamic_map_states":{}}


def action_for(frozen,arm,k):
    a=np.asarray(frozen,dtype=np.float32).copy()
    require(a.shape==(2,) and np.isfinite(a).all() and (np.abs(a)<=1).all(),"invalid action")
    require(arm in ARMS and 0<=k<HORIZON,"invalid arm/step")
    if arm=="wait_then_moderate":
        if k<30:a[1]=-.2
        elif k<60:a[1]=.25
    elif arm!="frozen" and k<30:
        a[1]={"wait":-.2,"moderate":.25,"maximum":1.}[arm]
    return a


def coordinate_receipt(metadata):
    shift=np.asarray(metadata.get("old_origin_in_current_coordinate"),dtype=float)
    require(shift.shape==(2,) and np.isfinite(shift).all() and np.array_equal(shift,SOURCE_ORIGIN_IN_RUNTIME),
            "ScenarioEnv centralization metadata does not match fixture")
    return {"source_ego_initial_xy":EGO_START.tolist(),"source_origin_in_runtime_xy":shift.tolist(),
            "runtime_ego_initial_xy":(EGO_START+shift).tolist(),"runtime_crossing_center_x":float(shift[0])}


def scene_receipt(g,profile,offset):
    """Verify the simulator actually contains the intended fixture traffic."""
    ego=g["ego"];traffic=g["traffic"]
    target=traffic_track(profile,np.array([offset*DT]))
    if target is None:
        require(not traffic,"unexpected traffic in clear fixture")
        return {"actor_count":0,"position_error_m":None,"speed_error_mps":None}
    require(len(traffic)==1,"missing/extra physical fixture traffic")
    other=traffic[0];xy,vel,yaw=target
    # Compare actual runtime positions against centrally translated source track.
    err=float(np.linalg.norm(np.array([other["x"],other["y"]])-(xy[0]+SOURCE_ORIGIN_IN_RUNTIME)))
    speed_err=abs(other["speed"]-float(np.linalg.norm(vel[0])))
    require(err<=.6 and speed_err<=.6,"recorded traffic did not follow fixture")
    require(abs((other["yaw"]-yaw+math.pi)%(2*math.pi)-math.pi)<=.1,"traffic heading mismatch")
    return {"actor_count":1,"position_error_m":err,"speed_error_mps":speed_err}


def initial_check(g,profile):
    e=g["ego"]
    require(np.linalg.norm(np.array([e["x"],e["y"]])-(EGO_START+SOURCE_ORIGIN_IN_RUNTIME))<=.1
            and e["speed"]<=.1 and abs(e["yaw"])<=.05,"not stationary common initial ego")
    return scene_receipt(g,profile,0)


def metrics(frames,initial):
    require(0<len(frames)<=HORIZON and [f["offset"] for f in frames]==list(range(len(frames))),"wrong frame roster")
    clear=[f["clearance_m"] for f in frames if f["clearance_m"] is not None]
    return {"steps":len(frames),"collision":any(f["collision"] for f in frames),
            "offroad":any(f["offroad"] for f in frames),"success":any(f["success"] for f in frames),
            "progress_m":sum(f["progress_m"] for f in frames),
            "end_speed_mps":frames[-1]["speed"],
            "route_completion_delta":frames[-1]["geometry"]["completion"]-initial["completion"],
            "min_circle_clearance_m":min(clear) if clear else None,
            "crossing_center_passed":any(f["geometry"]["ego"]["x"]>3.+SOURCE_ORIGIN_IN_RUNTIME[0] for f in frames)}
