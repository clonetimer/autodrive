const $=id=>document.getElementById(id);
let state=null,selected=null,busy=false,refreshing=false,refreshPending=false,renderedComparisonId=null,trajectoryRequest=0;
let displayedHistory="",displayedDetail="";
const isRun=kind=>kind==="run"||kind==="custom-run";
const labels={running:"运行中",complete:"已完成",failed:"失败",cancelled:"已停止"};
function msg(t){$("notice").textContent=t||"";$("notice").hidden=!t;}
async function api(path,body){
 const opts=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-Studio-Token":state.token},body:JSON.stringify(body)};
 const r=await fetch(path,opts),d=await r.json();if(!r.ok)throw Error(d.error||"请求失败");return d;
}
function node(tag,t){const e=document.createElement(tag);e.textContent=t;return e;}
function option(select,value,title){const o=node("option",title);o.value=value;select.append(o);}
function init(s){
 for(const l of s.lineages)option($("lineage"),l,"R1 v4.2 · "+l);
 for(const [k,p] of Object.entries(s.profiles))option($("scene"),k,p.title);
 $("paths").textContent="源码："+s.engine+"；模型："+s.models;
 $("scene").addEventListener("change",profile);
 $("customPreset").addEventListener("change",()=>{
  const presets={
   "balanced":{speed:10,density:0.15,steps:650,episodes:3},
   "low-density":{speed:12,density:0.05,steps:650,episodes:3},
   "stress":{speed:10,density:0.35,steps:900,episodes:5}
  };
  const p=presets[$("customPreset").value];if(!p)return;
  $("customSpeed").value=p.speed;$("customDensity").value=p.density;
  $("customSteps").value=p.steps;$("customEpisodes").value=String(p.episodes);
 });
 profile();
}
function profile(){const p=state.profiles[$("scene").value];$("profile").textContent="地图 "+p.map+" · 标准交通密度 "+p.density+" · 标准目标速度 "+p.speed+" m/s · 标准步数 "+p.steps+" · 3 回合";
 $("customSpeed").value=p.speed;$("customDensity").value=p.density;$("customSteps").value=p.steps;$("customEpisodes").value="3";$("customSeed").value=58000;$("customPreset").value="";}
