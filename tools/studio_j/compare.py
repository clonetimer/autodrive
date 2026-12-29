"""Generate a self-contained review of the I and J paired native drives."""

import argparse
import gzip
import itertools
import json
from math import hypot, isclose
from pathlib import Path


def extract(data, cut):
    """Keep the full temporal resolution, with centimetres for display."""
    rows = data["rows"]
    frames = []
    gaps = []
    for index, row in enumerate(rows):
        nearby = []
        gap, winner = float("inf"), -1
        for j, (ds, d, _, x, y, _) in enumerate(row[9]):
            if abs(ds) <= 39:
                nearby.extend((j, round(ds * 100), round(-d * 100)))
            if abs(d - row[3]) < 2.2:
                clearance = hypot(x - row[10], y - row[11]) - 5
                if clearance < gap:
                    gap, winner = clearance, j
        if winner >= 0:
            gaps.append((gap, index))
        frames.append(
            [
                round(row[0], 4),
                round(-row[3] * 100),
                round(3.6 * row[1], 1),
                round(max(0, -row[2]), 4),
                None if winner < 0 else round(gap, 3),
                winner,
                nearby,
            ]
        )
    minimum, closest = min(gaps)
    if not isclose(minimum, data["metrics"]["gap_m"], abs_tol=1e-6):
        raise ValueError("Inconsistent minimum clearance")
    if not cut and any(a[0] > b[0] for a, b in itertools.pairwise(frames)):
        raise ValueError("Road station not monotone")
    # Use the near participant's physical line crossing, never a script time.
    entry = (
        next((frame for frame, j, _ in data["metrics"]["cutins"] if j == 1), None)
        if cut
        else None
    )
    drops = [a[2] - b[2] for a, b in itertools.pairwise(rows)]
    events = [
        [t, k, a + 1, b + 1]
        for t, k, a, b, *_ in data["events"]
        if k in ("abort", "complete")
    ]
    return {
        "frames": frames,
        "closest": closest,
        "gap": round(minimum, 3),
        "peak": max(range(len(rows)), key=lambda i: frames[i][3]),
        "drop": round(max(drops), 4),
        "entry": entry,
        "events": events,
        "aborts": sum(e[1] == "abort" for e in events),
        "duration": len(rows) / 10,
    }


