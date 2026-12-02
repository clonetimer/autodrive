"""One fixed, descriptive four-method comparison; all runs and failures retained."""
import csv,hashlib,html,math,zipfile
from pathlib import Path
from contract import *

SOURCES=read(ROOT/"comparison_sources.json")
METHODS={"r1":"AutoDrive R1","base":"基础策略（BC/DAgger）","curve":"基础＋横向适配","dagger":"DAgger 200k"}
ARM_FILES=("identity.json","evaluation.json","evaluation.complete.json","episodes.csv","evaluation.md","evaluation.html","trajectories.json","failure_traces.json","worker.log")
EXPORTS=("comparison.json","comparison.csv","comparison_episodes.csv","comparison.md","comparison.html","comparison_evidence.zip")
MARKER="comparison.complete.json"
LIMITATION="同场景种子与环境参数；历史训练资源不同；已消费开发域、单谱系、每种方法3回合。不是独立验证、等训练预算SOTA结论或安全认证。"
def weights(l,method):
    require(l in ANCHORS and method in METHODS,"无效算法或谱系")
    a=ANCHORS[l]
    return {"r1":dict(a),"base":{"base":a["base"]},"curve":{"base":a["base"],"curve":a["curve"]},
            "dagger":{"dagger":SOURCES["lineages"][l]["checkpoint_sha256"]}}[method]
def fingerprint(l,method):
    w=weights(l,method)
    if method=="dagger":return w["dagger"]
    if method=="base":return w["base"]
    return hashlib.sha256(":".join(w[k] for k in ("base","curve","gpl") if k in w).encode("ascii")).hexdigest()
def check_comparison_models(models):
    for l in ANCHORS:
        p=Path(models)/l/"dagger.pt"
        require(p.is_file() and sha(p)==weights(l,"dagger")["dagger"],f"DAgger 对照模型缺失或校验失败：{l}。请使用完整产品包。")
def compare_request(l,scene):
    return {"schema":"r1_studio_comparison_request_v1","request":request(l,scene),
            "methods":list(METHODS),"checkpoints":{m:weights(l,m) for m in METHODS},"scope":LIMITATION}
def identity(req,method):
    l=req["lineage"]
    return {"schema":"r1_studio_compare_arm_v1","method":method,"request":req,
            "component_sha256":weights(l,method),"fingerprint":fingerprint(l,method),
            "source_commit":SOURCE_COMMIT,"training":False,"reserved_access":False}
def number(x):return type(x) in (int,float) and math.isfinite(x)
def arm(folder,req,method):
    folder=Path(folder)
    require(read(folder/"identity.json")==identity(req,method),"算法身份不一致")
    report=verify_report(folder,req);raw=read(folder/"evaluation.json")
    require(raw["label"]=="Studio compare / "+method,"算法报告标签不一致")
    rows=report["episodes"];g={s:[] for s in req["profile"]["seeds"]}
    for t in read(folder/"trajectories.json"):
        s=t["seed"];require(s in g and t["agent"]=="agent0" and t["scenario_seed"]==s and t["backend"]=="metadrive","轨迹来源无效")
        a=t["action"]
        require(t["step"]==len(g[s])+1 and t["action"]==t["applied_action"] and isinstance(a,list) and len(a)==2
            and all(number(x) and -1<=x<=1 for x in a) and t["safety_intervention"] is False and t["route_assist_intervention"] is False,"实际动作或步序无效")
        require(not g[s] or not (g[s][-1]["terminated"] or g[s][-1]["truncated"]),"终止后轨迹")
        g[s].append(t)
    for e in rows:
        ts=g[e["seed"]];require(ts and (ts[-1]["terminated"] or ts[-1]["truncated"]),"回合结束记录缺失")
        require(all(type(e[k]) is bool for k in ("success","collision","out_of_road","truncated")) and
            number(e["route_completion"]) and 0<=e["route_completion"]<=1 and number(e["avg_speed_mps"]) and e["avg_speed_mps"]>=0,"回合指标无效")
        require(any(t["collision"] for t in ts)==e["collision"] and any(t["out_of_road"] for t in ts)==e["out_of_road"]
                and ts[-1]["truncated"]==e["truncated"] and abs(ts[-1]["route_completion"]-e["route_completion"])<1e-6,"事件与原报告不一致")
    summary=summarize_rows(rows)
    for key,count in (("success_rate","success"),("collision_rate","collision"),("out_of_road_rate","offroad"),("mean_route_completion","mean_completion")):
        expect=summary[count] if count=="mean_completion" else summary[count]/len(rows)
        require(abs(raw["metrics"][key]-expect)<1e-8,"原始聚合不一致")
    require(report["world_steps"]==sum(len(ts) for ts in g.values()),"步数不一致")
    require(all((folder/n).is_file() for n in ARM_FILES),"对照证据缺失")
    return {"method":method,"name":METHODS[method],"component_sha256":weights(req["lineage"],method),
            "summary":summary,"episodes":rows,"world_steps":report["world_steps"],"metrics":raw["metrics"],
            "env_config":raw["env_config"],"files":{n:sha(folder/n) for n in ARM_FILES}}