function controls(){
 const active=!!state.active;
 $("doctor").disabled=active||busy;
 $("run").disabled=$("customRun").disabled=$("compare").disabled=active||busy||!state.doctor;
 for(const id of ["customPreset","customSpeed","customDensity","customSteps","customEpisodes","customSeed"])$(id).disabled=active||busy;
 $("stop").disabled=!active||busy;$("stop").hidden=!active;
 $("liveStop").disabled=!active||busy||selected!==state.active;
 $("lineage").disabled=$("scene").disabled=active||busy;
 $("ready").textContent=state.doctor?"环境自检通过，已校验 9 个模型。":"先进行环境自检。";
 $("workspaceReplay").hidden=!state.history.some(record=>isRun(record.kind)&&record.status==="complete");
}
function pct(x){return typeof x==="number"?(100*x).toFixed(1)+"%":"—";}
function history(){
 const root=$("history");
 const query=($("historySearch")?.value||"").trim().toLowerCase();
 const status=$("historyStatus")?.value||"all",kind=$("historyKind")?.value||"all";
 const records=state.history.filter(r=>{
  const title=r.kind==="doctor"?"环境自检":(r.kind==="compare"?"算法对比 ":r.kind==="custom-run"?"探索实验 ":"R1 ")+(r.lineage||"")+" · "+(state.profiles[r.scene]?.title||r.scene||"");
  const hay=[r.id,r.kind,r.lineage,r.scene,title,labels[r.status]||r.status].join(" ").toLowerCase();
  return (status==="all"||r.status===status)&&(kind==="all"||r.kind===kind)&&(!query||hay.includes(query));
 });
 const signature=JSON.stringify([state.history.length,records.map(r=>[r.id,r.status])]);
 if(signature===displayedHistory)return;
 displayedHistory=signature;
 root.replaceChildren();
 $("historyCount").textContent=records.length+" / "+state.history.length+" 条记录";
 if(!state.history.length){root.textContent="暂无运行记录";return;}
 if(!records.length){const empty=node("p","没有符合条件的实验记录。请调整关键词或筛选条件。");empty.className="history-empty";root.append(empty);return;}
 for(const r of records){const row=document.createElement("article");row.className="history-row";
 const title=r.kind==="doctor"?"环境自检":(r.kind==="compare"?"算法对比 ":r.kind==="custom-run"?"探索实验 ":"R1 ")+(r.lineage||"")+" · "+(state.profiles[r.scene]?.title||r.scene||"");
 const info=document.createElement("div");info.className="history-record-info";
 const heading=node("strong",title);const meta=node("small",(labels[r.status]||r.status)+" · "+r.id);info.append(heading,meta);row.append(info);
 const badge=node("span",labels[r.status]||r.status);badge.className="history-status status-"+r.status;row.append(badge);
 const b=node("button","查看记录");b.onclick=()=>openRecord(state.history.find(record=>record.id===r.id)||r);
 row.append(b);root.append(row);}
}
async function openRecord(record){
 if(!record)return;
 selected=record.id;
 displayedDetail="";
 R1Replay.clear();R1Live.clear();
 $("experimentProvenance").hidden=true;
 $("viewEmpty").hidden=isRun(record.kind);
 msg("");
 setPage(isRun(record.kind)&&["running","complete"].includes(record.status)?"live":"results");
 try{
  const current=await api("/api/run/"+record.id);
  if(selected===record.id)detail(current);
 }catch(e){msg(e.message);}
}
function renderProvenance(d){
 const panel=$("experimentProvenance"),root=$("provenanceFields");root.replaceChildren();
 const envelope=d.request||{},req=envelope.request||envelope,profile=req.profile||{};
 if(!d.id){panel.hidden=true;return;}
 const env=d.result?.env_config||d.result?.arms?.[0]?.env_config||{};
 const entries=[
  ["运行编号",d.id],["任务类型",d.kind==="compare"?"四算法基准比较":d.kind==="custom-run"?"自定义探索实验":d.kind==="run"?"标准基准仿真":"环境自检"],
  ["运行状态",labels[d.status]||d.status],
  ["评估类别",req.evaluation_class==="exploratory_noncanonical"?"探索性非基准实验（exploratory_noncanonical）":"标准基准"],
  ["模型谱系",req.lineage||d.lineage||"—"],
  ["驾驶场景",profile.title||d.scene||"—"],["场景 ID",req.scene||d.scene||"—"],
  ["随机种子",Array.isArray(profile.seeds)?profile.seeds.join(" / "):"—"],
  ["交通密度",req.parameters?.traffic_density??profile.density??"—"],["目标速度 m/s",req.parameters?.target_speed??profile.speed??"—"],
  ["最大步数",req.parameters?.max_steps??profile.steps??"—"],["实验回合数",req.parameters?.episode_count??profile.seeds?.length??"—"],
  ["仿真后端",req.backend||env.backend||"—"],["观测规格",env.observation||req.observation||"未记录"],
  ["模型版本",req.model||"—"],["冻结源码提交",req.source_commit||"—"],
  ["冻结源码树",req.source_tree||"—"],
  ["开始时间",d.started||"—"],["结束时间",d.ended||"尚未结束"],
  ["训练",req.training===false?"否":"未声明"],["保留域访问",req.reserved_access===false?"否":"未声明"]
 ];
 for(const [label,value] of entries){const wrap=document.createElement("div"),dt=node("dt",label),dd=node("dd",String(value));wrap.append(dt,dd);root.append(wrap);}
 if(req.component_sha256&&typeof req.component_sha256==="object"){
  const wrap=document.createElement("div");wrap.className="provenance-hashes";
  wrap.append(node("dt","模型组件 SHA-256"));
  for(const [name,value] of Object.entries(req.component_sha256))wrap.append(node("dd",name+" "+value));
  root.append(wrap);
 }
 if(Array.isArray(d.result?.arms)){
  const wrap=document.createElement("div");wrap.className="provenance-hashes";wrap.append(node("dt","各算法权重 SHA-256"));
  for(const arm of d.result.arms){
   const hashes=arm.component_sha256&&typeof arm.component_sha256==="object"?Object.entries(arm.component_sha256).map(([name,digest])=>name+": "+digest).join(" · "):String(arm.component_sha256||"未提供");
   wrap.append(node("dd",arm.name+" · "+hashes));
  }
  root.append(wrap);
 }
 panel.hidden=false;
}
$("copyRunId").onclick=async()=>{if(!selected)return;try{await navigator.clipboard.writeText(selected);msg("运行编号已复制。");}catch(e){msg("复制失败，请手动复制实验身份信息中的运行编号。");}};
function detail(d){
 const signature=JSON.stringify([d.id,d.status,d.ended,d.error]);
 $("log").textContent=d.log_tail||"暂无日志";
 if(signature===displayedDetail)return;
 displayedDetail=signature;
 $("experimentProvenance").open=document.body.dataset.page==="results"||(d.kind==="custom-run"&&d.status==="complete");
 renderProvenance(d);
 $("status").textContent=labels[d.status]||d.status;
 const req=d.request?.request||d.request||{};
 $("resultContext").textContent=d.kind==="doctor"?"当前记录：环境自检":(d.kind==="compare"?"当前记录：四种算法基准对比 · ":d.kind==="custom-run"?"当前记录：自定义探索实验 · ":"当前记录：R1 v4.2 标准基准 · ")+d.lineage+" · "+(state.profiles[d.scene]?.title||d.scene)+" · "+((req.profile?.seeds||state.profiles[d.scene]?.seeds||[]).join(" / "));if(d.error)msg(d.error);
 const m=isRun(d.kind)&&d.status==="complete"?d.result.metrics:null;
 const cmp=d.kind==="compare"&&d.status==="complete"?d.result:null;
 $("viewEmpty").hidden=!!m||(isRun(d.kind)&&d.status==="running");
 if(m){R1Live.clear();R1Replay.load(d.id);}
 else if(isRun(d.kind)&&d.status==="running"){R1Replay.clear();R1Live.start(d.id);}
 else{R1Live.clear();R1Replay.clear();}
 $("summaryMetrics").hidden=d.kind==="compare";$("comparison").hidden=!cmp;if(cmp&&renderedComparisonId!==d.id){renderedComparisonId=d.id;renderComparison(cmp,d.id);}else if(!cmp)renderedComparisonId=null;
 $("success").textContent=pct(m?.success_rate);$("collision").textContent=pct(m?.collision_rate);$("offroad").textContent=pct(m?.out_of_road_rate);$("completion").textContent=pct(m?.mean_route_completion);
 $("episodes").hidden=!m;$("empty").hidden=!!m||!!cmp;
 const laneRoot=$("laneDiagnostics"),laneBody=$("laneDiagnosticsBody");laneBody.replaceChildren();
 const laneRows=d.scene_summary?.lane_diagnostics||[],gapRows=d.scene_summary?.adjacent_gap_diagnostics||[],topologyRows=d.scene_summary?.native_lane_topology_diagnostics||[],candidateRows=d.scene_summary?.lane_change_candidate_diagnostics||[],v5Rows=d.scene_summary?.lane_change_observation_v5_diagnostics||[],decisionRows=d.scene_summary?.lane_change_decision_lc2_diagnostics||[];
 laneRoot.hidden=!m||(!laneRows.length&&!gapRows.length&&!topologyRows.length&&!candidateRows.length&&!v5Rows.length&&!decisionRows.length);
 for(const row of laneRows){const item=node("p","Seed "+row.seed+" · 车道索引记录帧 "+row.recorded_lane_index_frames+" · 索引变化 "+row.lane_index_transitions);laneBody.append(item);}
 for(const row of topologyRows){const item=node("p","Seed "+row.seed+" · 原生参考车道拓扑帧 "+row.frames+" · 左/右车道存在 "+row.left_lane_frames+" / "+row.right_lane_frames+" 帧 · 左/右连通已知 "+row.left_connectivity_known_frames+" / "+row.right_connectivity_known_frames+" 帧 · 已确认连接 "+row.left_connected_frames+" / "+row.right_connected_frames+" 帧 · 路线终点 "+row.route_end_frames+" 帧");laneBody.append(item);}
 for(const row of candidateRows){const item=node("p","Seed "+row.seed+" · 真实目标车道前/后车观测帧（左） "+row.left_front_observed_frames+" / "+row.left_rear_observed_frames+" · （右） "+row.right_front_observed_frames+" / "+row.right_rear_observed_frames);laneBody.append(item);}
 for(const row of v5Rows){const item=node("p","Seed "+row.seed+" · State v5 有效观测帧 "+row.frames+" · 左/右速度收益可计算帧 "+row.left_gain_observed_frames+" / "+row.right_gain_observed_frames+" · 左/右路线兼容帧 "+row.left_route_compatible_frames+" / "+row.right_route_compatible_frames);laneBody.append(item);}
 for(const row of decisionRows){const counts=row.action_counts;const item=node("p","Seed "+row.seed+" · LC-2 参考决策（不执行）：保持 "+counts.keep+" · 左变道 "+counts.change_left+" · 右变道 "+counts.change_right);laneBody.append(item);}
 for(const row of gapRows){for(const [side,label] of [["left","左侧区域"],["right","右侧区域"]]){
  const x=row.sides[side],fmt=v=>v===null||v===undefined?"—":Number(v).toFixed(2);
  const item=node("p","Seed "+row.seed+" · "+label+" · 最小前/后间隙 "+fmt(x.min_front_gap_m)+" / "+fmt(x.min_rear_gap_m)+" m · 最小前/后 TTC "+fmt(x.min_front_ttc_s)+" / "+fmt(x.min_rear_ttc_s)+" s");
  laneBody.append(item);
 }}
 $("empty").textContent=d.kind==="doctor"&&d.status==="complete"?"自检通过，可以开始仿真。":d.status==="running"?"正在执行真实 MetaDrive 任务，完整提交后显示结果。":d.status==="failed"?"任务失败，查看下方日志。":"尚无完整驾驶结果。";
 const rows=$("episodes").querySelector("tbody");rows.replaceChildren();
 if(m)for(const e of d.result.episodes){const tr=document.createElement("tr");const outcome=e.success?"成功":e.collision?"碰撞":e.out_of_road?"驶离道路":e.truncated?"超时":"未完成";
 for(const t of [e.seed,outcome,pct(e.route_completion),e.avg_speed_mps.toFixed(2)+" m/s"])tr.append(node("td",String(t)));
 const action=document.createElement("td"),view=node("button","回放本回合");view.className="episode-replay-button";
 view.onclick=()=>{setPage("live");R1Replay.openEpisode(d.id,e.seed,e.collision||e.out_of_road);};
 action.append(view);tr.append(action);rows.append(tr);}
 const downloads=$("downloads");downloads.replaceChildren();
 const names={"episodes.csv":"下载 CSV","trajectories.json":"驾驶轨迹","failure_traces.json":"失败记录","evaluation.json":"完整报告","worker.log":"运行日志","receipt.json":"运行回执","doctor.json":"自检报告","scene_record.json":"道路及车辆记录","comparison.html":"科研报告 HTML","comparison.md":"报告 Markdown","comparison.csv":"汇总 CSV","comparison_episodes.csv":"逐回合 CSV","comparison.json":"完整对比 JSON","comparison_evidence.zip":"原始证据 ZIP"};
 for(const n of d.downloads){if(!names[n])continue;const a=node("a",names[n]);a.href="/download/"+d.id+"/"+n;a.download=n;downloads.append(a);}
}
async function refresh(){
 if(refreshing){refreshPending=true;return;}refreshing=true;
 try{const next=await api("/api/state");const first=!state;state=next;state.history=state.history.filter(r=>r.kind!=="drive");if(first)init(state);controls();history();
 if(!selected)selected=state.history.find(r=>r.id===state.active)?.id||state.history[0]?.id||null;
 const selectedId=selected;
 if(selectedId){const current=await api("/api/run/"+selectedId);if(selected===selectedId)detail(current);}
 else $("viewEmpty").hidden=false;
 }catch(e){msg(e.message);}finally{refreshing=false;if(refreshPending){refreshPending=false;queueMicrotask(()=>refresh());}}
}
async function submit(path,body){if(busy||!state)return;busy=true;msg("");controls();try{const r=await api(path,body);if(r.id){selected=r.id;if((path==="/api/run"||path==="/api/run-custom")){R1Live.start(r.id);setPage("live");}else if(path==="/api/compare"){setPage("results");}}}catch(e){msg(e.message);}finally{busy=false;await refresh();}}
$("doctor").onclick=()=>submit("/api/doctor",{});
$("run").onclick=()=>submit("/api/run",{lineage:$("lineage").value,scene:$("scene").value});
$("customRun").onclick=()=>submit("/api/run-custom",{lineage:$("lineage").value,scene:$("scene").value,
 traffic_density:Number($("customDensity").value),target_speed:Number($("customSpeed").value),
 max_steps:Number($("customSteps").value),seed_start:Number($("customSeed").value),
 episode_count:Number($("customEpisodes").value)});
