"""Studio contract: immutable R1 artifacts and consumed development scenarios."""
import hashlib,json,subprocess,time,uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parent
MANIFEST=json.loads((ROOT/"frozen_sources.json").read_text(encoding="utf-8"))
SOURCE_COMMIT=MANIFEST["source_commit"]
SOURCE_TREE=MANIFEST["source_tree"]
ANCHORS=MANIFEST["models"]
PROFILES={
 "curve_tracking":dict(title="弯道跟踪",map="SCS",density=.10,speed=10.,steps=650,seeds=[57000,57001,57002]),
 "ramp_merge":dict(title="匝道汇入",map="SrS",density=.08,speed=9.,steps=750,seeds=[57003,57004,57005]),
 "bottleneck_yield":dict(title="瓶颈让行",map="SyS",density=.10,speed=9.,steps=700,seeds=[57006,57007,57008]),
 "intersection_yield":dict(title="路口交互",map="SXT",density=.04,speed=8.,steps=700,seeds=[57009,57010,57011]),
 "dense_progress":dict(title="密集交通",map="SSS",density=.20,speed=10.,steps=700,seeds=[57012,57013,57014]),
 "ramp_merge_stress":dict(title="高压力匝道",map="SrS",density=.14,speed=9.,steps=800,seeds=[57050,57051,57052]),
 "bottleneck_stress":dict(title="高压力瓶颈",map="SyS",density=.17,speed=9.,steps=800,seeds=[57053,57054,57055]),
 "intersection_stress":dict(title="高压力路口",map="SXT",density=.08,speed=8.5,steps=800,seeds=[57056,57057,57058]),
 "dense_progress_stress":dict(title="高压力密集交通",map="SSS",density=.28,speed=10.,steps=800,seeds=[57059,57060,57061]),
}
FILES=("evaluation.json","episodes.csv","evaluation.md","trajectories.json","failure_traces.json","evaluation.complete.json","request.json","receipt.json","worker.log","doctor.json","scene_record.json","scene.complete.json")
class Blocked(ValueError):pass
def require(ok,msg):
    if not ok:raise Blocked(msg)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()
def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
def write(path,obj):
    """Atomically publish JSON, retrying transient Windows reader/share locks."""
    path=Path(path)
    tmp=path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    try:
        tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        last_error=None
        for attempt in range(40):
            try:
                tmp.replace(path)
                return
            except PermissionError as exc:
                # Windows may deny replacement while the local HTTP reader has
                # the previous snapshot open without FILE_SHARE_DELETE.
                last_error=exc
                if attempt==39:raise
                time.sleep(0.025)
        if last_error:raise last_error
    finally:
        try:tmp.unlink(missing_ok=True)
        except OSError:pass
def git(repo,*args):
    try:return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.STDOUT,text=True,timeout=20).strip()
    except (OSError,subprocess.SubprocessError) as e:raise Blocked("无法核验源码，请安装 Git 并选择冻结源码目录。") from e
def check_source(repo):
    repo=Path(repo).resolve()
    require(git(repo,"rev-parse","HEAD")==SOURCE_COMMIT and git(repo,"rev-parse","HEAD^{tree}")==SOURCE_TREE,"源码版本不匹配；需要独立冻结 checkout。")
    require(not git(repo,"status","--porcelain","--untracked-files=no"),"冻结源码有受跟踪文件修改。")
    require((repo/"src/navigation/gated_longitudinal_adapter.py").is_file(),"冻结 R1 源码不完整。")
    return {"commit":SOURCE_COMMIT,"tree":SOURCE_TREE}
def check_models(models):
    for l,parts in ANCHORS.items():
        for role,h in parts.items():
            p=Path(models)/l/(role+".pt")
            require(p.is_file(),f"缺少模型 {l}/{role}.pt")
            require(sha(p)==h,f"模型校验失败 {l}/{role}.pt")
    return ANCHORS
def request(lineage,scene):
    require(isinstance(lineage,str) and lineage in ANCHORS,"无效模型谱系。")
    require(isinstance(scene,str) and scene in PROFILES,"无效场景。")
    return {"schema":"r1_studio_request_v1","lineage":lineage,"scene":scene,"profile":PROFILES[scene],
            "component_sha256":ANCHORS[lineage],"source_commit":SOURCE_COMMIT,"source_tree":SOURCE_TREE,
            "backend":"metadrive","model":"mixed300 v4.2","split":"r1_rebuild_dev_consumed",
            "route_assist":False,"safety_supervisor":False,"training":False,"reserved_access":False}
