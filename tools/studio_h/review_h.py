"""Build an offline, road-station-aligned comparison of paired MetaDrive records."""

import argparse
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
from interaction_metrics import summarize


def load(path):
    with gzip.open(path, "rt", encoding="utf-8") as src:
        return json.load(src)


def compress(data):
    md = summarize(data)
    m = data["metrics"]
    counts = Counter(e[1] for e in data["events"])
    frames = []
    for row in data["rows"]:
        cars = [
            [index, round(ds, 3), round(d, 3)]
            for index, (ds, d, *_) in enumerate(row[9])
            if abs(ds) < 65
        ]
        frames.append(
            [
                round(row[0], 4),
                round(row[3], 4),
                round(row[1] * 3.6, 2),
                round(row[2], 3),
                sum(abs(v[0]) < 60 for v in row[9]),
                cars,
            ]
        )
    return {
        "frames": frames,
        "events": md["events"],
        "thirds": md["thirds"],
        "count": len(data["rows"][0][9]),
        "moves": md["late_moves"],
        "actors": md["late_actors"],
        "gap": m["gap_m"],
        "stopCount": len(m["stops"]),
        "starts": counts["start"],
        "completions": counts["complete"],
        "aborts": counts["abort"],
        "bad": data["bad"],
        "npc": data["npc"],
    }


def build(before, after, out):
    a, b = map(load, (before, after))
    if a["seed"] != b["seed"] or a["route"]["geometry"] != b["route"]["geometry"]:
        raise ValueError("Expected paired scenario and road geometry")
    if a["route"]["finish"] != b["route"]["finish"] or a["route"]["n"] != 3:
        raise ValueError("Expected matching three-lane roads")
    if any(d["rows"][-1][0] < d["route"]["finish"] for d in (a, b)):
        raise ValueError("Comparison requires two completed routes")
    payload = {
        "seed": a["seed"],
        "length": a["route"]["finish"],
        "traces": [compress(a), compress(b)],
    }
    packed = json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", r"\u003c")
    out.write_text(HTML.replace("$$DATA$$", packed), encoding="utf-8")
    for name, t in zip(("G", "H"), payload["traces"]):
        print(
            name,
            len(t["frames"]),
            [round(u["near_mean"], 2) for u in t["thirds"]],
            t["moves"],
            t["actors"],
            t["aborts"],
        )


