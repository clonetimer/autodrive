const $=id=>document.getElementById(id);
let state=null,selected=null,busy=false,refreshing=false;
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
 $("scene").addEventListener("change",profile);profile();
}
function profile(){const p=state.profiles[$("scene").value];$("profile").textContent="地图 "+p.map+" · 交通密度 "+p.density+" · 目标速度 "+p.speed+" m/s · 3 回合";}
function controls(){const active=!!state.active;$("doctor").disabled=active||busy;$("run").disabled=active||busy||!state.doctor;$("compare").disabled=active||busy||!state.doctor;$("stop").disabled=!active||busy;$("lineage").disabled=active||busy;$("scene").disabled=active||busy;$("ready").textContent=state.doctor?"环境自检通过 · 9 个原始模型已校验":"尚未完成本次环境自检";}
function pct(x){return typeof x==="number"?(100*x).toFixed(1)+"%":"—";}
function history(){
 const root=$("history");root.replaceChildren();
 const query=($("historySearch")?.value||"").trim().toLowerCase();
 const status=$("historyStatus")?.value||"all",kind=$("historyKind")?.value||"all";
 const records=state.history.filter(r=>{
  const title=r.kind==="doctor"?"环境自检":(r.kind==="compare"?"算法对比 ":"R1 ")+(r.lineage||"")+" · "+(state.profiles[r.scene]?.title||r.scene||"");
  const hay=[r.id,r.kind,r.lineage,r.scene,title,labels[r.status]||r.status].join(" ").toLowerCase();
  return (status==="all"||r.status===status)&&(kind==="all"||r.kind===kind)&&(!query||hay.includes(query));
 });
 $("historyCount").textContent=records.length+" / "+state.history.length+" 条记录";
 if(!state.history.length){root.textContent="暂无运行记录";return;}
 if(!records.length){const empty=node("p","没有符合条件的实验记录。请调整关键词或筛选条件。");empty.className="history-empty";root.append(empty);return;}
 for(const r of records){const row=document.createElement("article");row.className="history-row";
 const title=r.kind==="doctor"?"环境自检":(r.kind==="compare"?"算法对比 ":"R1 ")+(r.lineage||"")+" · "+(state.profiles[r.scene]?.title||r.scene||"");
 const info=document.createElement("div");info.className="history-record-info";
 const heading=node("strong",title);const meta=node("small",(labels[r.status]||r.status)+" · "+r.id);info.append(heading,meta);row.append(info);
 const badge=node("span",labels[r.status]||r.status);badge.className="history-status status-"+r.status;row.append(badge);
 const b=node("button","查看记录");b.onclick=()=>{selected=r.id;msg("");setPage(r.kind==="run"&&r.status==="running"?"live":"results");refresh();};row.append(b);root.append(row);}
}
function detail(d){
 $("status").textContent=labels[d.status]||d.status;
 $("resultContext").textContent=d.kind==="doctor"?"当前记录：环境自检":(d.kind==="compare"?"当前记录：四种算法对比 · ":"当前记录：R1 v4.2 · ")+d.lineage+" · "+(state.profiles[d.scene]?.title||d.scene)+" · "+(state.profiles[d.scene]?.seeds.join(" / ")||"");$("log").textContent=d.log_tail||"暂无日志";if(d.error)msg(d.error);
 const m=d.kind==="run"&&d.status==="complete"?d.result.metrics:null;
 const cmp=d.kind==="compare"&&d.status==="complete"?d.result:null;
 if(m){R1Live.clear();R1Replay.load(d.id);}
 else if(d.kind==="run"&&d.status==="running"){R1Replay.clear();R1Live.start(d.id);}
 else{R1Live.clear();R1Replay.clear();}
 $("summaryMetrics").hidden=d.kind==="compare";$("comparison").hidden=!cmp;if(cmp)renderComparison(cmp);
 $("success").textContent=pct(m?.success_rate);$("collision").textContent=pct(m?.collision_rate);$("offroad").textContent=pct(m?.out_of_road_rate);$("completion").textContent=pct(m?.mean_route_completion);
 $("episodes").hidden=!m;$("empty").hidden=!!m||!!cmp;
 $("empty").textContent=d.kind==="doctor"&&d.status==="complete"?"自检通过，可以开始仿真。":d.status==="running"?"正在执行真实 MetaDrive 任务，完整提交后显示结果。":d.status==="failed"?"任务失败，查看下方日志。":"尚无完整驾驶结果。";
 const rows=$("episodes").querySelector("tbody");rows.replaceChildren();
 if(m)for(const e of d.result.episodes){const tr=document.createElement("tr");const outcome=e.success?"成功":e.collision?"碰撞":e.out_of_road?"驶离道路":e.truncated?"超时":"未完成";
 for(const t of [e.seed,outcome,pct(e.route_completion),e.avg_speed_mps.toFixed(2)+" m/s"])tr.append(node("td",String(t)));
 const action=document.createElement("td"),view=node("button","回放本回合");view.className="episode-replay-button";
 view.onclick=()=>{setPage("live");R1Replay.selectSeed(e.seed);if(e.collision||e.out_of_road)R1Replay.jumpFailure();};
 action.append(view);tr.append(action);rows.append(tr);}
 const downloads=$("downloads");downloads.replaceChildren();
 const names={"episodes.csv":"下载 CSV","trajectories.json":"驾驶轨迹","failure_traces.json":"失败记录","evaluation.json":"完整报告","worker.log":"运行日志","receipt.json":"运行回执","doctor.json":"自检报告","scene_record.json":"道路及车辆记录","comparison.html":"科研报告 HTML","comparison.md":"报告 Markdown","comparison.csv":"汇总 CSV","comparison_episodes.csv":"逐回合 CSV","comparison.json":"完整对比 JSON","comparison_evidence.zip":"原始证据 ZIP"};
 for(const n of d.downloads){if(!names[n])continue;const a=node("a",names[n]);a.href="/download/"+d.id+"/"+n;a.download=n;downloads.append(a);}
}
async function refresh(){
 if(refreshing)return;refreshing=true;
 try{const next=await api("/api/state");const first=!state;state=next;if(first)init(state);controls();history();
 if(!selected)selected=state.active||state.history[0]?.id||null;
 const selectedId=selected;
 if(selectedId){const current=await api("/api/run/"+selectedId);if(selected===selectedId)detail(current);}
 }catch(e){msg(e.message);}finally{refreshing=false;}
}
async function submit(path,body){if(busy||!state)return;busy=true;msg("");controls();try{const r=await api(path,body);if(r.id){selected=r.id;if(path==="/api/run"){R1Live.start(r.id);setPage("live");}else if(path==="/api/compare"){setPage("results");}}}catch(e){msg(e.message);}finally{busy=false;await refresh();}}
$("doctor").onclick=()=>submit("/api/doctor",{});
$("run").onclick=()=>submit("/api/run",{lineage:$("lineage").value,scene:$("scene").value});
$("compare").onclick=()=>submit("/api/compare",{lineage:$("lineage").value,scene:$("scene").value});
$("stop").onclick=()=>submit("/api/stop",{});
$("historySearch").addEventListener("input",history);
$("historyStatus").addEventListener("change",history);
$("historyKind").addEventListener("change",history);
refresh();setInterval(refresh,1000);


function setPage(page){
 const allowed=["workspace","live","results","history"];
 if(!allowed.includes(page))return;
 document.body.dataset.page=page;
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

function renderComparison(d){
 $("compareScope").textContent=d.scope;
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
