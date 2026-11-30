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
function controls(){const active=!!state.active;$("doctor").disabled=active||busy;$("run").disabled=active||busy||!state.doctor;$("stop").disabled=!active||busy;$("lineage").disabled=active||busy;$("scene").disabled=active||busy;$("ready").textContent=state.doctor?"环境自检通过 · 9 个原始模型已校验":"尚未完成本次环境自检";}
function pct(x){return typeof x==="number"?(100*x).toFixed(1)+"%":"—";}
function history(){
 const root=$("history");root.replaceChildren();
 if(!state.history.length){root.textContent="暂无运行记录";return;}
 for(const r of state.history){const row=document.createElement("div");row.className="history-row";
 const title=r.kind==="doctor"?"环境自检":"R1 "+r.lineage+" · "+(state.profiles[r.scene]?.title||r.scene);
 row.append(node("span",title+"　"+(labels[r.status]||r.status)));
 const b=node("button","查看");b.onclick=()=>{selected=r.id;msg("");refresh();};row.append(b);root.append(row);}
}
function detail(d){
 $("status").textContent=labels[d.status]||d.status;
 $("resultContext").textContent=d.kind==="doctor"?"当前记录：环境自检":"当前记录：R1 v4.2 · "+d.lineage+" · "+(state.profiles[d.scene]?.title||d.scene)+" · "+(state.profiles[d.scene]?.seeds.join(" / ")||"");$("log").textContent=d.log_tail||"暂无日志";if(d.error)msg(d.error);
 const m=d.kind==="run"&&d.status==="complete"?d.result.metrics:null;
 if(m)R1Replay.load(d.id);else R1Replay.clear();
 $("success").textContent=pct(m?.success_rate);$("collision").textContent=pct(m?.collision_rate);$("offroad").textContent=pct(m?.out_of_road_rate);$("completion").textContent=pct(m?.mean_route_completion);
 $("episodes").hidden=!m;$("empty").hidden=!!m;
 $("empty").textContent=d.kind==="doctor"&&d.status==="complete"?"自检通过，可以开始仿真。":d.status==="running"?"正在执行真实 MetaDrive 任务，完整提交后显示结果。":d.status==="failed"?"任务失败，查看下方日志。":"尚无完整驾驶结果。";
 const rows=$("episodes").querySelector("tbody");rows.replaceChildren();
 if(m)for(const e of d.result.episodes){const tr=document.createElement("tr");const outcome=e.success?"成功":e.collision?"碰撞":e.out_of_road?"驶离道路":e.truncated?"超时":"未完成";
 for(const t of [e.seed,outcome,pct(e.route_completion),e.avg_speed_mps.toFixed(2)+" m/s"])tr.append(node("td",String(t)));rows.append(tr);}
 const downloads=$("downloads");downloads.replaceChildren();
 const names={"episodes.csv":"下载 CSV","trajectories.json":"驾驶轨迹","failure_traces.json":"失败记录","evaluation.json":"完整报告","worker.log":"运行日志","receipt.json":"运行回执","doctor.json":"自检报告","scene_record.json":"道路及车辆记录"};
 for(const n of d.downloads){if(!names[n])continue;const a=node("a",names[n]);a.href="/download/"+d.id+"/"+n;a.download=n;downloads.append(a);}
}
async function refresh(){
 if(refreshing)return;refreshing=true;
 try{const next=await api("/api/state");const first=!state;state=next;if(first)init(state);controls();history();
 if(!selected)selected=state.active||state.history[0]?.id||null;
 if(selected)detail(await api("/api/run/"+selected));
 }catch(e){msg(e.message);}finally{refreshing=false;}
}
async function submit(path,body){if(busy||!state)return;busy=true;msg("");controls();try{const r=await api(path,body);if(r.id)selected=r.id;}catch(e){msg(e.message);}finally{busy=false;await refresh();}}
$("doctor").onclick=()=>submit("/api/doctor",{});
$("run").onclick=()=>submit("/api/run",{lineage:$("lineage").value,scene:$("scene").value});
$("stop").onclick=()=>submit("/api/stop",{});
refresh();setInterval(refresh,1000);