def summarize_rows(rows):
    require(len(rows)>0,"无回合")
    n=len(rows)
    return {"n":n,"success":sum(e["success"] for e in rows),"collision":sum(e["collision"] for e in rows),
            "offroad":sum(e["out_of_road"] for e in rows),"catastrophic":sum(e["collision"] or e["out_of_road"] for e in rows),
            "timeout":sum(e["truncated"] for e in rows),"mean_completion":sum(e["route_completion"] for e in rows)/n,
            "mean_episode_speed_mps":sum(e["avg_speed_mps"] for e in rows)/n}
def result(folder,req):
    folder=Path(folder);arms=[arm(folder/m,req,m) for m in METHODS]
    require(all(a["env_config"]==arms[0]["env_config"] for a in arms),"同场景环境配置不一致")
    return {"schema":"r1_studio_comparison_v1","request":compare_request(req["lineage"],req["scene"]),
            "arms":arms,"unique_seeds":req["profile"]["seeds"],"total_episodes":sum(a["summary"]["n"] for a in arms),
            "world_steps":sum(a["world_steps"] for a in arms),"scope":LIMITATION,"training":False,"reserved_access":False}
def rows_for_table(d):
    return [{"method":a["method"],"name":a["name"],**a["summary"],"world_steps":a["world_steps"]} for a in d["arms"]]
def trajectory_report_sections(folder,d):
    """Build self-contained SVGs and failure-event rows from validated archived frames."""
    folder=Path(folder);sections=[];failure_rows=[]
    def tr(tag,row):return "<tr>"+"".join(f"<{tag}>{html.escape(str(value))}</{tag}>" for value in row)+"</tr>"
    palette={"r1":"#168b7e","base":"#b78325","curve":"#397bb5","dagger":"#9162b0"}
    for seed in d["unique_seeds"]:
        arms=[]
        for method in METHODS:
            records=read(folder/method/"trajectories.json")
            points=[]
            for row in records:
                if row.get("seed")!=seed:continue
                require(row.get("backend")=="metadrive" and row.get("agent")=="agent0"
                        and number(row.get("x")) and number(row.get("y")),"报告轨迹坐标或来源无效")
                points.append(row)
            require(points and [p["step"] for p in points]==list(range(1,len(points)+1)),
                    f"{METHODS[method]} seed {seed} 轨迹不完整")
            arms.append((method,points))
            for flag,label in (("collision","碰撞"),("out_of_road","驶离道路")):
                hit=next((p for p in points if p.get(flag) is True),None)
                if hit is not None:
                    failure_rows.append([METHODS[method],seed,label,(f'{hit["time"]:.1f} s' if number(hit.get("time")) else "未记录"),hit["x"],hit["y"]])
        all_points=[p for _,points in arms for p in points]
        min_x=min(p["x"] for p in all_points);max_x=max(p["x"] for p in all_points)
        min_y=min(p["y"] for p in all_points);max_y=max(p["y"] for p in all_points)
        span_x=max(max_x-min_x,1e-9);span_y=max(max_y-min_y,1e-9)
        scale=min(820/span_x,430/span_y);ox=(900-span_x*scale)/2;oy=(480-span_y*scale)/2
        def xy(p):return (ox+(p["x"]-min_x)*scale,480-oy-(p["y"]-min_y)*scale)
        paths=[]
        for method,points in arms:
            color=palette[method]
            coords=" ".join(f'{x:.2f},{y:.2f}' for x,y in (xy(p) for p in points))
            sx,sy=xy(points[0]);ex,ey=xy(points[-1])
            marks=[]
            for point in points:
                if point.get("collision") is True or point.get("out_of_road") is True:
                    x,y=xy(point);fill="#c84343" if point.get("collision") else "#c58a32"
                    marks.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="5" fill="{fill}"><title>{html.escape(method)} · step {point["step"]}</title></circle>')
            paths.append(f'<g><polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2.8" stroke-linejoin="round"/><circle cx="{sx:.2f}" cy="{sy:.2f}" r="4.5" fill="{color}"/><circle cx="{ex:.2f}" cy="{ey:.2f}" r="6" fill="white" stroke="{color}" stroke-width="2"/>'+''.join(marks)+f'<title>{html.escape(METHODS[method])}</title></g>')
        legend=" · ".join(f'<span style="color:{palette[m]}">● {html.escape(METHODS[m])}</span>' for m,_ in arms)
        sections.append(f'<section class="trajectory-report"><h3>Seed {seed} · 世界坐标轨迹</h3><svg viewBox="0 0 900 480" role="img" aria-label="Seed {seed} 四算法真实轨迹叠加"><rect width="900" height="480" fill="#f5f8fa"/><g stroke="#dce5ea" stroke-width="1">'+''.join(f'<path d="M{x} 24V456"/>' for x in range(24,877,142)) + ''.join(f'<path d="M24 {y}H876"/>' for y in range(24,457,72))+'</g>'+''.join(paths)+'</svg><p class="legend">{legend}</p><p><small>起点为实心圆，终点为空心圆；红色标记为碰撞，橙色标记为驶离道路。坐标来自已归档 MetaDrive 轨迹。</small></p></section>')
    failures='<h2>失败事件位置</h2><table>'+tr("th",["算法","Seed","事件","仿真时间","X (m)","Y (m)"])+''.join(tr("td",r) for r in failure_rows)+'</table>' if failure_rows else '<h2>失败事件位置</h2><p>归档轨迹中未记录碰撞或驶离道路事件。</p>'
    return ''.join(sections)+failures