$("compare").onclick=()=>submit("/api/compare",{lineage:$("lineage").value,scene:$("scene").value});
$("stop").onclick=()=>submit("/api/stop",{});
$("liveStop").onclick=$("stop").onclick;
$("workspaceReplay").onclick=()=>openRecord(state.history.find(record=>isRun(record.kind)&&record.status==="complete"));
$("viewWorkspace").onclick=()=>setPage("workspace");
$("viewHistory").onclick=()=>setPage("history");
$("historySearch").addEventListener("input",history);
$("historyStatus").addEventListener("change",history);
$("historyKind").addEventListener("change",history);
refresh();setInterval(refresh,1000);


function setPage(page){
 const allowed=["workspace","live","results","history"];
 if(!allowed.includes(page))return;
 if(document.body.dataset.page!==page){
  document.body.dataset.page=page;
  $("experimentProvenance").open=page==="results";
  window.scrollTo(0,0);
 }
 for(const b of document.querySelectorAll("[data-page-target]")){
  const active=b.dataset.pageTarget===page;
  b.setAttribute("aria-current",active?"page":"false");
 }
 if(page==="live"&&selected)refresh();
 if(page==="results"&&selected)refresh();
}
for(const b of document.querySelectorAll("[data-page-target]")){
 b.addEventListener("click",()=>setPage(b.dataset.pageTarget));
}

