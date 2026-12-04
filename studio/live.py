"""Bounded, read-only live snapshot contract for the local Studio UI."""
from pathlib import Path
from hashlib import sha256
import json
import math
import re
from contract import require,read,SOURCE_COMMIT,SOURCE_TREE

LIVE_FILE="live.json"
LEGACY_MAP_FILE="live_map.json"
LEGACY_LIVE_SCHEMA="r1_studio_live_v1"
LIVE_SCHEMA="r1_studio_live_v2"
MAX_LIVE_BYTES=4_000_000
MAX_MAP_BYTES=32_000_000
MAX_TRAIL=160

def valid_number(v):
    return type(v) in (int,float) and math.isfinite(v)

def live_map_filename(seed):
    return f"live_map.{seed}.json"

def validate_live(d,run_id):
    require(isinstance(d,dict) and d.get("schema") in (LIVE_SCHEMA,LEGACY_LIVE_SCHEMA),"live schema invalid")
    require(d.get("run_id")==run_id and d.get("backend")=="metadrive","live provenance mismatch")
    require(d.get("source_commit")==SOURCE_COMMIT and d.get("source_tree")==SOURCE_TREE,"live source mismatch")
    require(d.get("status") in ("running","complete","failed","cancelled"),"live status invalid")
    require(type(d.get("episode_seed")) is int and type(d.get("step")) is int and d["step"]>0,"live step invalid")
    require(valid_number(d.get("time")) and d["time"]>=0,"live time invalid")
    if d["schema"]==LIVE_SCHEMA:
        digest=d.get("map_sha256")
        require(d.get("map_file")==live_map_filename(d["episode_seed"])
                and isinstance(digest,str) and re.fullmatch("[a-f0-9]{64}",digest) is not None,"live map reference invalid")
    else:
        require(d.get("map_file")==LEGACY_MAP_FILE,"live map reference invalid")
    if "map" in d:
        m=d.get("map");require(isinstance(m,dict) and isinstance(m.get("features"),list)
                and 0<len(m["features"])<=10000,"live map missing")
    latest=d.get("latest");require(isinstance(latest,dict),"live frame missing")
    require(latest.get("step")==d["step"] and latest.get("time")==d["time"],"live frame index mismatch")
    ego=latest.get("ego");require(isinstance(ego,dict) and ego.get("id")=="agent0","live ego missing")
    require(all(valid_number(ego.get(k)) for k in ("x","y","yaw","speed","length","width")),"live ego invalid")
    traffic=latest.get("traffic");require(isinstance(traffic,list) and len(traffic)<=512,"live traffic invalid")
    require(isinstance(latest.get("route"),list) and 2<=len(latest["route"])<=20000
            and all(isinstance(p,list) and len(p)==2 and all(valid_number(x) for x in p) for p in latest["route"]),"live route invalid")
    action=latest.get("action")
    require(isinstance(action,list) and len(action)==2 and all(valid_number(x) and -1<=x<=1 for x in action),"live action invalid")
    for flag in ("collision","out_of_road","success","terminated","truncated"):
        require(type(latest.get(flag)) is bool,"live event flag invalid")
    trail=d.get("trail");require(isinstance(trail,list) and 1<=len(trail)<=MAX_TRAIL,"live trail invalid")
    steps=[f.get("step") for f in trail]
    require(all(type(s) is int and s>0 for s in steps) and steps==sorted(set(steps)) and steps[-1]==d["step"],"live trail order invalid")
    require(d.get("events")=={k:latest.get(k) for k in ("collision","out_of_road","success","terminated","truncated")},"live events mismatch")
    return d

def read_live(folder,run_id,status,include_map=True):
    folder=Path(folder)
    require(not folder.is_symlink(),"live run directory invalid")
    p=folder/LIVE_FILE
    if not p.is_file() or p.is_symlink():
        return {"schema":LIVE_SCHEMA,"run_id":run_id,"status":status,"available":False,"reason":"waiting"}
    require(p.stat().st_size<=MAX_LIVE_BYTES,"live snapshot too large")
    d=validate_live(read(p),run_id)
    if include_map:
        map_path=folder/d["map_file"]
        require(map_path.is_file() and not map_path.is_symlink(),"live map unavailable")
        with map_path.open("rb") as stream:
            payload=stream.read(MAX_MAP_BYTES+1)
        require(len(payload)<=MAX_MAP_BYTES,"live map too large")
        if d["schema"]==LIVE_SCHEMA:
            require(sha256(payload).hexdigest()==d["map_sha256"],"live map integrity mismatch")
        d["map"]=json.loads(payload)
        validate_live(d,run_id)
    d["status"]=status
    d["available"]=True
    return d
