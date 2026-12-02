/* Actual archived telemetry only. No background road/traffic fabrication. */
const R1Replay=(()=>{
 const $=id=>document.getElementById(id);
 let selected=null,data=null,episode=null,at=0,timer=null,epoch=0,loading=false;
 const pct=x=>(100*x).toFixed(1)+"%";
 function stop(){if(timer!==null)clearInterval(timer);timer=null;$("replayPlay").textContent="播放";}
 function clear(){epoch++;selected=null;data=null;episode=null;at=0;loading=false;stop();$("replay").hidden=true;$("sceneView").hidden=true;$("trafficCount").textContent="";$("failureSummary").textContent="—";$("failureBefore").disabled=true;$("failureJump").disabled=true;delete $("egoCanvas").dataset.actorCount;delete $("egoCanvas").dataset.mapFeatures;$("sceneNote").textContent="真实仿真记录 · 非实时画面";$("replaySeed").replaceChildren();$("replayTelemetry").replaceChildren();$("laneGapDiagnostics").hidden=true;$("laneGapValues").replaceChildren();$("replayEventTimeline").replaceChildren();$("replayEvent").textContent="";$("replayTime").textContent="—";$("replaySlider").value="0";$("replaySlider").max="0";for(const n of ["egoCanvas","speedCanvas","controlCanvas"]){const canvas=$(n);canvas.getContext("2d").clearRect(0,0,canvas.width,canvas.height);} }
 async function load(id){
  if(selected===id)return;
  clear();selected=id;loading=true;const revision=epoch;
  try{
   const r=await fetch("/api/replay/"+id),d=await r.json();
   if(revision!==epoch)return;
   if(!r.ok)throw Error(d.error||"无法读取回放");
   data=d;$("replay").hidden=false;$("sceneView").hidden=!d.map_geometry_available;$("sceneNote").textContent=d.map_geometry_available?"真实 MetaDrive 道路几何与活动车辆 · 同步回放（非实时）":"历史记录仅含自车轨迹 · 无道路/邻车几何";$("replayLegend").textContent=d.map_geometry_available?"灰色：车道区域 · 蓝色：自车与已行驶轨迹 · 橙色：交通车辆 · 青色虚线：局部路线采样":"灰线：完整轨迹 · 蓝线：已回放部分 · 方块：当前自车";const s=$("replaySeed");s.replaceChildren();
   for(const e of d.episodes){const o=document.createElement("option");o.value=String(e.seed);o.textContent="回合 "+e.seed;s.append(o);}
   choose(s.value);
  }catch(e){if(revision===epoch){$("replay").hidden=false;$("replayEvent").textContent=e.message;}}
  finally{if(revision===epoch)loading=false;}
 }
 function failureIndex(){return episode?episode.frames.findIndex(f=>f.collision||f.out_of_road):-1;}
 function choose(seed){stop();episode=data?.episodes.find(e=>String(e.seed)===seed)||null;at=0;if(!episode)return;
  $("replaySlider").max=String(episode.frames.length-1);const i=failureIndex(),f=i>=0?episode.frames[i]:null;
  $("failureSummary").textContent=f?"首次失败："+(f.collision?"碰撞":"驶离道路")+" · "+f.time.toFixed(1)+" s":"本回合无碰撞或驶离道路事件";
  $("failureBefore").disabled=i<0;$("failureJump").disabled=i<0;renderEventTimeline();draw();
 }
 function jumpFailure(before){const i=failureIndex();if(i<0)return;stop();at=Math.max(0,i-(before?40:0));draw();}
 function renderEventTimeline(){
  const root=$("replayEventTimeline");root.replaceChildren();
  if(!episode)return;
  const events=[];
  episode.frames.forEach((f,index)=>{
   if(f.collision)events.push({index,time:f.time,label:"碰撞",kind:"collision"});
   if(f.out_of_road)events.push({index,time:f.time,label:"驶离道路",kind:"offroad"});
   if(f.success)events.push({index,time:f.time,label:"到达目标",kind:"success"});
   if(f.truncated)events.push({index,time:f.time,label:"回合超时",kind:"timeout"});
  });
  if(!events.length){const empty=document.createElement("span");empty.className="replay-note";empty.textContent="本回合没有记录到碰撞、驶离道路、到达目标或超时事件";root.append(empty);return;}
  const title=document.createElement("strong");title.textContent="事件时间线";root.append(title);
  for(const event of events){
   const button=document.createElement("button");button.type="button";button.className="replay-event-chip event-"+event.kind;
   button.textContent=event.label+" · "+event.time.toFixed(1)+" s";
   button.setAttribute("aria-label",event.label+"，仿真时间 "+event.time.toFixed(1)+" 秒，跳转到对应帧");
   button.addEventListener("click",()=>seek(event.index));root.append(button);
  }
 }
 function box(canvas){const c=canvas.getContext("2d");const w=canvas.width,h=canvas.height;c.clearRect(0,0,w,h);c.fillStyle="#f8fafb";c.fillRect(0,0,w,h);return {c,w,h};}
 function line(c,points,color,width){if(!points.length)return;c.beginPath();c.moveTo(...points[0]);for(let i=1;i<points.length;i++)c.lineTo(...points[i]);c.strokeStyle=color;c.lineWidth=width;c.lineJoin="round";c.lineCap="round";c.stroke();}
 function dot(c,x,y,color,r){c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,2*Math.PI);c.fill();}
 function text(c,x,y,t,color="#4e6570",size=12){c.font=size+"px system-ui, sans-serif";c.fillStyle=color;c.fillText(t,x,y);}
 function plotPath(frames,f){
  const {c,w,h}=box($("egoCanvas"));
  const xs=frames.map(p=>p.x),ys=frames.map(p=>p.y),xmin=Math.min(...xs),xmax=Math.max(...xs),ymin=Math.min(...ys),ymax=Math.max(...ys);
  const margin=32,s=Math.min((w-2*margin)/Math.max(1,xmax-xmin),(h-2*margin)/Math.max(1,ymax-ymin));
  const x0=(w-s*(xmax-xmin))/2,y0=(h-s*(ymax-ymin))/2;
  const xy=p=>[x0+(p.x-xmin)*s,h-y0-(p.y-ymin)*s];
  line(c,frames.map(xy),"#b5c2ca",2.5);line(c,frames.slice(0,at+1).map(xy),"#1d6d91",3.5);
  const [ax,ay]=xy(frames[0]);dot(c,ax,ay,"#16836c",4);const [bx,by]=xy(frames.at(-1));dot(c,bx,by,"#7a8790",4);
  for(const p of frames){if(p.collision||p.out_of_road){const [x,y]=xy(p);dot(c,x,y,"#ba443d",3);}}
  const [cx,cy]=xy(f);c.save();c.translate(cx,cy);c.rotate(-f.yaw);c.fillStyle="#155c82";c.fillRect(-8,-5,16,10);c.fillStyle="#d1e7f1";c.fillRect(2,-3,4,6);c.restore();
  text(c,12,18,"自车轨迹（世界坐标，m）");
  const unit=Math.pow(10,Math.floor(Math.log10(70/s)));const pixels=unit*s;
  line(c,[[12,h-17],[12+pixels,h-17]],"#4e6570",2);text(c,12,h-23,unit+" m");
 }
 function plotScene(e,frames,f){
  const {c,w,h}=box($("egoCanvas"));
  const follow=$("cameraMode").value==="follow";
  const features=e.map.features;
  let cx=f.x,cy=f.y,scale;
  if(follow){scale=Math.min(w/100,h/58);}
  else{
   const coords=features.flatMap(g=>g.polygon||g.polyline);
   let loX=Infinity,hiX=-Infinity,loY=Infinity,hiY=-Infinity;
   for(const [x,y] of coords){loX=Math.min(loX,x);hiX=Math.max(hiX,x);loY=Math.min(loY,y);hiY=Math.max(hiY,y);}
   cx=(loX+hiX)/2;cy=(loY+hiY)/2;scale=Math.min((w-48)/Math.max(1,hiX-loX),(h-48)/Math.max(1,hiY-loY));
  }
  const xy=p=>[w/2+(p[0]-cx)*scale,h/2-(p[1]-cy)*scale];
  function polygon(coords,fill){const ps=coords.map(xy);c.beginPath();c.moveTo(...ps[0]);for(const p of ps.slice(1))c.lineTo(...p);c.closePath();c.fillStyle=fill;c.fill();}
  c.fillStyle="#e9eef0";c.fillRect(0,0,w,h);
  for(const g of features.filter(g=>g.kind==="sidewalk"))polygon(g.polygon,"#d2d9dc");
  for(const g of features.filter(g=>g.kind==="lane"))polygon(g.polygon,"#56636c");
  for(const g of features.filter(g=>g.kind==="crosswalk"))polygon(g.polygon,"#b1bbc1");
  for(const g of features.filter(g=>g.kind==="marking"||g.kind==="boundary")){
   c.setLineDash(g.broken?[Math.max(2,3*scale),Math.max(2,3*scale)]:[]);
   line(c,g.polyline.map(xy),g.yellow?"#eac16a":"#e7ecef",Math.max(1,.12*scale));c.setLineDash([]);
  }
  c.setLineDash([5,4]);line(c,f.route.map(xy),"#61d8cb",2.5);c.setLineDash([]);
  line(c,frames.slice(0,at+1).map(p=>xy([p.x,p.y])),"#75b9ed",3);
  function car(v,ego){
   const [x,y]=xy([v.x,v.y]),l=v.length*scale,b=v.width*scale;c.save();c.translate(x,y);c.rotate(-v.yaw);
   c.fillStyle=ego?"#218bd1":"#df9a46";c.strokeStyle=ego?"#c7eeff":"#6a4822";c.lineWidth=1.1;
   c.fillRect(-l/2,-b/2,l,b);c.strokeRect(-l/2,-b/2,l,b);
   c.fillStyle=ego?"#d2f0ff":"#ffe1aa";c.fillRect(l*.16,-b*.36,l*.19,b*.72);c.restore();
  }
  for(const v of f.traffic)car(v,false);car(f.ego,true);
  if(f.collision||f.out_of_road){const [x,y]=xy([f.x,f.y]);c.strokeStyle="#ef5950";c.lineWidth=3;c.beginPath();c.arc(x,y,Math.max(10,3*scale),0,2*Math.PI);c.stroke();}
  c.fillStyle="#fff";c.fillRect(8,8,214,26);text(c,16,26,follow?"世界坐标 · 跟随自车":"世界坐标 · 全局道路");
  const unit=Math.pow(10,Math.floor(Math.log10(90/scale)));c.fillStyle="#fff";c.fillRect(8,h-43,Math.max(70,unit*scale+16),35);
  line(c,[[16,h-15],[16+unit*scale,h-15]],"#4e6570",2);text(c,16,h-22,unit+" m");
  $("trafficCount").textContent="活动交通车辆："+f.traffic.length;
  $("egoCanvas").dataset.actorCount=String(f.traffic.length);$("egoCanvas").dataset.mapFeatures=String(features.length);
 }
 function chart(canvas,frames,series,min,max,label){
  const {c,w,h}=box(canvas),left=48,top=55,right=w-14,bottom=h-30;
  const t0=frames[0].time,t1=frames.at(-1).time,tspan=Math.max(.1,t1-t0);
  const xx=p=>left+(p.time-t0)/tspan*(right-left), yy=v=>bottom-(v-min)/Math.max(.01,max-min)*(bottom-top);
  text(c,12,22,label,"#314957",16);
  for(let j=0;j<=3;j++){const v=min+j*(max-min)/3,y=yy(v);line(c,[[left,y],[right,y]],"#dfe7eb",1);text(c,5,y+5,v.toFixed(1),"#536571",14);}
  let lx=left;
  for(const s of series){line(c,frames.map(p=>[xx(p),yy(s.read(p))]),s.color,1.7);text(c,lx,43,s.name,s.color,14);lx+=Math.max(86,s.name.length*15+16);}
  const f=frames[at],x=xx(f);line(c,[[x,top],[x,bottom]],"#354c5d",1.3);
  text(c,left,h-8,t0.toFixed(1)+" s","#536571",14);text(c,right-66,h-8,t1.toFixed(1)+" s","#536571",14);
 }
 function seek(index){if(!episode)return;stop();at=Math.max(0,Math.min(Math.round(index),episode.frames.length-1));draw();}
 function seekChart(canvas,event){
  if(!episode)return;
  const rect=canvas.getBoundingClientRect(),x=(event.clientX-rect.left)/Math.max(1,rect.width)*canvas.width;
  const left=48,right=canvas.width-14,ratio=Math.max(0,Math.min(1,(x-left)/(right-left)));
  seek(ratio*(episode.frames.length-1));
 }
 function draw(){
  if(!episode)return;const frames=episode.frames;at=Math.max(0,Math.min(at,frames.length-1));const f=frames[at];
  for(const id of ["speedCanvas","controlCanvas"]){const canvas=$(id);canvas.setAttribute("aria-valuenow",String(at));canvas.setAttribute("aria-valuetext",frames[at].time.toFixed(2)+" seconds");}
  $("replaySlider").value=String(at);$("replayTime").textContent=f.time.toFixed(1)+" / "+frames.at(-1).time.toFixed(1)+" s";
  if(episode.map)plotScene(episode,frames,f);else plotPath(frames,f);
  chart($("speedCanvas"),frames,[{name:"实际车速",color:"#1d6d91",read:p=>p.speed}],0,Math.max(1,...frames.map(p=>p.speed)),"车速（m/s）");
  chart($("controlCanvas"),frames,[{name:"转向",color:"#1d6d91",read:p=>p.action[0]},{name:"纵向",color:"#bd7a27",read:p=>p.action[1]},{name:"GPL 权限",color:"#16836c",read:p=>p.learned_adapter_longitudinal_authority}],-1,1,"实际控制指令 / 门控权限");
  const root=$("replayTelemetry");root.replaceChildren();
  for(const [label,value] of [["车速",f.speed.toFixed(2)+" m/s"],["车道偏移",f.lane_offset.toFixed(2)+" m"],["完成度",pct(f.route_completion)],["转向",f.action[0].toFixed(3)],["纵向指令",f.action[1].toFixed(3)],["GPL 权限",pct(f.learned_adapter_longitudinal_authority)]]){
   const d=document.createElement("div"),a=document.createElement("span"),b=document.createElement("strong");a.textContent=label;b.textContent=value;d.append(a,b);root.append(d);
  }
  const gapRoot=$("laneGapDiagnostics"),gapValues=$("laneGapValues");gapValues.replaceChildren();
  const proxy=f.neighbor_geometry,topology=f.lane_topology,candidates=f.lane_change_candidates;
  gapRoot.hidden=!proxy&&topology?.status!=="available"&&candidates?.status!=="measured";
  if(proxy){
   for(const [side,label] of [["left","左侧区域"],["right","右侧区域"]]){
    const item=proxy[side],card=document.createElement("div");card.className="lane-gap-card";
    const heading=document.createElement("strong");heading.textContent=label+" · 观测车辆 "+item.observed_actor_count;card.append(heading);
    const fields=[["前车间隙",item.front_gap_m],["后车间隙",item.rear_gap_m],["前向 TTC",item.front_ttc_s],["后向 TTC",item.rear_ttc_s]];
    for(const [name,value] of fields){const row=document.createElement("span");row.textContent=name+"："+(value===null||value===undefined?"无可计算值":Number(value).toFixed(2)+(name.includes("TTC")?" s":" m"));card.append(row);}
    if(candidates?.status==="measured"){
     const laneData=candidates[side];
     const fmt=item=>item?Number(item.net_gap_m).toFixed(2)+" m · TTC "+(item.ttc_s===null?"不可计算":Number(item.ttc_s).toFixed(2)+" s"):"未观测到同车道车辆";
     const candidate=document.createElement("span");
     candidate.textContent="原生车道前车："+fmt(laneData?.front);
     card.append(candidate);
     const rear=document.createElement("span");
     rear.textContent="原生车道后车："+fmt(laneData?.rear);
     card.append(rear);
     const observation=f.lane_change_observation_v5;
     if(observation?.status==="measured"){
      const gain=document.createElement("span");
      const value=observation[side]?.front_speed_gain_vs_current_mps;
      gain.textContent="前车速度收益："+(value===null||value===undefined?"不可判定":Number(value).toFixed(2)+" m/s");
      card.append(gain);
      const route=document.createElement("span"),candidate=observation[side];
      route.textContent="路线兼容性："+(candidate?.route_compatible===true?"兼容":candidate?.route_compatible===false?"不兼容":"不可判定");
      card.append(route);
     }
    }
    gapValues.append(card);
   }
  }
  if(topology?.status==="available"){
   for(const [side,label] of [["left","左侧原生车道"],["right","右侧原生车道"]]){
    const lane=topology[side],card=document.createElement("div");card.className="lane-gap-card";
    const heading=document.createElement("strong");heading.textContent=label;card.append(heading);
    const fields=lane?[
     ["车道身份",lane.lane_id?.join(" → ")||"未知"],
     ["目标车道车辆",String(lane.assigned_vehicle_count)],
     ["下一路段连通",lane.connected_to_next_route===null?"路线终点/不适用":lane.connectivity_known?(lane.connected_to_next_route?"已确认存在连接":"未发现连接"):"不可判定"]
    ]:[["目标车道","当前路段不存在该侧参考车道"]];
    for(const [name,value] of fields){const row=document.createElement("span");row.textContent=name+"："+value;card.append(row);}
    gapValues.append(card);
   }
  }
  const e=[];if(f.collision)e.push("碰撞");if(f.out_of_road)e.push("驶离道路");if(f.success)e.push("到达目标");if(f.truncated)e.push("回合超时");if(f.terminated&&!e.length)e.push("回合结束");
  const decision=f.lane_change_decision_lc2,decisionLabel={keep:"保持车道",change_left:"建议左变道",change_right:"建议右变道"};
  const decisionText=decision?.action?" · LC-2参考："+(decisionLabel[decision.action]||decision.action)+"（不执行）":"";
  $("replayEvent").textContent="仿真步 "+f.step+" / "+frames.length+" · "+(e.join("、")||"当前步无终止事件")+decisionText+" · 原始记录，不推断故障原因";
 }
 window.addEventListener("DOMContentLoaded",()=>{
  $("replaySeed").onchange=e=>choose(e.target.value);
  $("cameraMode").onchange=()=>draw();
  $("failureBefore").onclick=()=>jumpFailure(true);
  $("failureJump").onclick=()=>jumpFailure(false);
  $("replaySlider").oninput=e=>seek(Number(e.target.value));
  for(const id of ["speedCanvas","controlCanvas"]){
   const canvas=$(id);canvas.setAttribute("tabindex","0");canvas.setAttribute("role","slider");
   canvas.setAttribute("aria-label",id==="speedCanvas"?"在车速曲线上定位回放时间":"在控制指令曲线上定位回放时间");
   canvas.addEventListener("click",e=>seekChart(canvas,e));
   canvas.addEventListener("keydown",e=>{if(e.key==="ArrowLeft"||e.key==="ArrowRight"){e.preventDefault();seek(at+(e.key==="ArrowRight"?1:-1));}else if(e.key==="Home"){e.preventDefault();seek(0);}else if(e.key==="End"){e.preventDefault();seek(episode?episode.frames.length-1:0);}});
  }
  $("replayReset").onclick=()=>{stop();at=0;draw();};
  $("replayPlay").onclick=()=>{if(!episode||loading)return;if(timer!==null){stop();return;}if(at===episode.frames.length-1)at=0;
   $("replayPlay").textContent="暂停";timer=setInterval(()=>{at++;draw();if(at>=episode.frames.length-1)stop();},100);};
 });
 function selectSeed(seed){if(!data)return;const s=$("replaySeed");s.value=String(seed);choose(s.value);}
 return {load,clear,selectSeed,jumpFailure:()=>jumpFailure(false)};
})();