HTML = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AutoDrive · 拥堵交通同路段对照</title>
<style>
:root{font:14px/1.55 'Segoe UI','Microsoft YaHei',sans-serif;color:#152f40;background:#f2f5f7;font-variant-numeric:tabular-nums;--ink:#102d40;--g:#516ca1;--h:#006f63;--muted:#526b7d;--line:#dfE7eb}
*{box-sizing:border-box}body{margin:0}button,input,select{font:inherit}button,select{background:white;color:var(--ink);border:1px solid #cad9df;border-radius:8px;padding:7px 12px;cursor:pointer}button:hover,select:hover{background:#edf3f5}button:disabled{opacity:.5;cursor:default}
button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #48a79b;outline-offset:2px}
h1,h2,p{margin:0}h1{font-size:clamp(21px,2.1vw,30px);letter-spacing:-.5px;line-height:1.3}h2{font-size:17px}small,.muted{font-size:13px;color:var(--muted)}
body>header{background:white;border-bottom:1px solid var(--line)}
main,header>div{max-width:1200px;margin:auto;padding:0 28px}
header>div,.row,.title,header strong,.legend,.tag,.controls,.radios,.quick,.go{display:flex;align-items:center}
header>div,.row,.title{justify-content:space-between;gap:10px}header>div{height:55px}header strong{font-size:17px;gap:10px;letter-spacing:-.4px}
header strong em{font-style:normal;color:var(--h)}header strong svg{width:29px}header small{letter-spacing:.3px}
.title{margin:24px 0 16px}.title p{margin-top:6px;color:var(--muted)}#chip{white-space:nowrap;color:var(--h);background:#e1f0ed;padding:7px 13px;border-radius:7px;font-weight:600}
.panel{background:white;border:1px solid #dbe4e9;border-radius:15px;padding:19px 23px;box-shadow:0 3px 10px #1a374404}
.legend{gap:16px;color:#516979;font-size:12px}.legend span:before{content:"";display:inline-block;width:11px;height:9px;border-radius:3px;background:#f3ad54;margin-right:6px}.legend span:first-child:before{background:#16aa92}.legend span:last-child:before{background:#ffdfe6;border:1px solid #dc5f75;box-sizing:border-box}
.quick,.radios{gap:5px}.quick{background:#f0f4f6;border-radius:9px;padding:4px}.quick button{font-weight:600;background:transparent;padding:4px 14px;border-color:transparent;color:#496372;font-size:13px}
.quick button.on{background:white;color:var(--h);box-shadow:0 1px 4px #9eacb942}
.strip{margin:14px 0 0}.textline{display:flex;gap:15px;align-items:center;padding:0 0 7px}
.tag{color:var(--g);font-size:14px;gap:7px;font-weight:700;white-space:nowrap}
.tag:before{content:"";width:11px;height:11px;background:currentColor;border-radius:50%}
.h{color:var(--h)}.g{color:var(--g)}
.runtime{display:flex;gap:21px;color:var(--muted);font-size:13px}.runtime b{font-weight:650;color:var(--ink)}
.flag{margin-left:auto;color:#b23052;font-weight:600;font-size:13px}
canvas{display:block;width:100%;touch-action:pan-y}.road{height:132px;border-radius:9px;background:#112737}
.scale{display:flex;justify-content:space-between;padding:3px 0 0;font-size:11px;color:#526b7d}
.controls{margin:15px 0;gap:9px;flex-wrap:wrap}.go{font-weight:600;gap:8px;padding:8px 18px;color:white;background:var(--h);border:none}
.go:hover{background:#045c52}.controls output{font-size:19px;font-weight:bold;margin-left:auto}output small{font-weight:400;margin-left:3px}
#chart{height:87px;cursor:crosshair}#slider{width:100%;margin:0;display:block;cursor:ew-resize;accent-color:var(--h);height:14px}
.key{display:flex;gap:19px;color:var(--muted);font-size:13px;align-items:center}.key span:before{content:"";display:inline-block;background:currentColor;width:16px;height:3px;vertical-align:middle;margin-right:6px;border-radius:2px}
.summary{margin:15px 0;display:grid;grid-template-columns:1.22fr 1fr;gap:15px}
.summary>.panel{min-width:0}.summary h2{margin-bottom:9px}.summary .row h2{margin:0}
table{width:100%;border-collapse:collapse}th{font-size:12px;color:var(--muted);font-weight:500}
td,th{text-align:right;padding:7px 9px;border-bottom:1px solid #ebf0f3}td{font-weight:600}td:first-child,th:first-child{font-weight:400;text-align:left;padding-left:0}
td.g,td.h{font-size:15px}tr:last-child td{border:0}tbody tr.accent{background:#f0f8f6}.split{margin:11px 0 8px;border-top:1px solid #dbe4e9;padding-top:11px}
#events{height:278px;overflow:auto;margin-top:12px;padding-right:4px}
#events button{display:grid;grid-template-columns:minmax(102px,1fr) 1fr auto;gap:8px;border:none;border-radius:0;background:white;width:100%;text-align:left;border-bottom:1px solid var(--line);padding:10px 5px}#events button:hover,#events button.current{background:#eaf6f3}
#events button small{font-size:12px}#events button span{display:flex;flex-direction:column;justify-content:center}
#events button span:last-child{text-align:right}.empty{padding:25px 5px;color:var(--muted)}
#eventCount{margin-top:9px}.summary select{font-size:13px;padding:6px 8px}
aside{font-size:13px;line-height:1.8;color:#4c6575;margin-bottom:23px;padding:0 3px}aside b{color:#253f54}
@media(max-width:920px){.summary{grid-template-columns:1fr}.panel{padding:15px}.runtime{gap:12px}.flag{font-size:12px}.textline{gap:11px}.title{margin-top:17px}main,header>div{padding:0 16px}.tag{font-size:13px}}
@media(max-width:710px){.textline{display:grid;grid-template-columns:auto auto;justify-content:space-between;gap:2px}.runtime{grid-column:1/3;grid-row:2;justify-content:space-between;font-size:12px;gap:4px}.quick button{padding:4px 8px}.legend{gap:10px}.toprow{flex-wrap:wrap}.title{display:block}#chip{display:none}.road{height:110px}.controls button,.controls select{padding:6px 8px}.controls output{font-size:16px}.panel{padding:12px}.controls{gap:5px}.key{gap:12px;font-size:12px}.quick{justify-content:space-evenly;width:100%}.legend{width:100%;justify-content:space-between}.textline .tag{font-weight:700}main,header>div{padding:0 10px}header small{font-size:11px}header strong{font-size:15px}td,th{padding:6px 3px;font-size:12px}.summary select{max-width:120px}#events button{font-size:12px;grid-template-columns:1fr 1fr auto}#events button small{font-size:11px}.summary h2{font-size:16px}}
</style></head>
<body>
<header><div><strong><svg viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#006f63"/><path d="M5 25 14 6h4l9 19h-5l-6-13-6 13Z" fill="white"/><path d="M16 19v2m0 2v3" stroke="#8ce6c7" stroke-width="2"/></svg><span>AutoDrive <em>Studio</em></span></strong><small>同路段复测　·　10 Hz</small></div></header>
<main>
<div class="title"><div><h1>拥堵车流的中后程交互</h1><p id="intro"></p></div><span id="chip"></span></div>
<section class="panel">
<div class="row toprow">
<div class="quick"><button data-from="0">前段</button><button data-from="1">中段</button><button data-from="2">后段</button><button id="jump">定位首次中后程换道 ↗</button></div>
<div class="legend"><span>自车</span><span>周车</span><span>换道周车</span></div></div>
<div class="strip"><div class="textline"><span class="tag">R2.3-G</span><div class="runtime" id="gInfo"></div><span class="flag" id="gFlag"></span></div>
<canvas id="gRoad" class="road" aria-label="G 版本道路相对位置"></canvas></div>
<div class="strip"><div class="textline"><span class="tag h">R2.3-H</span><div class="runtime" id="hInfo"></div><span class="flag" id="hFlag"></span></div>
<canvas id="hRoad" class="road" aria-label="H 版本道路相对位置"></canvas></div>
<div class="scale"><span>−60 m</span><span>−30 m</span><span>自车</span><span>+30 m</span><span>+60 m</span></div>
<div class="controls">
<button id="play" class="go">▶　播放</button><button id="home">起点</button>
<button id="revisit" title="从越线前 2.5 秒播放，至进入目标车道并稳定 1 秒后暂停">回看换道</button>
<select id="rate" aria-label="回放速度"><option value="1">1×</option><option value="2">2×</option><option value="4">4×</option><option selected value="8">8×</option><option value="16">16×</option><option value="32">32×</option></select>
<output id="station"></output></div>
<div class="row"><div class="key"><b>前后 60 m 内周车数</b><span class="g">G</span><span class="h">H</span></div><small id="current"></small></div>
<canvas id="chart" aria-label="按行驶里程对齐的两批近车数量，点击即可定位"></canvas>
<input id="slider" type="range" min="0" value="0" step="0.1" aria-label="路线位置">
<div class="scale" id="ticks"></div>
</section>
<section class="summary">
<div class="panel">
<h2>车流变化</h2>
<table><thead><tr><th>路段</th><th>平均近车数</th><th>近车换道</th><th>涉及周车</th><th>并入本车道</th></tr></thead><tbody id="thirds"></tbody></table>
<div class="split"><b>自车行为</b><small>　全程统计</small></div>
<table><thead><tr><th>版本</th><th>发起变道</th><th>完成</th><th>取消</th><th>跟停</th><th>最小净空</th></tr></thead><tbody id="ego"></tbody></table>
</div>
<div class="panel">
<div class="row"><h2>近车换道记录</h2><select id="filter" aria-label="筛选路段"><option value="late">中后程</option><option value="all">全程</option><option value="0">前段</option><option value="1">中段</option><option value="2">后段</option></select></div>
<div id="eventCount" class="muted"></div>
<div id="events"></div>
</div>
</section>
<aside><b>读图方法</b>　按里程匹配两次仿真的实测帧。弯道沿道路中心线展开，自车固定在中央，左后右前。播放以当前选中的版本为时间基准，另一版取最接近的里程。曲线上方红点表示近车换道。点击记录查看越线时刻，再点击“回看周车”以原速重放本次换道。<br>
<b>统计方法</b>　路线按里程三等分，各段近车数取逐帧平均。换道要求前后分别连续 6 帧进入相邻车道中心 0.35 m 范围，越线与落稳时距自车均不超过 60 m。中后程计数排除最初 85 秒。最小净空取横向相差小于 2.2 m 的车辆中心距离减 5 m。当前对照使用已知案例，仅用于回归。</aside>
</main>
<script>
const data=$$DATA$$;
const $=id=>document.getElementById(id),{length:L,traces:T}=data;
const part=["前段","中段","后段"],versions=["G","H"],ids=["g","h"],colors=["#526daa","#008675"];
const km=m=>(m/1000).toFixed(3),clip=(x,a,b)=>Math.max(a,Math.min(b,x)),fmt=i=>Math.floor(i/600)+":"+String(Math.floor(i/10)%60).padStart(2,"0")+"."+i%10;
let anchor=1,frame=0,playing=false,last=0,acc=0,marker=null,endAt=null,animation=null;
const late=e=>e.s>L/3&&e.frame>=850;
const events=T.flatMap((t,v)=>t.events.map(e=>({...e,v}))).sort((x,y)=>x.s-y.s);
const first=events.find(e=>e.v===1&&late(e));
$("chip").textContent="案例 "+data.seed+"　·　"+km(L)+" km";
$("intro").textContent="案例 "+data.seed+" 的中后程，G 记录 "+T[0].moves+" 次近车换道，H 记录 "+T[1].moves+" 次，涉及 "+T[1].actors+" 辆周车。";
$("slider").max=L;
$("ticks").innerHTML=[0,L/3,2*L/3,L].map(x=>"<span>"+km(x)+" km</span>").join("");
$("thirds").innerHTML=part.map((name,k)=>T.map((t,v)=>{
 const s=t.thirds[k];
 return '<tr class="'+(v?'accent':'')+'"><td class="'+ids[v]+'">'+name+' · '+versions[v]+'</td><td>'+s.near_mean.toFixed(2)+'</td><td>'+s.moves+'</td><td>'+s.actors+'</td><td>'+s.into_ego+'</td></tr>'
}).join("")).join("");
$("ego").innerHTML=T.map((t,v)=>'<tr><td class="'+ids[v]+'">'+versions[v]+'</td><td>'+t.starts+'</td><td>'+t.completions+'</td><td>'+t.aborts+'</td><td>'+t.stopCount+'</td><td>'+ (t.gap==null?'—':t.gap.toFixed(2)+' m')+'</td></tr>').join("");
const xs=T.map(t=>{let s=0;return t.frames.map(f=>s=Math.max(s,f[0]))});
function match(v,s){
 const a=xs[v];let lo=0,hi=a.length-1;
 while(lo<hi){const mid=(lo+hi)>>1;if(a[mid]<s)lo=mid+1;else hi=mid}
 return lo&&s-a[lo-1]<a[lo]-s?lo-1:lo;
}
function setup(id){
 const c=$(id),dpr=Math.min(2,window.devicePixelRatio||1),w=c.clientWidth,h=c.clientHeight;
 if(c.width!==Math.round(w*dpr)||c.height!==Math.round(h*dpr)){c.width=Math.round(w*dpr);c.height=Math.round(h*dpr)}
 const g=c.getContext("2d");g.setTransform(dpr,0,0,dpr,0,0);g.clearRect(0,0,w,h);return {g,w,h,dpr}
}
function strip(v,i){
 const q=T[v].frames[i], [s,d,speed,pedal,n,cars]=q, key=ids[v];
 const {g,w,h}=setup(key+"Road"),margin=12, laneH=(h-2*margin)/3;
 const highlighted=marker&&marker.v===v&&i>=marker.frame-25&&i<=marker.settled_frame+10;
 const nearEvent=highlighted?marker:T[v].events.find(e=>i>=e.frame-15&&i<=e.settled_frame);
 $(key+"Flag").textContent=nearEvent?"周车 "+(nearEvent.actor+1)+"　L"+(nearEvent.source+1)+" → L"+(nearEvent.target+1):"";
 $(key+"Info").innerHTML=['<b>'+fmt(i)+'</b>','近车 <b>'+n+'</b> 辆','<b>'+speed.toFixed(1)+'</b> km/h',(pedal<0?'制动':'油门')+' <b>'+Math.abs(pedal).toFixed(2)+'</b>'].map(s=>'<span>'+s+'</span>').join("");
 const unit=w/120;
 function line(x,y,u,v,color,width=1){g.beginPath();g.moveTo(x,y);g.lineTo(u,v);g.lineWidth=width;g.strokeStyle=color;g.stroke()}
 g.fillStyle="#102939";g.fillRect(0,0,w,h);
 for(let k=0;k<3;k++){
  const y=margin+laneH*k;
  g.fillStyle=k===Math.round(-d/3.5)?"#1e5258":"#294354";g.fillRect(0,y,w,laneH);
  if(k>0){g.setLineDash([3*unit,5*unit]);g.lineDashOffset=s*unit;line(0,y,w,y,"#a7bdc7",1.25);g.setLineDash([])}
 }
 line(0,margin,w,margin,"#c3d2d9",1.4);line(0,h-margin,w,h-margin,"#c3d2d9",1.4);
 for(let m=-60;m<=60;m+=10){
  let x=w/2+unit*m;
  for(const [y0,dy] of [[margin,-1],[h-margin,1]])line(x,y0,x,y0+dy*(m%30===0?8:4),"#698593");
 }
 g.setLineDash([2,5]);line(w/2,0,w/2,h,"#65d7c7");g.setLineDash([]);
 function rect(x,y,a,b,r,col){g.fillStyle=col;g.beginPath();g.roundRect(x,y,a,b,r);g.fill()}
 function car(x,y,j,selected){
  const own=j===-1,b=clip(unit*4.9,10,62),a=Math.min(laneH*.63,Math.max(11,b*.45)),c=own?"#56efd2":selected?"#ff879a":"#f5b867";
  g.save();g.translate(x,y);
  if(selected||own){
   g.shadowColor=c;g.shadowBlur=9;rect(-b/2,-a/2,b,a,a*.27,c);g.shadowBlur=0;
   g.strokeStyle=selected?"#fff1fa":"#c0fff1";g.lineWidth=1;g.beginPath();g.roundRect(-b/2-3,-a/2-3,b+6,a+6,a*.36);g.stroke();
  }
  rect(-b/2,-a/2,b,a,a*.27,c);
  if(b>21){
    rect(-b*.38,-a*.4,b*.68,a*.8,a*.19,"#183546");
    rect(-b*.24,-a*.4,b*.39,a*.8,a*.12,c);
    for(let side of [-1,1])rect(.41*b,side*.25*a-1.4,2,3,1,"#fff3df");
  }
  if(!own&&(b>=25||selected)){g.font="bold "+(b>40?11:9)+"px Segoe UI, sans-serif";g.textBaseline="middle";g.textAlign="center";g.fillStyle="#182c3c";g.fillText(j+1,-b*.043,.3)}
  if(own){g.beginPath();g.moveTo(b*.5+8,-4);g.lineTo(b*.5+13,0);g.lineTo(b*.5+8,4);g.strokeStyle=c;g.lineWidth=2;g.stroke()}
  g.restore()
 }
 for(const [j,dx,off] of cars)car(w/2+unit*dx,margin+laneH*(.5-off/3.5),j,nearEvent&&j===nearEvent.actor);
 car(w/2,margin+laneH*(.5-d/3.5),-1,false);
}
let plot=null;
function drawPlot(s){
 const {g,w,h,dpr}=setup("chart"),X=x=>x/L*w;
 if(!plot||plot.width!==$("chart").width||plot.height!==$("chart").height){
  plot=document.createElement("canvas");plot.width=$("chart").width;plot.height=$("chart").height;
  const ctx=plot.getContext("2d");ctx.scale(dpr,dpr);
  const max=Math.max(4,...T.map(t=>Math.max(...t.frames.map(f=>f[4])))),Y=n=>h-7-n*(h-22)/max;
  ctx.fillStyle="#f0f7f7";ctx.fillRect(w/3,0,w/3,h);
  ctx.lineWidth=1;ctx.strokeStyle="#dce7e8";
  for(const n of [0,Math.floor(max/2),max]){ctx.beginPath();ctx.moveTo(0,Y(n));ctx.lineTo(w,Y(n));ctx.stroke();ctx.fillStyle="#536c82";ctx.font="11px sans-serif";ctx.fillText(n,4,Y(n)-2)}
  T.forEach((t,v)=>{
   ctx.beginPath();ctx.strokeStyle=colors[v];ctx.lineWidth=1.65;
   t.frames.forEach((r,i)=>{let x=X(r[0]),y=Y(r[4]);i===0?ctx.moveTo(x,y):ctx.lineTo(x,y)});
   ctx.stroke()
  });
  ctx.fillStyle="#d24866";events.forEach(e=>{ctx.beginPath();ctx.arc(X(e.s),5,3,0,Math.PI*2);ctx.fill()});
 }
 g.drawImage(plot,0,0,w,h);g.fillStyle="#162f3e";g.fillRect(X(s)-.75,1,1.5,h-1)
}
function display(){
 const s=clip(T[anchor].frames[frame][0],0,L);
 const positions=T.map((t,v)=>anchor===v?frame:match(v,s));
 positions.forEach((i,v)=>strip(v,i));drawPlot(s);$("slider").value=s;
 $("station").innerHTML=km(s)+'<small> / '+km(L)+' km</small>';
 $("current").textContent=versions[anchor]+" 时间基准";
 document.querySelectorAll("[data-from]").forEach(b=>b.classList.toggle("on",+b.dataset.from===Math.min(2,Math.floor(3*s/L))));
 document.querySelectorAll("#events button").forEach(b=>b.classList.toggle("current",Math.abs(positions[+b.dataset.v]-b.dataset.frame)<12));
}
function pause(){playing=false;endAt=null;cancelAnimationFrame(animation);$("play").textContent="▶　播放"}
function seek(s){pause();frame=match(anchor,s);display()}
function focusEvent(e,show=false){
 pause();marker=e;anchor=e.v;frame=e.frame;$("revisit").textContent="回看周车 "+(e.actor+1);display();
 if(show&&$("gRoad").getBoundingClientRect().top<0)document.querySelector(".panel").scrollIntoView({block:"start"})
}
function list(){
 const mode=$("filter").value, subset=events.filter(e=>mode==="all"||(mode==="late"?late(e):e.third===+mode));
 $("events").replaceChildren();$("eventCount").textContent="G 与 H 合计 "+subset.length+" 次，点击定位至越线帧";
 if(!subset.length){const el=document.createElement("p");el.className="empty";el.textContent="此路段没有符合条件的近车换道记录。";$("events").append(el)}
 for(const e of subset){
  const b=document.createElement("button");b.dataset.frame=e.frame;b.dataset.v=e.v;
  b.innerHTML='<span><b class="'+ids[e.v]+'">'+versions[e.v]+'　'+km(e.s)+' km</b><small>'+fmt(e.frame)+'</small></span><span><b>周车 '+(e.actor+1)+'</b><small>L'+(e.source+1)+' → L'+(e.target+1)+'</small></span><span>'+(e.into_ego?'并入本车道':e.out_of_ego?'驶离本车道':'相邻车道')+'<small>'+(e.ds>=0?'前方 ':'后方 ')+Math.abs(e.ds).toFixed(1)+' m</small></span>';
  b.onclick=()=>focusEvent(e,true);$("events").append(b)
 }
}
function tick(now){
 if(playing){
  acc+=Math.min(.18,(now-last)/1000)*10*(+$("rate").value);
  const limit=endAt??(T[anchor].frames.length-1);
  if(acc>=1){frame=Math.min(frame+Math.floor(acc),limit);acc%=1;display();if(frame===limit){pause();return}}
  last=now;animation=requestAnimationFrame(tick)
 }
}
$("play").onclick=()=>{
 if(playing)return pause();if(frame===T[anchor].frames.length-1)frame=0;
 playing=true;last=performance.now();acc=0;$("play").textContent="Ⅱ　暂停";animation=requestAnimationFrame(tick)
};
$("filter").onchange=()=>{list();display()};
$("home").onclick=()=>seek(0);
$("slider").oninput=()=>seek(+$("slider").value);
$("chart").onclick=e=>{const b=$("chart").getBoundingClientRect();seek((e.clientX-b.left)/b.width*L)};
document.querySelectorAll("[data-from]").forEach(b=>b.onclick=()=>seek(+b.dataset.from*L/3+(+b.dataset.from?1:0)));
$("jump").disabled=!first;$("jump").onclick=()=>focusEvent(first);
$("revisit").hidden=!events.length;
$("revisit").onclick=()=>{
 const e=marker||events[0];focusEvent(e,true);frame=Math.max(0,e.frame-25);
 endAt=Math.min(T[e.v].frames.length-1,e.settled_frame+10);$("rate").value="1";display();$("play").click()
};
window.addEventListener("resize",display);list();if(first)focusEvent(first);else if(events.length)focusEvent(events[0]);else seek(L/2);
</script></body></html>"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("before", type=Path)
    ap.add_argument("after", type=Path)
    ap.add_argument("--output", type=Path, default=Path("AutoDrive-R23-H.html"))
    args = ap.parse_args()
    build(args.before, args.after, args.output)
