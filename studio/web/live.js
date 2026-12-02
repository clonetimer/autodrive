/* Live view renders only snapshots recorded from the active MetaDrive worker. */
const R1Live=(()=>{
 const $=id=>document.getElementById(id);
 let id=null,timer=null,busy=false,lastStep=0,cachedMap=null,cachedSeed=null;
 let activeView="road";
 function selectView(view){
  activeView=view;
  $("liveRoadPanel").hidden=view!=="road";$("liveEquipmentPanel").hidden=view!=="equipment";
  $("liveRoadTab").setAttribute("aria-pressed",String(view==="road"));
  $("liveEquipmentTab").setAttribute("aria-pressed",String(view==="equipment"));
 }
 function clear(){
  if(timer!==null)clearInterval(timer);
  timer=null;id=null;busy=false;lastStep=0;cachedMap=null;cachedSeed=null;
  $("live").hidden=true;$("liveTelemetry").replaceChildren();selectView("road");
  $("liveStatus").textContent="等待实时帧";$("liveNote").textContent="只读观测 · 运行中数据来自真实 MetaDrive";
  const c=$("liveCanvas");c.getContext("2d").clearRect(0,0,c.width,c.height);
 }
 function label(status){return ({running:"仿真运行中",complete:"仿真已完成",failed:"仿真失败",cancelled:"仿真已停止"})[status]||status;}
 function draw(d){
  const canvas=$("liveCanvas"),c=canvas.getContext("2d"),w=canvas.width,h=canvas.height;
  c.clearRect(0,0,w,h);c.fillStyle="#e9eef0";c.fillRect(0,0,w,h);
  const features=d.map.features,ego=d.latest.ego;
  let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
  for(const g of features){for(const p of (g.polygon||g.polyline||[])){
   xmin=Math.min(xmin,p[0]);xmax=Math.max(xmax,p[0]);ymin=Math.min(ymin,p[1]);ymax=Math.max(ymax,p[1]);
  }}
  if(!Number.isFinite(xmin)){xmin=ego.x-50;xmax=ego.x+50;ymin=ego.y-30;ymax=ego.y+30;}
  const spanX=Math.max(1,xmax-xmin),spanY=Math.max(1,ymax-ymin);
  const follow=$("liveCamera")?.value==="follow";
  const scale=follow?Math.min(w/100,h/58):Math.min((w-40)/spanX,(h-40)/spanY);
  const cx=follow?ego.x:(xmin+xmax)/2,cy=follow?ego.y:(ymin+ymax)/2;
  const xy=p=>[w/2+(p[0]-cx)*scale,h/2-(p[1]-cy)*scale];
  function line(points,color,width,dash=[]){if(!points||points.length<2)return;c.beginPath();c.moveTo(...xy(points[0]));for(const p of points.slice(1))c.lineTo(...xy(p));c.strokeStyle=color;c.lineWidth=width;c.setLineDash(dash);c.stroke();c.setLineDash([]);}
  function polygon(points,color){if(!points||points.length<3)return;c.beginPath();c.moveTo(...xy(points[0]));for(const p of points.slice(1))c.lineTo(...xy(p));c.closePath();c.fillStyle=color;c.fill();}
  for(const f of features.filter(x=>x.kind==="sidewalk"))polygon(f.polygon,"#cbd3d7");
  for(const f of features.filter(x=>x.kind==="lane"))polygon(f.polygon,"#59666f");
  for(const f of features.filter(x=>x.kind==="crosswalk"))polygon(f.polygon,"#aeb9bf");
  for(const f of features.filter(x=>x.kind==="marking"||x.kind==="boundary"))line(f.polyline,f.yellow?"#eac16a":"#f1f3f4",Math.max(1,.12*scale),f.broken?[5,5]:[]);
  line(d.latest.route,"#5bd2c4",2.5,[7,5]);
  line(d.trail.map(f=>[f.ego.x,f.ego.y]),"#74baf0",3);
  function car(v,own){const [x,y]=xy([v.x,v.y]),l=Math.max(5,v.length*scale),b=Math.max(3,v.width*scale);c.save();c.translate(x,y);c.rotate(-v.yaw);c.fillStyle=own?"#168bd0":"#df9844";c.strokeStyle=own?"#d9f2ff":"#6c4a27";c.lineWidth=1.2;c.fillRect(-l/2,-b/2,l,b);c.strokeRect(-l/2,-b/2,l,b);c.fillStyle="#fff";c.fillRect(l*.18,-b*.32,l*.2,b*.64);c.restore();}
  for(const v of d.latest.traffic)car(v,false);car(ego,true);
  c.fillStyle="#fff";c.fillRect(8,8,270,28);c.font="14px system-ui";c.fillStyle="#314957";c.fillText("真实 MetaDrive · "+(follow?"跟随自车":"全局道路"),16,27);
  $("liveCanvas").dataset.step=String(d.step);$("liveCanvas").dataset.runId=d.run_id;
  $("liveRunId").textContent=d.run_id.slice(0,12);
  $("liveStepKpi").textContent=String(d.step);
  $("liveTimeKpi").textContent=d.latest.time.toFixed(1)+" s";
  $("liveSpeedKpi").textContent=d.latest.ego.speed.toFixed(1)+" m/s";
  $("liveTrafficKpi").textContent=String(d.latest.traffic.length);
  updateEquipment(d);
  const root=$("liveTelemetry");root.replaceChildren();
  const f=d.latest,items=[["场景种子",d.episode_seed],["仿真步",d.step],["仿真时间",f.time.toFixed(1)+" s"],["车速",f.speed.toFixed(2)+" m/s"],["车道偏移",Number.isFinite(f.lane_offset)?f.lane_offset.toFixed(2)+" m":"—"],["路线完成度",Number.isFinite(f.route_completion)?(100*f.route_completion).toFixed(1)+"%":"—"],["转向",f.action[0].toFixed(3)],["纵向指令",f.action[1].toFixed(3)],["交通车辆",f.traffic.length]];
  for(const [a,b] of items){const box=document.createElement("div"),k=document.createElement("span"),v=document.createElement("strong");k.textContent=a;v.textContent=String(b);box.append(k,v);root.append(box);}
  const events=[];if(f.collision)events.push("碰撞");if(f.out_of_road)events.push("驶离道路");if(f.success)events.push("到达目标");
  $("liveNote").textContent="来源：MetaDrive post-step snapshot · step "+d.step+" · "+(events.join(" / ")||"当前无终止事件")+" · 实时只读";
  $("liveStatus").textContent=label(d.status);
 }
 async function poll(){
  if(!id||busy)return;busy=true;
  try{
   const r=await fetch("/api/live/"+id,{cache:"no-store"});let d=await r.json();
   if(!r.ok)throw Error(d.error||"实时数据读取失败");
   $("live").hidden=false;$("liveStatus").textContent=label(d.status);
   if(d.available){
    if(!cachedMap||cachedSeed!==d.episode_seed){
     const mr=await fetch("/api/live/"+id+"?map=1",{cache:"no-store"}),md=await mr.json();
     if(!mr.ok)throw Error(md.error||"道路几何读取失败");
     if(md.available){cachedMap=md.map;cachedSeed=md.episode_seed;lastStep=0;d=md;}
    }
    if(cachedMap&&cachedSeed===d.episode_seed&&d.step>=lastStep){d.map=cachedMap;draw(d);lastStep=d.step;}
   }else $("liveNote").textContent=d.reason==="waiting"?"等待真实 MetaDrive 首帧；未使用模拟动画。":"实时数据暂不可用。";
   if(["complete","failed","cancelled"].includes(d.status)){clearInterval(timer);timer=null;}
  }catch(e){$("liveStatus").textContent="实时连接中断";$("liveNote").textContent=e.message;}
  finally{busy=false;}
 }
 function start(runId){
  if(id===runId){$("live").hidden=false;return;}
  clear();id=runId;$("live").hidden=false;
  timer=setInterval(poll,100);poll();
 }
 function updateEquipment(d){
  const f=d.latest,steering=f.action[0],longitudinal=f.action[1],speed=f.ego.speed;
  const steerDeg=steering*28;
  const wheelRadius=.32,wheelRate=speed/wheelRadius,phase=(wheelRate*f.time*180/Math.PI)%360;
  for(const [id,x,y,front] of [["wheelFL",340,191,true],["wheelFR",560,191,true],["wheelRL",340,346,false],["wheelRR",560,346,false]]){
   const wheel=$(id),turn=front?`rotate(${steerDeg.toFixed(2)} ${x} ${y}) `:"";
   wheel.setAttribute("transform",turn+`rotate(${phase.toFixed(2)} ${x} ${y})`);
  }
  $("steeringLinkage").setAttribute("transform",`rotate(${(steering*9).toFixed(2)} 450 188)`);
  const spin=$("deviceWheelValue");spin.textContent=`${wheelRate.toFixed(2)} rad/s · 运动学映射`;
  spin.style.setProperty("--wheel-phase",phase+"deg");
  $("deviceBodyValue").textContent=`${f.ego.length.toFixed(2)} × ${f.ego.width.toFixed(2)} m · ${speed.toFixed(2)} m/s`;
  $("deviceSteeringValue").textContent=`action = ${steering.toFixed(3)} · 示意转角 ${steerDeg.toFixed(1)}°`;
  $("deviceLongitudinalValue").textContent=`action = ${longitudinal.toFixed(3)}`;
  $("deviceTrafficValue").textContent=`${f.traffic.length} 辆活动交通车辆 · 路线点 ${f.route.length}`;
  $("equipmentStep").textContent=`step ${d.step} · ${f.time.toFixed(1)} s`;
  $("vehicleEquipmentSvg").dataset.step=String(d.step);
  $("vehicleEquipmentSvg").dataset.runId=d.run_id;
 }
 window.addEventListener("DOMContentLoaded",()=>{
  $("liveRoadTab").onclick=()=>selectView("road");
  $("liveEquipmentTab").onclick=()=>selectView("equipment");
  const s=document.createElement("select");s.id="liveCamera";s.setAttribute("aria-label","实时视角");
  for(const [v,t] of [["follow","跟随自车"],["overview","全局道路"]]){const o=document.createElement("option");o.value=v;o.textContent=t;s.append(o);}
  $("live").querySelector(".cockpit-session").append(s);
  s.onchange=()=>{if(id)poll();};
 });
 return {start,clear,selectView};
})();