def custom_request(lineage,scene,*,traffic_density,target_speed,max_steps,seed_start,episode_count):
    require(isinstance(lineage,str) and lineage in ANCHORS,"无效模型谱系。")
    require(isinstance(scene,str) and scene in PROFILES,"无效场景。")
    require(type(traffic_density) in (int,float) and 0.0<=traffic_density<=0.45,"交通密度必须在 0–0.45 之间。")
    require(type(target_speed) in (int,float) and 3.0<=target_speed<=20.0,"目标速度必须在 3–20 m/s 之间。")
    require(type(max_steps) is int and 100<=max_steps<=1500,"最大仿真步数必须在 100–1500 之间。")
    require(type(seed_start) is int and 58000<=seed_start<=99995,"探索实验 seed 起点必须在 58000–99995 之间。")
    require(type(episode_count) is int and 1<=episode_count<=5 and seed_start+episode_count-1<=99999,"探索实验回合数必须在 1–5 之间。")
    base=PROFILES[scene]
    profile={**base,"density":float(traffic_density),"speed":float(target_speed),
             "steps":max_steps,"seeds":list(range(seed_start,seed_start+episode_count))}
    return {"schema":"r1_studio_custom_request_v1","lineage":lineage,"scene":scene,"profile":profile,
            "parameters":{"traffic_density":float(traffic_density),"target_speed":float(target_speed),
                          "max_steps":max_steps,"seed_start":seed_start,"episode_count":episode_count},
            "component_sha256":ANCHORS[lineage],"source_commit":SOURCE_COMMIT,"source_tree":SOURCE_TREE,
            "backend":"metadrive","model":"mixed300 v4.2","split":"exploratory_custom_not_benchmark",
            "route_assist":False,"safety_supervisor":False,"training":False,"reserved_access":False,
            "evaluation_class":"exploratory_noncanonical"}
def verify_custom_report(folder,req):
    folder=Path(folder)
    require(req==custom_request(req["lineage"],req["scene"],**req["parameters"]),"探索实验请求被修改。")
    marker=read(folder/"evaluation.complete.json");r=read(folder/"evaluation.json")
    p=req["profile"];e=r["env_config"];episodes=r["episodes"]
    require(marker["status"]=="complete" and marker["episodes"]==len(p["seeds"])==len(episodes)
            and marker["world_steps"]==r["world_steps"]>0,"探索实验结果未完整提交。")
    require(r["backend"]=="metadrive" and r["observation"]=="state" and e["backend"]=="metadrive"
            and e["observation"]=="state" and e["num_agents"]==1 and e["neighbors"]==6 and e["state_schema_version"]==4
            and e["safety_supervisor"] is False and e["route_assist"] is False and e["dataset"] is None
            and e["metadrive_map"]==p["map"] and e["metadrive_traffic_density"]==p["density"]
            and e["target_speed"]==p["speed"] and e["max_steps"]==p["steps"],"探索实验仿真配置不一致。")
    require(r["seeds"]==p["seeds"] and sorted(x["seed"] for x in episodes)==p["seeds"],"探索实验种子不完整。")
    require(r["metrics"]["safety_interventions_total"]==r["metrics"]["route_assist_interventions_total"]==0,
            "探索实验出现运行时辅助。")
    require(r["world_steps"]<=len(episodes)*p["steps"],"超过探索实验仿真预算。")
    for name in ("episodes.csv","evaluation.md","trajectories.json","failure_traces.json"):
        require((folder/name).is_file(),f"缺少探索实验结果 {name}")
    require(len(read(folder/"trajectories.json"))==r["world_steps"],"探索实验轨迹不完整。")
    require(len(read(folder/"failure_traces.json"))==sum(not x["success"] for x in episodes),"探索实验失败记录不完整。")
    return {"metrics":r["metrics"],"episodes":[{k:x[k] for k in ("seed","success","collision","out_of_road","truncated","route_completion","avg_speed_mps")} for x in episodes],
            "world_steps":r["world_steps"],"failure_count":r["failure_count"],
            "evaluation_class":"exploratory_noncanonical","parameters":req["parameters"]}
def verify_any_report(folder,req):
    if req.get("schema")=="r1_studio_custom_request_v1":return verify_custom_report(folder,req)
    return verify_report(folder,req)
def verify_report(folder,req):
    folder=Path(folder);require(req==request(req["lineage"],req["scene"]),"运行请求不符。")
    marker=read(folder/"evaluation.complete.json");r=read(folder/"evaluation.json")
    p=req["profile"];e=r["env_config"];episodes=r["episodes"]
    require(marker["status"]=="complete" and marker["episodes"]==len(p["seeds"])==len(episodes)
            and marker["world_steps"]==r["world_steps"]>0,"结果未完整提交。")
    require(r["backend"]=="metadrive" and r["observation"]=="state" and e["backend"]=="metadrive"
            and e["observation"]=="state" and e["num_agents"]==1 and e["neighbors"]==6 and e["state_schema_version"]==4
            and e["safety_supervisor"] is False and e["route_assist"] is False and e["dataset"] is None
            and e["metadrive_map"]==p["map"] and e["metadrive_traffic_density"]==p["density"]
            and e["target_speed"]==p["speed"] and e["max_steps"]==p["steps"],"仿真配置或辅助控制不一致。")
    require(r["seeds"]==p["seeds"] and sorted(x["seed"] for x in episodes)==p["seeds"],"回合种子不完整。")
    require(r["metrics"]["safety_interventions_total"]==r["metrics"]["route_assist_interventions_total"]==0,"存在非 R1 运行时辅助。")
    require(r["world_steps"]<=len(episodes)*p["steps"],"超过仿真预算。")
    for name in ("episodes.csv","evaluation.md","trajectories.json","failure_traces.json"):
        require((folder/name).is_file(),f"缺少结果 {name}")
    require(len(read(folder/"trajectories.json"))==r["world_steps"],"轨迹不完整。")
    require(len(read(folder/"failure_traces.json"))==sum(not x["success"] for x in episodes),"失败记录不完整。")
    return {"metrics":r["metrics"],"episodes":[{k:x[k] for k in ("seed","success","collision","out_of_road","truncated","route_completion","avg_speed_mps")} for x in episodes],
            "world_steps":r["world_steps"],"failure_count":r["failure_count"]}