async function renderComparison(d,runId){
 $("compareScope").textContent=d.scope;
 const seedSelect=$("trajectorySeed");seedSelect.replaceChildren();
 for(const seed of d.unique_seeds)option(seedSelect,String(seed),"Seed "+seed);
 seedSelect.onchange=()=>loadTrajectoryOverlay(runId,Number(seedSelect.value));
 if(d.unique_seeds.length)await loadTrajectoryOverlay(runId,d.unique_seeds[0]);
 const visual=$("compareVisual");visual.replaceChildren();
 const metrics=[["成功率","success_rate","success_rate"],["碰撞率","collision_rate","collision"],["驶离道路率","out_of_road_rate","offroad"],["平均路线完成度","mean_completion","mean_completion"]];
 for(const [title,key,field] of metrics){
  const group=document.createElement("section");group.className="compare-metric";
  const heading=node("h4",title);group.append(heading);
  for(const arm of d.arms){
   const value=key==="success_rate"?(arm.summary.success/Math.max(1,arm.summary.n)):(key==="collision_rate"?(arm.summary.collision/Math.max(1,arm.summary.n)):(key==="out_of_road_rate"?(arm.summary.offroad/Math.max(1,arm.summary.n)):arm.summary.mean_completion));
   const row=document.createElement("div");row.className="compare-bar-row";
   const name=node("span",arm.name);const track=document.createElement("div");track.className="compare-bar-track";
   const bar=document.createElement("i");bar.style.width=(Math.max(0,Math.min(1,value))*100)+"%";track.append(bar);
   const number=node("b",(100*value).toFixed(1)+"%");row.append(name,track,number);group.append(row);
  }
  visual.append(group);
 }
 const tbody=$("compareTable").querySelector("tbody");tbody.replaceChildren();
 for(const a of d.arms){const r=a.summary,tr=document.createElement("tr");
  for(const x of [a.name,r.success+"/"+r.n,r.collision,r.offroad,r.catastrophic,pct(r.mean_completion),r.mean_episode_speed_mps.toFixed(2)])tr.append(node("td",String(x)));tbody.append(tr);}
 const h=$("compareSeeds").querySelector("thead"),b=$("compareSeeds").querySelector("tbody");h.replaceChildren();b.replaceChildren();
 const hr=document.createElement("tr");for(const x of ["种子",...d.arms.map(a=>a.name)])hr.append(node("th",x));h.append(hr);
 for(const s of d.unique_seeds){const tr=document.createElement("tr");tr.append(node("td",String(s)));
  for(const a of d.arms){const e=a.episodes.find(e=>e.seed===s),events=[];
   if(e.success)events.push("成功");if(e.collision)events.push("碰撞");if(e.out_of_road)events.push("出界");if(e.truncated)events.push("超时");
   tr.append(node("td",events.join(" / ")||"未完成"));}b.append(tr);}
}

