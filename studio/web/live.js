/* Live view renders only snapshots recorded from the active MetaDrive worker. */
const R1Live=(()=>{
 const $=id=>document.getElementById(id);
 let id=null,timer=null,busy=false,lastStep=0,cachedMap=null,snapshot=null,generation=0;
 let activeView="road";
 function selectView(view){
  activeView=view;
  $("liveRoadPanel").hidden=view!=="road";$("liveEquipmentPanel").hidden=view!=="equipment";
  $("liveRoadTab").setAttribute("aria-pressed",String(view==="road"));
  $("liveEquipmentTab").setAttribute("aria-pressed",String(view==="equipment"));
 }
 function clear(){
  if(timer!==null)clearInterval(timer);
  timer=null;id=null;busy=false;lastStep=0;cachedMap=null;snapshot=null;generation++;
  $("live").hidden=true;$("liveTelemetry").replaceChildren();selectView("road");
  $("liveStatus").textContent="等待实时帧";$("liveNote").textContent="等待 MetaDrive 遥测";
  for(const key of ["liveStepKpi","liveTimeKpi","liveSpeedKpi","liveTrafficKpi"]) $(key).textContent="—";
  delete $("liveCanvas").dataset.step;
  delete $("liveCanvas").dataset.runId;
  delete $("liveCanvas").dataset.episodeSeed;
  delete $("liveCanvas").dataset.mapSha256;
  const c=$("liveCanvas");c.getContext("2d").clearRect(0,0,c.width,c.height);
 }
 function label(status){return ({running:"仿真运行中",complete:"仿真已完成",failed:"仿真失败",cancelled:"仿真已停止"})[status]||status;}
 function drawRoad(d) {
  const canvas = $("liveCanvas");
  R1Road.drawScene(canvas, d.map, d.latest, d.trail.map(frame => [frame.ego.x, frame.ego.y]),
    $("liveCamera").value === "follow");
 }
 function draw(d) {
  snapshot = d;
  drawRoad(d);
  $("liveCanvas").dataset.step = String(d.step);
  $("liveCanvas").dataset.runId = d.run_id;
  $("liveCanvas").dataset.episodeSeed = String(d.episode_seed);
  $("liveCanvas").dataset.mapSha256 = d.map_sha256 || "";
  $("liveStepKpi").textContent=String(d.step);
  $("liveTimeKpi").textContent=d.latest.time.toFixed(1)+" s";
  $("liveSpeedKpi").textContent=d.latest.ego.speed.toFixed(1)+" m/s";
  $("liveTrafficKpi").textContent=String(d.latest.traffic.length);
  updateEquipment(d);
  const root=$("liveTelemetry");root.replaceChildren();
  const f=d.latest,items=[["场景种子",d.episode_seed],
   ["车道偏移",Number.isFinite(f.lane_offset)?f.lane_offset.toFixed(2)+" m":"—"],
   ["路线完成度",Number.isFinite(f.route_completion)?(100*f.route_completion).toFixed(1)+"%":"—"],
   ["转向指令",f.action[0].toFixed(3)],["纵向指令",f.action[1].toFixed(3)]];
  for(const [a,b] of items){const box=document.createElement("div"),k=document.createElement("span"),v=document.createElement("strong");k.textContent=a;v.textContent=String(b);box.append(k,v);root.append(box);}
  const events=[];if(f.collision)events.push("碰撞");if(f.out_of_road)events.push("驶离道路");if(f.success)events.push("到达目标");
  $("liveNote").textContent=events.length?"MetaDrive 遥测 · "+events.join("、"):"MetaDrive 实时遥测 · 场景 "+d.episode_seed;
  $("liveStatus").textContent=label(d.status);
 }
 function hasMap(d) {
  return cachedMap && cachedMap.episode === d.episode_seed && cachedMap.digest === d.map_sha256;
 }
 async function poll(){
  if(!id||busy)return;busy=true;
  const current = id, revision = generation;
  try{
   const r=await fetch("/api/live/"+current,{cache:"no-store"});let d=await r.json();
   if(revision!==generation)return;
   if(!r.ok)throw Error(d.error||"实时数据读取失败");
   $("live").hidden=false;$("liveStatus").textContent=label(d.status);
   if(d.available){
    if(!hasMap(d)){
     const mr=await fetch("/api/live/"+current+"?map=1",{cache:"no-store"}),md=await mr.json();
     if(revision!==generation)return;
     if(!mr.ok)throw Error(md.error||"道路几何读取失败");
     if(md.available){cachedMap={map:md.map,episode:md.episode_seed,digest:md.map_sha256};lastStep=0;d=md;}
    }
    if(hasMap(d)&&d.step>=lastStep){draw({...d,map:cachedMap.map});lastStep=d.step;}
   }else $("liveNote").textContent=d.reason==="waiting"?"等待 MetaDrive 的第一帧遥测。":"当前回合遥测暂不可用。";
   if(["complete","failed","cancelled"].includes(d.status)){clearInterval(timer);timer=null;}
  }catch(e){if(revision===generation){$("liveStatus").textContent="实时连接中断";$("liveNote").textContent=e.message;}}
  finally{if(revision===generation)busy=false;}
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
  $("deviceSteeringValue").textContent=`指令 ${steering.toFixed(3)} · 示意转角 ${steerDeg.toFixed(1)}°`;
  $("deviceLongitudinalValue").textContent=`指令 ${longitudinal.toFixed(3)}`;
  $("deviceTrafficValue").textContent=`${f.traffic.length} 辆活动交通车辆 · 路线点 ${f.route.length}`;
  $("equipmentStep").textContent=`第 ${d.step} 步 · ${f.time.toFixed(1)} s`;
  $("vehicleEquipmentSvg").dataset.step=String(d.step);
  $("vehicleEquipmentSvg").dataset.runId=d.run_id;
 }
 window.addEventListener("DOMContentLoaded",()=>{
  $("liveRoadTab").onclick=()=>selectView("road");
  $("liveEquipmentTab").onclick=()=>selectView("equipment");
  const redraw = () => { if (snapshot) drawRoad(snapshot); };
  $("liveCamera").onchange = redraw;
  new ResizeObserver(redraw).observe($("liveCanvas"));
 });
 return {start,clear,selectView};
})();