def build(root: Path, out: Path):
    payload = {}
    for key in ("87010", "86004", "86005"):
        cut = key == "87010"
        item = Path("cutins") if cut else Path()
        sides = []
        for version in ("i", "j"):
            path = root / f"round_{version}23" / item / f"{key}.json.gz"
            with gzip.open(path) as f:
                d = json.load(f)
            if d["seed"] != int(key):
                raise ValueError(f"Wrong trace in {path}")
            if not sides:
                params = d["params"]
                road = d["route"]["geometry"]
            elif params != d["params"] or road != d["route"]["geometry"]:
                raise ValueError(f"Unpaired scenarios for {key}")
            sides.append(extract(d, cut))
        payload[key] = sides
    packed = json.dumps(payload, allow_nan=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    summaries = []
    for short in (False, True):
        folder = root / "round_j23"
        if short:
            folder = folder / "cutins"
        batch = json.loads((folder / "summary.json").read_bytes())
        for key, m in sorted(batch.items()):
            counts = m.get("ego_counts", {})
            summaries.append(
                [
                    key,
                    m["ok"],
                    m["distance_m"],
                    m["frames"],
                    m["gap_m"],
                    m["max_brake_step"],
                    m["quality"]["brake_jerk_peak"],
                    counts.get("complete", 0) if not short else None,
                    counts.get("abort", 0) if not short else None,
                ]
            )
    assert all(k.isdecimal() for k, *_ in summaries)
    out.write_text(
        HTML.replace("%%PAYLOAD%%", packed).replace(
            "%%BATCH%%", json.dumps(summaries, allow_nan=False)
        ),
        encoding="utf-8",
    )


HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AutoDrive Studio · 交通风险与驾驶品质</title>
<style>
:root{--ink:#152d42;--soft:#526b80;--i:#555fa4;--j:#007363;--risk:#b93e32;--line:#dee6ed}
*{box-sizing:border-box}
body{margin:0 auto;background:#f3f6f9;font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif;color:var(--ink);font-variant-numeric:tabular-nums}
header{background:#fff;border-bottom:1px solid var(--line)}
main,.mast{max-width:1120px;margin:auto;padding:0 22px}
.mast,.row,nav,.box,.transport,.samples,.signal{display:flex;align-items:center;flex-wrap:wrap;gap:9px}
.mast{font-size:17px;font-weight:700;letter-spacing:-.45px;height:62px}
.logo{background:#007363;color:white;border-radius:8px;width:31px;height:31px;padding:5px}
.mast span,.j{color:var(--j)}.i{color:var(--i)}
.mast small{margin-left:auto;letter-spacing:0;color:var(--soft);font-size:13px;font-weight:500}
.row,.signal,.box{justify-content:space-between}
.title{margin:18px 0 14px}
h1{font-size:25px;margin:0 0 2px;letter-spacing:-.5px}
small,#desc,footer{color:var(--soft);font-size:13px}
button,select{font:inherit;font-weight:500;border-radius:8px;border:1px solid #cddae3;padding:7px 12px;background:white;color:var(--ink);cursor:pointer}
button:hover,select:hover{border-color:var(--j);background:#e9f4f1}
:focus-visible{outline:3px solid #e59f37;outline-offset:1px}
nav{gap:4px;background:#e4ebf1;border-radius:10px;padding:4px}
nav button{background:none;font-weight:600;font-size:14px;border:0}
nav button.active{background:white;color:var(--j);box-shadow:0 1px 4px #20415d15}
section{background:white;border:1px solid var(--line);box-shadow:0 3px 7px #19294003;border-radius:14px;margin-bottom:14px;padding:17px 20px}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.metric{padding:0 12px;border-left:1px solid var(--line)}.metric:first-child{border:0;padding-left:0}
.metric strong{font-size:21px;font-weight:650}
.vs{margin:0 7px;color:#92a5b6;font-size:13px}
.tiny{font-size:13px;font-weight:400;color:var(--soft)}
.roadset{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:14px 0}
canvas{display:block;width:100%}
.road{height:145px;border-radius:9px;background:#1d3448}
.box{margin:0 0 6px}
.box em{font-size:13px;font-style:normal;color:#526b80}
.current{margin-top:7px;display:grid;grid-template-columns:repeat(3,1fr);gap:4px}
.current small{display:block}.current b{font-size:17px;font-weight:600}
.risk{color:var(--risk)}
.signal{font-size:13px;margin:12px 0 0;border-top:1px solid var(--line);padding-top:12px}
.signal b{font-size:15px}
#plot{height:162px;cursor:crosshair;touch-action:pan-y}
#pos{font-size:16px;font-weight:700;color:var(--ink)}
#scope{font-size:13px;padding:4px 9px}
#seek{width:100%;margin:0;accent-color:var(--j);cursor:pointer}
.transport{margin-top:8px}
.transport>*{font-size:14px}
#play{background:#007363;color:white;border-color:transparent;min-width:78px}
#step{margin-left:auto}
.samples{margin-top:10px;gap:7px}
.samples b{width:28px}
.samples button{font-size:13px;padding:5px 8px}
.samples .selected{background:#e7f5ef;border-color:var(--j);color:var(--j)}
h2{font-size:16px;margin:0}
footer{margin-bottom:28px;padding:0 4px;line-height:1.9}
.key{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.key i{display:inline-block;border-radius:3px;width:11px;height:10px;vertical-align:baseline;margin-right:4px}
summary{cursor:pointer;font-size:16px;font-weight:bold}
table{border-collapse:collapse;width:100%;text-align:right;white-space:nowrap;font-size:14px}
th,td{padding:7px 10px;border-bottom:1px solid var(--line)}
th{background:#f1f6f9;font-weight:600}
th:first-child,td:first-child{text-align:left}
caption{text-align:left;padding:18px 0 7px;font-weight:600}
@media(max-width:810px){
.roadset{grid-template-columns:1fr}.metrics{grid-template-columns:1fr 1fr;gap:10px 0}.metric:nth-child(3){border:0;padding-left:0}
.metric strong{font-size:19px}main,.mast{padding:0 13px}section{padding:13px}h1{font-size:21px}.road{height:107px}
.title{margin:13px 0}.mast{height:53px}.mast small{font-size:11px}.transport{gap:5px}
.transport button,.transport select{padding:6px 9px;font-size:13px}#step{display:none}
nav{width:100%}nav button{flex:1;font-size:12px;padding:7px 0}.current b{font-size:15px}.roadset{gap:10px}
.key{gap:7px}small,#desc,footer{font-size:12px}.samples b{width:18px}.vs{margin:0 3px}
}
</style>
<header><div class="mast"><svg class="logo" viewBox="0 0 22 22" aria-hidden="true"><path d="M2 19 9 3h4l7 16h-4L11 8 6 19Z" fill="#fff"/><path stroke="#88e1c4" stroke-width="2" d="M11 12v3m0 1v3"/></svg><div>AutoDrive <span>Studio</span></div><small>本地闭环对照 · 10 Hz</small></div></header>
<main>
<div class="row title"><div><h1 id="title"></h1><div id="desc"></div></div>
<nav id="tabs"><button data-key="87010">87010 切入</button><button data-key="86004">86004 变道</button><button data-key="86005">86005 变道</button></nav></div>
<section class="metrics" id="metrics"></section>
<section>
<div class="row"><div id="pos"></div><small class="key"><span><i style="background:#35d8bb"></i>自车</span><span><i style="background:#ebbd69"></i>周车</span><span><i style="background:#eb8270"></i>净空最小的周车</span></small></div>
<div class="roadset"><div><div class="box"><b class="i">R2.3-I</b><em id="status0"></em></div><canvas class="road" id="road0"></canvas><div class="current" id="read0"></div></div>
<div><div class="box"><b class="j">R2.3-J</b><em id="status1"></em></div><canvas class="road" id="road1"></canvas><div class="current" id="read1"></div></div></div>
<div class="signal"><b id="graphTitle"></b><div class="key"><strong class="i">━ I</strong><strong class="j">━ J</strong><button id="scope"></button></div></div>
<canvas id="plot" aria-label="点击轨迹及指令曲线定位"></canvas>
<input id="seek" type="range" aria-label="回放位置">
<div class="transport"><button id="play">▶ 播放</button><button id="prev">上帧</button><button id="next">下帧</button><select id="rate" aria-label="播放速度"><option value="0.5">0.5×</option><option value="1">1×</option><option value="4">4×</option><option value="12">12×</option></select><small id="step"></small></div>
</section>
<section><div class="row"><h2>事件定位</h2><small>点击事件跳转到对应的实测帧</small></div><div class="samples" id="actions0"></div><div class="samples" id="actions1"></div></section>
<section><details><summary>查看本轮全部场景</summary>
<p>下表列出 J 版的闭环实测值。制动加加速度由 10 Hz 速度差分估算，峰值用于排查跟停与松刹车时的突变，未单独设通过阈值。</p>
<div id="batch" style="max-width:100%;overflow:auto"></div></details></section>
<footer id="note"></footer></main>
<script>
const D=%%PAYLOAD%%,$=id=>document.getElementById(id);
let key,pair,cut,aligned,base,focus,idx,playing=false,start,begin,token=0,scope=false,low,high;
const fmt=(x,n=2)=>x==null?'—':x.toFixed(n);
const time=f=>fmt(f/10,1)+' s';
const label=(t,f)=>cut?time(f):fmt(t.frames[f][0]/1000,3)+' km';
function at(t,f){return cut?(f-(aligned?t.entry:0))/10:t.frames[f][0]}
function nearest(t,x){
 if(cut)return Math.min(t.frames.length-1,Math.max(0,Math.round(x*10)+(aligned?t.entry:0)));
 let a=0,b=t.frames.length-1;
 while(a<b){const m=(a+b)>>1;if(at(t,m)<x)a=m+1;else b=m}
 return a>0&&Math.abs(at(t,a-1)-x)<Math.abs(at(t,a)-x)?a-1:a;
}
function prepare(id){
 const c=$(id),w=c.clientWidth,h=c.clientHeight;
 c.width=2*w;c.height=2*h;const g=c.getContext('2d');g.scale(2,2);return [g,w,h];
}
function road(j,r){
 const [g,w,h]=prepare('road'+j),lh=(h-18)/3,px=w/(w<370?42:64),cx=w/2;
 g.fillStyle='#293f52';g.fillRect(0,9,w,h-18);
 for(let l=0;l<4;l++){
  g.setLineDash(l===1||l===2?[12,10]:[]);g.strokeStyle='#839dab';g.beginPath();g.moveTo(0,9+l*lh);g.lineTo(w,9+l*lh);g.stroke()
 }
 g.setLineDash([3,4]);g.strokeStyle='#a7e3d7';g.beginPath();g.moveTo(cx,0);g.lineTo(cx,h);g.stroke();g.setLineDash([]);
 function car(k,d,y){
  const x=cx+d*px,cy=9+lh*(.5+y/350),b=px*4.8,a=Math.min(22,lh*.59);
  g.fillStyle=k===-1?'#35d8bb':k===r[5]?'#ff9381':'#ebbd69';
  g.beginPath();g.roundRect(x-b/2,cy-a/2,b,a,Math.min(a/3,5));g.fill();
  g.fillStyle='#183348';g.fillRect(x+b*.24,cy-a*.35,b*.10,a*.7);g.fillRect(x-b*.4,cy-a*.3,b*.07,a*.6);
  g.textAlign='center';g.font='bold 11px sans-serif';g.fillText(k===-1?'›':k+1,x-b*.03,cy+4)
 }
 for(let i=0;i<r[6].length;i+=3)car(r[6][i],r[6][i+1]/100,r[6][i+2]);
 car(-1,0,r[1]);
}
function plot(){
 const [g,w,h]=prepare('plot'),l=37,right=w-12;
 const x=a=>l+(right-l)*(a-low)/(high-low);
 g.font='11px sans-serif';g.textBaseline='middle';
 const top=cut?Math.max(8,Math.min(24,Math.ceil(Math.max(...pair.map(t=>t.gap))+5))):3;
 const y=(v,j)=>j===1?133-50*v:cut?70-57*v/top:15+(v-1)*25;
 g.fillStyle='#f6f8fa';g.fillRect(l,9,right-l,63);g.fillRect(l,83,right-l,51);
 for(const [v,j,name] of [...(cut?[[top,0,top+'+ m'],[2,0,'2 m']]:[[1,0,'L1'],[2,0,'L2'],[3,0,'L3']]),[1,1,'1'],[0,1,'0']]){
  g.fillStyle='#526b80';g.textAlign='right';g.fillText(name,l-6,y(v,j));
  g.strokeStyle=cut&&j===0&&v===2?'#ce8064':'#dde5ec';g.beginPath();g.moveTo(l,y(v,j));g.lineTo(right,y(v,j));g.stroke();
 }
 g.save();g.beginPath();g.rect(l,0,right-l,h);g.clip();
 if(cut&&aligned){g.fillStyle='#dbede7';g.fillRect(x(0)-2,7,4,128)}
 for(let j=0;j<2;j++)for(let a=0;a<2;a++){
  const t=pair[a];g.strokeStyle=a?'#007363':'#555fa4';g.lineWidth=a?1.7:2.2;g.setLineDash(a?[]:[5,2]);g.beginPath();let pen=false;
  for(let f=nearest(t,low);f<=Math.min(t.frames.length-1,nearest(t,high)+1);f++){
   let r=t.frames[f],v=j?r[3]:cut?r[4]:1+r[1]/350;
   if(v===null){pen=false;continue}
   if(!j&&cut)v=Math.max(0,Math.min(top,v));
   g[pen?'lineTo':'moveTo'](x(at(t,f)),y(v,j));pen=true
  }g.stroke();g.setLineDash([]);
  if(!j&&!cut)for(const [f,type]of t.events){if(type==='abort'){g.fillStyle='#b93e32';g.beginPath();g.arc(x(at(t,f)),y(1+t.frames[f][1]/350,0),3.5,0,7);g.fill()}}
 }
 g.restore();g.lineWidth=1;g.strokeStyle='#172e40';g.beginPath();g.moveTo(x(focus),6);g.lineTo(x(focus),136);g.stroke();
 g.textBaseline='alphabetic';g.fillStyle='#526b80';
 for(let i=0;i<=4;i++){let t=low+(high-low)*i/4;g.textAlign=i===0?'left':i===4?'right':'center';g.fillText(cut?fmt(t,1)+' s':fmt(t/1000,3),x(t),153)}
}
function windowAt(){
 let left=Math.min(...pair.map(t=>at(t,0))),right=Math.max(...pair.map(t=>at(t,t.frames.length-1)));
 let span=scope?right-left:Math.min(cut?9:190,right-left);
 low=Math.min(right-span,Math.max(left,focus-span*.44));high=low+span;
 $('scope').textContent=scope?'放大当前路段':'查看全程';
 let t=pair[base],s=$('seek');s.min=nearest(t,low);s.max=nearest(t,high);s.value=idx;
}
function paint(){
 focus=at(pair[base],idx);
 if(focus<low-.0001||focus>high+.0001)windowAt();
 $('seek').value=idx;
 $('pos').textContent=cut?(aligned?(focus===0?'周车 2 切入':(focus<0?'切入前 ':'切入后 ')+time(Math.abs(focus)*10)):'仿真时间 '+time(idx)):'道路里程 '+fmt(focus/1000,3)+' km · '+time(idx);
 $('step').textContent='按 '+(base?'J':'I')+' 版的 0.1 秒步长回放';
 for(let j=0;j<2;j++){
  const t=pair[j],f=j===base?idx:nearest(t,focus),r=t.frames[f];
  if(focus<at(t,0)-.00001||focus>at(t,t.frames.length-1)+.00001){
   $('status'+j).textContent='该位置无记录';$('read'+j).replaceChildren();prepare('road'+j);continue
  }
  $('status'+j).textContent=time(f)+'　'+fmt(r[0],1)+' m　'+fmt(r[2],1)+' km/h';
  $('read'+j).innerHTML='<div><small>估算净空</small><b class="'+(r[4]!=null&&r[4]<3?'risk':'')+'">'+(r[4]==null?'—':fmt(r[4])+' m')+'</b></div><div><small>制动指令</small><b>'+fmt(r[3],3)+'</b></div><div><small>横向位置</small><b>L'+fmt(1+r[1]/350)+'</b></div>';
  road(j,r)
 }
 for(let b of document.querySelectorAll('.samples button'))b.classList.toggle('selected',Number(b.dataset.side)===base&&Number(b.dataset.frame)===idx);
 plot()
}
function stop(){playing=false;token++;$('play').textContent='▶ 播放'}
function jump(j,f,reset=false){
 stop();base=j;idx=Math.min(Math.max(f,0),pair[base].frames.length-1);focus=at(pair[j],idx);
 if(reset){scope=false;windowAt()}
 paint()
}
function toggle(){
 if(playing){stop();return}
 if(idx>=pair[base].frames.length-1)jump(base,0,true);
 playing=true;begin=idx;start=performance.now();const id=++token;$('play').textContent='Ⅱ 暂停';
 function tick(now){
  if(!playing||token!==id)return;
  let f=Math.min(pair[base].frames.length-1,begin+Math.floor(Math.max(0,now-start)*Number($('rate').value)/100));
  if(f!==idx){idx=f;paint()}
  if(idx===pair[base].frames.length-1)stop();else requestAnimationFrame(tick)
 }
 requestAnimationFrame(tick)
}
function setCase(k){
 key=k;pair=D[k];cut=k==='87010';aligned=cut&&pair.every(t=>t.entry!==null);
 for(let b of document.querySelectorAll('nav button'))b.classList.toggle('active',b.dataset.key===k);
 $('title').textContent=cut?'强切入时的净空与制动':'长距离驾驶中的变道撤销';
 $('desc').textContent=(aligned?'以周车 2 越线帧为零点，对齐两版记录':cut?'按仿真起点对齐，至少一版缺少周车 2 的切入记录':'按相同道路里程对齐，两版各取最近的实测帧')+' · '+k;
 const defs=[['全程最小净空','gap',2,'m'],['最大单帧踏板下调','drop',3,''],['自车变道撤销','aborts',0,'次'],['记录时长','duration',1,'s']];
 $('metrics').innerHTML=defs.map(([name,z,n,u])=>'<div class="metric"><small>'+name+'</small><div><strong class="i">'+fmt(pair[0][z],n)+'</strong><span class="vs">→</span><strong class="j">'+fmt(pair[1][z],n)+'</strong> <span class="tiny">'+u+'</span></div></div>').join('');
 $('graphTitle').textContent=cut?'上图 · 净空　下图 · 制动指令':'上图 · 车道位置　下图 · 制动指令';
 $('rate').value=cut?'0.5':'4';
 $('note').textContent='图中右侧为行驶前方，弯道按道路中心线展开。横向距离小于 2.2 米的前后车辆中，取中心直线距离减 5 米的最小值。净空空白表示该帧无符合条件的周车。制动指令取归一化踏板负值的绝对值，最大单帧踏板下调含收油。'+(cut?'橙色横线为本轮强切入的 2 米复核线。净空曲线仅显示纵轴范围内的变化，超过上限的值贴顶显示。':'红点表示自车撤销变道，横轴单位为公里。')+' 仅供仿真复核。';
 for(let j=0;j<2;j++){
  const t=pair[j],a=$('actions'+j);
  a.innerHTML='<b class="'+(j?'j':'i')+'">'+(j?'J':'I')+'</b>';
  function add(f,s,alert=false){
   const b=document.createElement('button');b.textContent=s+' · '+label(t,f);if(alert)b.className='risk';
   b.dataset.side=j;b.dataset.frame=f;b.onclick=()=>jump(j,f,true);a.append(b)
  }
  if(cut){
   if(t.entry!==null)add(t.entry,'周车 2 越线');
   const onset=t.frames.findIndex(r=>r[3]>0);
   if(onset!==-1)add(onset,'首次制动')
  }else for(let [f,type,l,d]of t.events)if(type==='abort')add(f,'撤销 L'+l+'→L'+d,true);
  add(t.closest,'最小净空',true);
  if(t.frames[t.peak][3]>0)add(t.peak,'最大制动')
 }
 let f=pair[0].events.find(e=>e[1]==='abort');
 jump(0,cut||!f?pair[0].closest:f[0],true)
}
for(let b of document.querySelectorAll('nav button'))b.onclick=()=>setCase(b.dataset.key);
$('play').onclick=toggle;
$('prev').onclick=()=>jump(base,idx-1);
$('next').onclick=()=>jump(base,idx+1);
$('seek').oninput=e=>jump(base,Number(e.target.value));
$('scope').onclick=()=>{stop();scope=!scope;windowAt();paint()};
$('rate').onchange=()=>{if(playing){stop();toggle()}};
$('plot').onclick=e=>{const r=e.target.getBoundingClientRect(),x=(e.clientX-r.left-37)/(r.width-49);jump(base,nearest(pair[base],low+(high-low)*Math.max(0,Math.min(1,x))))};
const runs=%%BATCH%%;
for(const [name,filter] of [
 ['随机盲测 · 长路',k=>k.startsWith('88')],['随机盲测 · 强切入',k=>k.startsWith('89')],
 ['已知回归 · 长路',k=>Number(k)<87000],['已知回归 · 强切入',k=>k.startsWith('87')]]){
 const rows=runs.filter(r=>filter(r[0]));
 const table=document.createElement('table');
 table.innerHTML='<caption>'+name+'　通过 '+rows.filter(r=>r[1]).length+' / '+rows.length+'</caption><thead><tr>'+['场景','结果','行驶 km','用时 s','最小净空 m','踏板最大下调','制动加加速度峰值 m/s³','完成 / 撤销'].map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(([k,ok,dist,n,gap,drop,jerk,c,a])=>'<tr>'+[k,ok?'通过':'未通过',fmt(dist/1000,3),fmt(n/10,1),fmt(gap),fmt(drop,3),fmt(jerk),c==null?'—':c+' / '+a].map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody>';
 $('batch').append(table);
}
window.onresize=paint;setCase('87010');
</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.root, args.output)