const trajectoryColors={r1:"#35b7a6",base:"#e6b65c",curve:"#6fa8e8",dagger:"#c18ce0"};
let activeTrajectory=null;
async function loadTrajectoryOverlay(runId,seed){
 const requestId=++trajectoryRequest;
 const canvas=$("comparisonTrajectory"),note=$("trajectoryNote"),legend=$("trajectoryLegend");
 note.textContent="正在读取已归档轨迹…";legend.replaceChildren();
 try{
  const response=await fetch("/api/compare/"+runId+"/trajectory?seed="+encodeURIComponent(seed));
  const data=await response.json();if(requestId!==trajectoryRequest)return;if(!response.ok)throw Error(data.error||"轨迹读取失败");
  activeTrajectory=data;
  const step=$("trajectoryStep");step.min="1";step.max=String(Math.max(...data.arms.map(a=>a.points.length)));step.value="1";step.disabled=false;
  step.oninput=()=>drawTrajectoryOverlay(canvas,activeTrajectory,Number(step.value));
  drawTrajectoryOverlay(canvas,data,1);
  for(const arm of data.arms){
   const item=document.createElement("span"),swatch=document.createElement("i"),label=document.createElement("b");
   swatch.style.background=trajectoryColors[arm.method]||"#9aa";label.textContent=arm.name;
   item.append(swatch,label);legend.append(item);
  }
  note.textContent="Seed "+seed+" · "+data.scene+" · "+data.arms.map(a=>a.points.length+" 帧").join(" / ")+" · 来源：已归档 MetaDrive 轨迹";
 }catch(error){note.textContent="轨迹叠加不可用："+error.message;const ctx=canvas.getContext("2d");ctx.clearRect(0,0,canvas.width,canvas.height);}
}
function drawTrajectoryOverlay(canvas,data,step=1){
 const ctx=canvas.getContext("2d"),w=canvas.width,h=canvas.height,pad=54;
 $("trajectoryStepLabel").textContent="Step "+step;
 const telemetry=$("trajectoryTelemetry");telemetry.replaceChildren();
 ctx.clearRect(0,0,w,h);ctx.fillStyle="#f5f8fa";ctx.fillRect(0,0,w,h);
 const all=data.arms.flatMap(a=>a.points),xs=all.map(p=>p.x),ys=all.map(p=>p.y);
 const minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
 const spanX=Math.max(1e-6,maxX-minX),spanY=Math.max(1e-6,maxY-minY),scale=Math.min((w-2*pad)/spanX,(h-2*pad)/spanY);
 const ox=(w-spanX*scale)/2,oy=(h-spanY*scale)/2;
 const xy=p=>[ox+(p.x-minX)*scale,h-oy-(p.y-minY)*scale];
 ctx.strokeStyle="#dce5ea";ctx.lineWidth=1;
 for(let i=0;i<=5;i++){const x=pad+i*(w-2*pad)/5,y=pad+i*(h-2*pad)/5;ctx.beginPath();ctx.moveTo(x,pad);ctx.lineTo(x,h-pad);ctx.stroke();ctx.beginPath();ctx.moveTo(pad,y);ctx.lineTo(w-pad,y);ctx.stroke();}
 for(const arm of data.arms){
  const points=arm.points,color=trajectoryColors[arm.method]||"#657";
  ctx.beginPath();points.forEach((p,i)=>{const [x,y]=xy(p);if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});
  ctx.strokeStyle=color;ctx.lineWidth=2.6;ctx.lineJoin="round";ctx.lineCap="round";ctx.stroke();
  const [sx,sy]=xy(points[0]),[ex,ey]=xy(points.at(-1));
  ctx.fillStyle=color;ctx.beginPath();ctx.arc(sx,sy,4.5,0,Math.PI*2);ctx.fill();
  ctx.strokeStyle=color;ctx.lineWidth=2;ctx.beginPath();ctx.arc(ex,ey,6,0,Math.PI*2);ctx.stroke();
  for(const p of points){if(p.collision||p.out_of_road){const [x,y]=xy(p);ctx.fillStyle=p.collision?"#c84343":"#c58a32";ctx.beginPath();ctx.arc(x,y,5,0,Math.PI*2);ctx.fill();}}
  const current=points[Math.min(step-1,points.length-1)];
  if(current){
   const [cx,cy]=xy(current);ctx.fillStyle=color;ctx.strokeStyle="#ffffff";ctx.lineWidth=2.5;ctx.beginPath();ctx.arc(cx,cy,7,0,Math.PI*2);ctx.fill();ctx.stroke();
   const item=document.createElement("div");item.className="trajectory-telemetry-item";
   const name=node("strong",arm.name);const speed=node("span",Number.isFinite(current.speed)?current.speed.toFixed(2)+" m/s":"速度未记录");
   const action=node("span",Array.isArray(current.action)?"转向 "+current.action[0].toFixed(3)+" · 纵向 "+current.action[1].toFixed(3):"控制量未记录");
   const status=node("span",current.collision?"碰撞":current.out_of_road?"驶离道路":current.terminated?"回合终止":"运行中");
   item.style.setProperty("--method-color",color);item.append(name,speed,action,status);telemetry.append(item);
  }
 }
 ctx.fillStyle="#344c5a";ctx.font="12px system-ui";ctx.fillText("世界坐标 X (m)",w/2-35,h-12);ctx.save();ctx.translate(15,h/2+35);ctx.rotate(-Math.PI/2);ctx.fillText("世界坐标 Y (m)",0,0);ctx.restore();
 ctx.fillStyle="#23856f";ctx.beginPath();ctx.arc(pad-18,pad-15,4,0,Math.PI*2);ctx.fill();ctx.fillStyle="#344c5a";ctx.fillText("起点",pad-9,pad-11);
 ctx.strokeStyle="#344c5a";ctx.beginPath();ctx.arc(pad+48,pad-15,5,0,Math.PI*2);ctx.stroke();ctx.fillText("终点",pad+58,pad-11);
}