def exports(folder,d):
    folder=Path(folder);write(folder/"comparison.json",d);rows=rows_for_table(d)
    ep=[{"method":a["method"],**e} for a in d["arms"] for e in a["episodes"]]
    for filename,table in (("comparison.csv",rows),("comparison_episodes.csv",ep)):
        with (folder/filename).open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(table[0]));w.writeheader();w.writerows(table)
    req=d["request"]["request"];p=req["profile"]
    title="AutoDrive R1 Studio — 驾驶策略对比"
    subtitle=f"谱系 {req['lineage']} · {p['title']} · 种子 {', '.join(map(str,p['seeds']))}"
    cols=["算法","成功","碰撞","驶离道路","严重失败","超时","平均完成度","回合平均速度 (m/s)"]
    values=[[r["name"],f'{r["success"]}/{r["n"]}',r["collision"],r["offroad"],r["catastrophic"],r["timeout"],
             f'{r["mean_completion"]:.1%}',f'{r["mean_episode_speed_mps"]:.2f}'] for r in rows]
    lines=["# "+title,"",subtitle,"",LIMITATION,"","| "+" | ".join(cols)+" |","| "+" | ".join(["---"]*len(cols))+" |"]
    lines+=["| "+" | ".join(map(str,r))+" |" for r in values]
    provenance_rows=[]
    for a in d["arms"]:
        hashes=a["component_sha256"]
        hash_text="; ".join(f"{name}: {digest}" for name,digest in hashes.items()) if isinstance(hashes,dict) else str(hashes)
        provenance_rows.append([a["name"],a["method"],hash_text,a["env_config"].get("backend","—"),a["env_config"].get("observation","—")])
    provenance_text=["","## 可复现性与来源","",f"- 冻结源码提交：{SOURCE_COMMIT}",f"- 谱系：{req['lineage']}",f"- 场景：{req['scene']}",f"- 种子：{', '.join(map(str,p['seeds']))}","- 训练：否","- 保留域访问：否","- 各算法组件权重哈希见下表。","",
        "| 算法 | 方法 ID | 组件权重 SHA-256 | 后端 | 观测规格 |","| --- | --- | --- | --- | --- |"]
    provenance_text += ["| "+" | ".join(map(str,row))+" |" for row in provenance_rows]
    lines += provenance_text
    lines += ["","严重失败 = 碰撞或驶离道路（并集）；速度为各回合平均速度的算术平均。全部回合见 comparison_episodes.csv；逐帧轨迹、失败记录和文件哈希见 comparison_evidence.zip。"]
    (folder/"comparison.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    def tr(tag,r):return "<tr>"+"".join(f"<{tag}>{html.escape(str(v))}</{tag}>" for v in r)+"</tr>"
    trajectory_sections=trajectory_report_sections(folder,d)
    provenance_html='<h2>可复现性与来源</h2><p>冻结源码提交：<code>'+html.escape(SOURCE_COMMIT)+'</code> · 谱系：'+html.escape(req["lineage"])+' · 场景：'+html.escape(req["scene"])+' · 种子：'+html.escape(', '.join(map(str,p["seeds"])))+'</p><p>训练：否 · 保留域访问：否</p><table>'+tr("th",["算法","方法 ID","组件权重 SHA-256","后端","观测规格"])+''.join(tr("td",row) for row in provenance_rows)+'</table>'
    doc='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>'+html.escape(title)+'</title><style>body{font:16px system-ui,sans-serif;margin:32px auto;max-width:1080px;padding:0 20px;color:#20313e}table{border-collapse:collapse;width:100%;table-layout:fixed}th,td{padding:12px;border-bottom:1px solid #dce4ea;text-align:left;overflow-wrap:anywhere}th{background:#f2f6f8}p{line-height:1.6}.scope{background:#f4f7f9;padding:12px}small{color:#546876}.trajectory-report{margin:28px 0;break-inside:avoid}.trajectory-report svg{display:block;width:100%;height:auto;border:1px solid #dce5ea}.legend{display:flex;flex-wrap:wrap;gap:14px}@media print{body{margin:0}}</style><h1>'+html.escape(title)+'</h1><p>'+html.escape(subtitle)+'</p><p class="scope">'+html.escape(LIMITATION)+'</p><table>'+tr("th",cols)+''.join(tr("td",r) for r in values)+'</table><h2>逐回合结果</h2><table>'+tr("th",["算法","种子","成功","碰撞","出界","超时","完成度"])+''.join(tr("td",[METHODS[e["method"]],e["seed"],"是" if e["success"] else "否","是" if e["collision"] else "否","是" if e["out_of_road"] else "否","是" if e["truncated"] else "否",f'{e["route_completion"]:.1%}']) for e in ep)+'</table>'+trajectory_sections+provenance_html+'<p><small>全部逐帧记录和证据文件哈希见 comparison.json 与 comparison_evidence.zip。</small></p></html>'
    (folder/"comparison.html").write_text(doc,encoding="utf-8")
    with zipfile.ZipFile(folder/"comparison_evidence.zip","w",zipfile.ZIP_DEFLATED) as z:
        for name in EXPORTS[:-1]:z.write(folder/name,name)
        for m in METHODS:
            for name in ARM_FILES:z.write(folder/m/name,m+"/"+name)
        z.write(folder/"request.json","request.json")
def load_comparison(folder,req):
    folder=Path(folder);m=read(folder/MARKER)
    require(m["status"]=="complete" and m["request_sha256"]==sha(folder/"request.json")
            and m["exports"]=={n:sha(folder/n) for n in EXPORTS},"比较报告完整性校验失败")
    d=result(folder,req);require(d==read(folder/"comparison.json"),"原始回合与比较报告不一致")
    with zipfile.ZipFile(folder/"comparison_evidence.zip") as z:
        expected={*EXPORTS[:-1],"request.json",*(a+"/"+n for a in METHODS for n in ARM_FILES)}
        require(set(z.namelist())==expected and len(z.namelist())==len(expected) and z.testzip() is None,"证据 ZIP 不完整")
        for n in expected:require(hashlib.sha256(z.read(n)).hexdigest()==sha(folder/n),"证据 ZIP 与原文件不一致")
    return d

def trajectory_overlay(folder,seed):
    """Return validated, archived world-coordinate trajectories for one common seed."""
    folder=Path(folder)
    req=read(folder/"request.json")
    d=load_comparison(folder,req)
    require(type(seed) is int and seed in d["unique_seeds"],"无效比较种子")
    out=[]
    for method in METHODS:
        records=read(folder/method/"trajectories.json")
        points=[]
        for t in records:
            if t.get("seed")!=seed:continue
            require(t.get("backend")=="metadrive" and t.get("agent")=="agent0","轨迹来源无效")
            x,y=t.get("x"),t.get("y")
            require(number(x) and number(y),"轨迹缺少有效世界坐标")
            point={"step":t["step"],"x":x,"y":y}
            for key in ("yaw","time","speed","lane_offset","route_completion","action","collision","out_of_road","terminated","truncated"):
                if key in t:point[key]=t[key]
            points.append(point)
        require(points and [p["step"] for p in points]==list(range(1,len(points)+1)),
                f"{METHODS[method]} 的 seed {seed} 轨迹不完整")
        out.append({"method":method,"name":METHODS[method],"points":points})
    return {"schema":"r1_studio_trajectory_overlay_v1","seed":seed,
            "scene":req["scene"],"lineage":req["lineage"],"arms":out,
            "source":"archived MetaDrive trajectories.json","training":False,"reserved_access":False}
