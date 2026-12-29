"""Create a single-file K versus L viewer from 10 Hz MetaDrive recordings."""

import argparse
import gzip
import itertools
import json
import sys
from collections import Counter
from hashlib import sha256
from math import hypot, isclose
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
from interaction_metrics import RANGE, WIDTH


def rear_actor(data):
    """Find the most frequent nearest target-lane follower at aborted starts."""
    result = Counter()
    followers = []
    for t, kind, _, b, *_ in data["events"]:
        if kind == "start":
            followers = [
                (dx, j)
                for j, (dx, d, *_) in enumerate(data["rows"][t][9])
                if -RANGE < dx < 0 and abs(d + WIDTH * b) <= WIDTH / 2
            ]
        if kind == "abort" and followers:
            result[max(followers)[1]] += 1
    if not result:
        raise ValueError("No target-lane follower at K's aborted changes")
    return result.most_common(1)[0][0]


def jerk(rows):
    speed = [q[1] for q in rows]
    accel = [10 * (b - a) for a, b in itertools.pairwise(speed)]
    return (
        [None]
        + [
            10 * abs(b - a) if min(rows[i][2], rows[i + 1][2]) < -0.04 else None
            for i, (a, b) in enumerate(itertools.pairwise(accel))
        ]
        + [None]
    )


def extract(data, actor):
    rows = data["rows"]
    frames, gaps = [], []
    jerk_values = jerk(rows)
    for i, row in enumerate(rows):
        nearby = []
        gap, winner, lead = float("inf"), -1, None
        for j, (ds, d, _, x, y, _) in enumerate(row[9]):
            if abs(ds) <= RANGE:
                nearby.extend((j, round(ds * 100), round(-d * 100)))
            if abs(d - row[3]) < 2.2:
                clearance = hypot(x - row[10], y - row[11]) - 5
                if clearance < gap:
                    gap, winner = clearance, j
                if 0 < ds <= RANGE and (lead is None or ds - 5 < lead):
                    lead = ds - 5
        if winner >= 0:
            gaps.append((gap, i))
        if actor is not None:
            dx, _, u, *_ = row[9][actor]
            extra = (
                [round(dx, 2), round(u - row[1], 2)]
                if abs(dx) <= RANGE
                else [None, None]
            )
            extra.append(row[8] + 1)
        elif data["seed"] == 91000:
            val = jerk_values[i]
            extra = [
                None if val is None else round(val, 3),
                round(row[2] - rows[i - 1][2], 3) if i else None,
            ]
        else:
            extra = [None if lead is None else round(lead, 2)]
        frames.append(
            [
                round(row[0], 4),
                round(-row[3] * 100),
                round(row[1] * 3.6, 1),
                round(row[2], 4),
                None if winner < 0 else round(gap, 3),
                winner,
                nearby,
                *extra,
            ]
        )
    minimum, closest = min(gaps)
    if not isclose(minimum, data["metrics"]["gap_m"], abs_tol=1e-6):
        raise ValueError("Minimum clearance differs from native metric")
    peak = max(range(len(rows)), key=lambda i: jerk_values[i] or 0)
    counts = Counter(e[1] for e in data["events"])
    result = {
        "frames": frames,
        "closest": closest,
        "gap": round(minimum, 5),
        "aborts": counts["abort"],
        "completions": counts["complete"],
        "duration": len(rows) / 10,
        "peak": peak,
        "jerk": jerk_values[peak] or 0,
    }
    if actor is not None:
        attempts = []
        for t, kind, a, b, *_ in data["events"]:
            if kind == "start":
                start = t
            elif kind == "abort":
                attempts.append([start, t, a + 1, b + 1])
        result.update(actor=actor, attempts=attempts)
    elif data["seed"] == 91000:
        stops = data["metrics"]["stops"]
        hold = data["metrics"]["retention"][1]
        second = max(
            range(hold["begin"], hold["end"] + 1),
            key=lambda i: jerk_values[i] or 0,
        )
        result.update(
            stops=[s[0] for s in stops],
            launch=stops[1][2] if len(stops) > 1 else None,
            hold=[hold["begin"], hold["end"]],
            localPeak=second,
            localJerk=jerk_values[second],
        )
    else:
        # Segment counts partition the original elapsed frame count.
        split = next((i for i, r in enumerate(rows) if r[0] >= 2000), None)
        result.update(
            split=split,
            first=None if split is None else split / 10,
            later=None if split is None else (len(rows) - split) / 10,
        )
    return result


def summary(folder):
    path = folder / "summary.json"
    return json.loads(path.read_bytes()) if path.is_file() else {}


def build(root: Path, out: Path):
    payload = {}
    prior = root / "round_k23"
    current = root / "round_l23"
    baseline = (
        summary(prior) | summary(prior / "cutins") | summary(current / "reference")
    )
    scores = summary(current)
    for key in ("91003", "91000", "91006"):
        sides = []
        for folder, records in [(prior, baseline), (current, scores)]:
            path = folder / f"{key}.json.gz"
            with gzip.open(path) as f:
                data = json.load(f)
            if data["seed"] != int(key):
                raise ValueError(f"Unexpected trace for {key}")
            if not sides:
                params = data["params"]
                geometry = data["route"]["geometry"]
                actor = rear_actor(data) if key == "91003" else None
            elif params != data["params"] or geometry != data["route"]["geometry"]:
                raise ValueError(f"Unpaired inputs for {key}")
            side = extract(data, actor)
            if key in records:
                m = records[key]
                if (
                    "trace_sha256" in m
                    and sha256(path.read_bytes()).hexdigest() != m["trace_sha256"]
                ):
                    raise ValueError(f"Trace digest does not match summary {path}")
                if not isclose(side["duration"], m["frames"] / 10) or not isclose(
                    side["jerk"], m["quality"]["brake_jerk_peak"], abs_tol=1e-6
                ):
                    raise ValueError(f"Summary does not match trace {path}")
            sides.append(side)
            del data
        payload[key] = sides
    summaries = []
    for short, cases in [(False, scores), (True, summary(current / "cutins"))]:
        for key, m in sorted(cases.items()):
            if not key.isdecimal():
                raise ValueError("Invalid case ID")
            counts = m.get("ego_counts", {})
            old = baseline.get(key)
            summaries.append(
                [
                    key,
                    m["ok"],
                    m["distance_m"],
                    m["frames"],
                    m["gap_m"],
                    m["quality"]["brake_jerk_peak"],
                    counts.get("complete", 0),
                    counts.get("abort", 0),
                    [old["ok"], old["frames"]] if old else None,
                    short,
                    [
                        name
                        for name, ok in m["checks"].items()
                        if not ok and name.isidentifier() and name.isascii()
                    ],
                ]
            )
    packed = json.dumps(payload, allow_nan=False, separators=(",", ":"))
    out.write_text(
        HTML.replace("%%PAYLOAD%%", packed).replace(
            "%%BATCH%%", json.dumps(summaries, allow_nan=False)
        ),
        encoding="utf-8",
    )


HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AutoDrive Studio · 预测式纵向控制与多车协同规划</title>
<style>
:root{--ink:#152d42;--soft:#526b80;--i:#555fa4;--j:#007363;--risk:#b93e32;--line:#dee6ed}
*{box-sizing:border-box}
body{margin:0 auto;background:#f3f6f9;font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif;color:var(--ink);font-variant-numeric:tabular-nums}
header{background:#fff;border-bottom:1px solid var(--line)}
main,.mast{max-width:1120px;margin:auto;padding:0 22px}
.mast,.row,nav,.box,.transport,.samples,.signal{display:flex;align-items:center;flex-wrap:wrap;gap:9px}
.mast{font-size:17px;font-weight:700;letter-spacing:-.45px;height:54px}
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
.metric{padding:0 6px;border-left:1px solid var(--line)}.metric:first-child{border:0;padding-left:0}
.metric strong{font-size:21px;font-weight:650}
.vs{margin:0 7px;color:#92a5b6;font-size:13px}
.tiny{font-size:13px;font-weight:400;color:var(--soft)}
.roadset{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:14px 0}
canvas{display:block;width:100%}
.road{height:128px;border-radius:9px;background:#1d3448}
.box{margin:0 0 6px}
.box em{font-size:13px;font-style:normal;color:#526b80}
.current{margin-top:7px;display:grid;grid-template-columns:repeat(3,1fr);gap:4px}
.current small{display:block}.current b{font-size:16px;font-weight:600}
.risk{color:var(--risk)}
.signal{font-size:13px;margin:12px 0 0;border-top:1px solid var(--line);padding-top:12px}
.signal b{font-size:15px}
#plot{height:174px;cursor:crosshair;touch-action:pan-y}
#pos{font-size:16px;font-weight:700;color:var(--ink)}
#scope{font-size:13px;padding:4px 9px}
#seek{width:100%;margin:0;accent-color:var(--j);cursor:pointer}
.transport{margin-top:8px}
.transport>*{font-size:14px}
#play{background:#007363;color:white;border-color:transparent;min-width:66px}
#step{margin-left:auto}
.samples{margin-top:10px;gap:7px}
.samples button{font-size:13px;padding:5px 8px}
.samples .selected{background:#e7f5ef;border-color:var(--j);color:var(--j)}
h2{font-size:16px;margin:0}
footer{margin-bottom:28px;padding:0 4px;line-height:1.9}
.key{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.key i{display:inline-block;border-radius:3px;width:11px;height:10px;vertical-align:baseline;margin-right:4px}
#detail{line-height:1.6;padding:8px 12px;border-radius:7px;background:#edf4f7;font-size:14px}
#detail em{font-style:normal;color:var(--soft)}#detail b{font-weight:650}#graphTitle span{display:inline-block}#detail span{display:inline-block;margin-right:16px}
#actions0,#actions1{align-items:baseline}
.samples b{width:auto;padding-right:4px}
summary{cursor:pointer;font-size:16px;font-weight:bold}
table{border-collapse:collapse;width:100%;text-align:right;white-space:nowrap;font-size:14px}
th,td{padding:7px 10px;border-bottom:1px solid var(--line)}
th{background:#f1f6f9;font-weight:600}
th:first-child,td:first-child{text-align:left}
caption{text-align:left;padding:18px 0 7px;font-weight:600}
td.warn{color:var(--risk);font-weight:650}
@media(max-width:935px){
.roadset{grid-template-columns:1fr}.metrics{grid-template-columns:1fr 1fr;gap:10px 0}.metric:nth-child(3){border:0;padding-left:0}
.metric strong{font-size:clamp(14px,4.25vw,18px)}main,.mast{padding:0 13px}section{padding:13px}h1{font-size:21px}.road{height:95px}
.title{margin:13px 0}.mast{height:53px}.mast small{font-size:11px}.transport{gap:5px}
.transport button,.transport select{padding:6px 9px;font-size:13px}#step{display:none}
nav{width:100%}nav button{flex:1;font-size:clamp(10px,3vw,13px);padding:7px 0}.current b{font-size:15px}.roadset{gap:10px}
.key{gap:7px}small,#desc,footer{font-size:12px}#detail{font-size:12px}#detail em{display:block;margin-top:3px}.signal b{font-size:13px}.mast{gap:6px;font-size:15px}.vs{margin:0 3px}
}
</style>
<header><div class="mast"><svg class="logo" viewBox="0 0 22 22" aria-hidden="true"><path d="M2 19 9 3h4l7 16h-4L11 8 6 19Z" fill="#fff"/><path stroke="#88e1c4" stroke-width="2" d="M11 12v3m0 1v3"/></svg><div>AutoDrive <span>Studio</span></div><small>K 基线 → L 候选 · 10 Hz</small></div></header>
<main>
<div class="row title"><div><h1 id="title"></h1><div id="desc"></div></div>
<nav id="tabs"><button data-key="91003">91003 后车</button><button data-key="91000">91000 跟停</button><button data-key="91006">91006 效率</button></nav></div>
<section class="metrics" id="metrics"></section>
<section>
<div class="row"><div id="pos"></div><small class="key"><span><i style="background:#35d8bb"></i>自车</span><span><i style="background:#ebbd69"></i>周车</span><span><i style="background:#eb8270"></i>净空最近车</span><span id="rear"></span></small></div>
<div class="roadset"><div><div class="box"><b class="i">R2.3-K 基线</b><em id="status0"></em></div><canvas class="road" id="road0"></canvas><div class="current" id="read0"></div></div>
<div><div class="box"><b class="j">R2.3-L 候选</b><em id="status1"></em></div><canvas class="road" id="road1"></canvas><div class="current" id="read1"></div></div></div>
<div id="detail"></div><div class="signal"><b id="graphTitle"></b><div class="key"><strong class="i">┅ K</strong><strong class="j">━ L</strong><button id="scope"></button></div></div>
<canvas id="plot" aria-label="点击轨迹及指令曲线定位"></canvas>
<input id="seek" type="range" aria-label="回放位置">
<div class="transport"><button id="play">▶ 播放</button><button id="prev">上帧</button><button id="next">下帧</button><select id="rate" aria-label="播放速度"><option value="0.5">0.5×</option><option value="1">1×</option><option value="4">4×</option><option value="12">12×</option></select><small id="step"></small></div>
</section>
<section><div class="row"><h2>事件定位</h2><small>点击事件，以对应版本逐帧播放</small></div><div class="samples" id="actions0"></div><div class="samples" id="actions1"></div></section>
<section id="summary"><details><summary>查看 L 版回归与独立盲测</summary>
<p>相同交通模型下对照两版自车规划器。用时差为 L 减 K，负值表示 L 用时更短。可横向滚动表格，点击重点场景编号返回回放。</p>
<div id="batch" style="max-width:100%;overflow:auto"></div></details></section>
<footer id="note"></footer></main>
<script>
const D=%%PAYLOAD%%,$=id=>document.getElementById(id);
let key,pair,rear,queue,flow,base,focus,idx,playing=false,start,begin,token=0,scope=false,low,high,axes;
const fmt=(x,n=2)=>x==null?'—':x.toFixed(n);
const time=f=>fmt(f/10,1)+' s';
const label=(t,f)=>flow?fmt(t.frames[f][0]/1000,3)+' km':time(f);
const signed=(v,n=1)=>(v>0?'+':'')+fmt(v,n);
function at(t,f){return queue?f/10:t.station[f]}
function first(t,x){
 let a=0,b=t.frames.length;
 while(a<b){const m=(a+b)>>1;if(at(t,m)<x)a=m+1;else b=m}
 return a;
}
function nearest(t,x){
 if(queue)return Math.min(t.frames.length-1,Math.max(0,Math.round(x*10)));
 const a=first(t,x);
 return a===t.frames.length||(a>0&&Math.abs(at(t,a-1)-x)<Math.abs(at(t,a)-x))?a-1:a;
}
function deltaAt(x){
 const [a,b]=pair.map(t=>first(t,x));
 return a===pair[0].frames.length||b===pair[1].frames.length?null:(b-a)/10;
}
function align(){
 // Use a monotone search index while retaining raw sub-centimetre motion at stops.
 if(!queue)for(const t of pair){
  let station=-Infinity;
  t.station=t.frames.map(r=>station=Math.max(station,r[0]));
 }
 if(flow){
  const end=Math.min(...pair.map(t=>t.station.at(-1)));
  const marks=new Set([0,2000,end]);
  for(const t of pair)for(const x of t.station)if(x<=end)marks.add(x);
  pair.diff=[...marks].sort((a,b)=>a-b).filter(x=>x<=end).map(x=>[x,deltaAt(x)]);
 }
}
function prepare(id){
 const c=$(id),w=c.clientWidth,h=c.clientHeight;
 c.width=2*w;c.height=2*h;const g=c.getContext('2d');g.scale(2,2);return [g,w,h];
}
function road(j,r){
 const [g,w,h]=prepare('road'+j),lh=(h-18)/3,px=w/(flow?123:rear?105:w<370?50:78),cx=w/2;
 g.fillStyle='#293f52';g.fillRect(0,9,w,h-18);
 for(let l=0;l<4;l++){
  g.setLineDash(l===1||l===2?[12,10]:[]);g.strokeStyle='#839dab';g.beginPath();g.moveTo(0,9+l*lh);g.lineTo(w,9+l*lh);g.stroke()
 }
 g.setLineDash([3,4]);g.strokeStyle='#a7e3d7';g.beginPath();g.moveTo(cx,0);g.lineTo(cx,h);g.stroke();g.setLineDash([]);
 function car(k,d,y){
  const x=cx+d*px,cy=9+lh*(.5+y/350),b=Math.max(flow||rear?14:18,px*4.8),a=Math.min(22,lh*.59);
  g.fillStyle=k===-1?'#35d8bb':rear&&k===pair[0].actor?'#7cc9ff':k===r[5]?'#ff9381':'#ebbd69';
  g.beginPath();g.roundRect(x-b/2,cy-a/2,b,a,Math.min(a/3,5));g.fill();
  g.fillStyle='#183348';
  if(b>=20){g.fillRect(x+b*.24,cy-a*.35,b*.10,a*.7);g.fillRect(x-b*.4,cy-a*.3,b*.07,a*.6)}
  g.textAlign='center';g.font='bold '+(b<20?9:11)+'px sans-serif';g.fillText(k===-1?'›':k+1,x-b*.03,cy+4)
 }
 for(let i=0;i<r[6].length;i+=3)car(r[6][i],r[6][i+1]/100,r[6][i+2]);
 car(-1,0,r[1]);
}

function series(r,j){
 if(rear)return j?r[8]:r[9];
 if(queue)return j?r[7]:r[3];
 return r[2];
}
function limits(j){
 if(rear&&!j)return [3,1];
 if(queue&&!j)return [-1,1];
 let floor=0,ceil=0;
 function add(v){if(v!=null){floor=Math.min(floor,v);ceil=Math.max(ceil,v)}}
 if(flow&&j){for(const [,v] of pair.diff)add(v)}
 else for(const t of pair)for(const r of t.frames)add(series(r,j));
 const unit=ceil-floor>16?5:1;
 return [Math.floor(floor/unit)*unit,Math.ceil(ceil/unit)*unit||(!floor?1:0)]
}
function plot(){
 const [g,w]=prepare('plot'),l=37,right=w-12;
 const x=a=>l+(right-l)*(a-low)/(high-low);
 const y=(v,j)=>70+72*j-54*(v-axes[j][0])/(axes[j][1]-axes[j][0]);
 const point=(pos,val,j,color,size=3.6)=>{
  if(val===null)return;
  g.fillStyle=color;g.beginPath();g.arc(x(pos),y(val,j),size,0,7);g.fill();
 };
 g.font='11px sans-serif';g.textBaseline='middle';
 for(let j=0;j<2;j++){
  const top=12+j*72;
  g.fillStyle='#f6f8fa';g.fillRect(l,top,right-l,62);
  if(flow||queue){
   const [a,b]=flow?[2000,high]:pair[0].hold.map(i=>i/10);
   const start=Math.max(l,x(a)),end=Math.min(right,x(b));
   if(start<end){g.fillStyle='#e7f4ef';g.fillRect(start,top,end-start,62)}
  }
  const rows=rear&&!j?[1,2,3]:[...axes[j]];
  if(axes[j][0]<0&&axes[j][1]>0){
   // Keep the zero crossing legible even if one bound is very near it.
   if(Math.abs(y(rows[0],j)-y(0,j))<11)rows.shift();
   if(Math.abs(y(rows.at(-1),j)-y(0,j))<11)rows.pop();
   rows.push(0)
  }
  for(const v of rows){
   g.fillStyle='#526b80';g.textAlign='right';g.fillText((rear&&!j?'L':'')+v,l-6,y(v,j));
   g.strokeStyle=v===0?'#adbfce':'#dfe7ee';g.beginPath();g.moveTo(l,y(v,j));g.lineTo(right,y(v,j));g.stroke()
  }
 }
 g.save();g.beginPath();g.rect(l,0,right-l,149);g.clip();
 for(let j=0;j<2;j++){
  if(flow&&j){
   g.beginPath();g.strokeStyle='#a55121';g.lineWidth=1.75;
   for(const [s,v] of pair.diff)g.lineTo(x(s),y(v,j));
   g.stroke();point(focus,deltaAt(focus),j,'#a55121');continue;
  }
  for(let a=1;a>=0;a--){
   const t=pair[a],color=a?'#007363':'#555fa4';
   g.strokeStyle=color;g.lineWidth=a?2.1:1.9;g.setLineDash(a?[]:[5,3]);g.beginPath();let pen=false;
   const last=Math.min(t.frames.length-1,nearest(t,high)+1);
   for(let f=Math.max(0,nearest(t,low)-1);f<=last;f++){
    const v=series(t.frames[f],j);
    if(v===null){pen=false;continue}
    if(pen&&rear&&!j)g.lineTo(x(at(t,f)),y(series(t.frames[f-1],j),j));
    g[pen?'lineTo':'moveTo'](x(at(t,f)),y(v,j));pen=true
   }g.stroke();g.setLineDash([]);
   const dot=(f,c)=>point(at(t,f),series(t.frames[f],j),j,c);
   if(rear&&!j)for(const [start,end] of t.attempts){
    dot(start,'#1486b0');dot(end,'#b93e32')
   }
   if(queue)dot(t.localPeak,color)
  }
 }
 g.restore();g.lineWidth=1;g.strokeStyle='#172e40';g.beginPath();g.moveTo(x(focus),6);g.lineTo(x(focus),149);g.stroke();
 g.textBaseline='alphabetic';g.fillStyle='#526b80';
 const ticks=w<420?3:4;
 for(let i=0;i<=ticks;i++){
  const t=low+(high-low)*i/ticks;
  g.textAlign=i===0?'left':i===ticks?'right':'center';g.fillText(queue?fmt(t,1)+' s':fmt(t/1000,scope?2:3)+' km',x(t),166)
 }
}
function details(){
 const out=$('detail');
 const span=(name,val,color='')=>'<span>'+name+'　<b class="'+color+'">'+val+'</b></span>';
 if(flow){
  const now=deltaAt(focus),initial=deltaAt(2000);
  const view=v=>v==null?'—':signed(v)+' s';
  out.innerHTML=span('累计用时差',view(now))+span('2 km 后新增差值',focus<2000||now==null||initial==null?'—':view((Math.round(now*10)-Math.round(initial*10))/10))+'<em>负值表示 L 更快</em>';
  return;
 }
 out.innerHTML=pair.map((t,j)=>{
  const f=j===base?idx:nearest(t,focus),r=t.frames[f],name=j?'L':'K',color=j?'j':'i';
  if(focus<at(t,0)||focus>at(t,t.frames.length-1))return span(name,'—',color);
  if(queue)return span(name+' 踏板变化',signed(r[8],3),color);
  const abort=t.attempts.find(([start,end])=>start<=f&&f<=end);
  const status=abort?(f===abort[1]?'撤销':'尝试')+' · '+time(f-abort[0]):'目标 L'+r[9];
  return span(name+' · '+time(f),status,color)
 }).join('')+'<em>'+(queue?'相对上一帧，负值表示踏板向制动方向变化':'接近速度为蓝车速度减自车速度')+'</em>';
}
function windowAt(){
 const left=Math.min(...pair.map(t=>at(t,0))),right=Math.max(...pair.map(t=>at(t,t.frames.length-1)));
 const span=scope?right-left:Math.min(queue?12:flow?640:68,right-left);
 low=Math.min(right-span,Math.max(left,focus-span*.48));high=low+span;
 $('scope').textContent=scope?'局部放大':'查看全程';
 const t=pair[base],s=$('seek');s.min=nearest(t,low);s.max=nearest(t,high);s.value=idx;
}
function paint(){
 focus=at(pair[base],idx);
 if(focus<low-.0001||focus>high+.0001)windowAt();
 $('seek').value=idx;
 $('pos').textContent=queue?'仿真时间 '+time(idx):'里程 '+fmt(focus/1000,3)+' km';
 $('step').textContent='按 '+(base?'L':'K')+' 版的 0.1 秒步长回放';
 for(let j=0;j<2;j++){
  const t=pair[j],f=j===base?idx:flow?first(t,focus):nearest(t,focus),r=t.frames[f];
  if(!r||focus<at(t,0)-.00001||focus>at(t,t.frames.length-1)+.00001){
   $('status'+j).textContent='该位置无记录';$('read'+j).replaceChildren();prepare('road'+j);continue
  }
  $('status'+j).textContent=time(f)+'　'+fmt(r[0],1)+' m　'+fmt(r[2],1)+' km/h';
  const fields=[['估算净空',r[4],2,'m']];
  if(rear)fields.push(['蓝车相对位置',r[7],1,'m'],['接近速度',r[8],1,'m/s']);
  if(queue)fields.push(['踏板指令',r[3],3,''],['加加速度',r[7],2,'m/s³']);
  if(flow)fields.push(['前车净距',r[7],1,'m'],['踏板指令',r[3],3,'']);
  $('read'+j).innerHTML=fields.map(([name,v,n,u])=>'<div><small>'+name+'</small><b>'+(v==null?'—':fmt(v,n)+' '+u)+'</b></div>').join('');
  road(j,r)
 }
 for(const b of document.querySelectorAll('.samples button'))b.classList.toggle('selected',Number(b.dataset.side)===base&&Number(b.dataset.frame)===idx);
 details();plot()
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
 key=k;pair=D[k];rear=k==='91003';queue=k==='91000';flow=k==='91006';
 align();axes=[0,1].map(limits);
 for(const b of document.querySelectorAll('nav button')){
  b.classList.toggle('active',b.dataset.key===k);b.setAttribute('aria-pressed',b.dataset.key===k)
 }
 $('title').textContent=rear?'后车接近与变道撤销':queue?'第二次跟停的制动变化':'2 公里后的跟车效率';
 const delta=pair[1].duration-pair[0].duration;
 $('desc').textContent=(queue?'按仿真时间对齐':'按道路里程对齐')+' · '+(Math.abs(delta)<.05?'两版全程用时相同':'L 版全程用时'+(delta>0?'增加 ':'减少 ')+fmt(Math.abs(delta),1)+' 秒');
 $('rear').innerHTML=rear?'<i style="background:#7cc9ff"></i>周车 '+(pair[0].actor+1):'';
 const defs=rear?[['自车变道撤销','aborts',0,'次'],['自车变道完成','completions',0,'次']]:
 queue?[['第二次跟停峰值','localJerk',2,'m/s³'],['全程加加速度峰值','jerk',2,'m/s³']]:
 [['前 2 km 用时','first',1,'s'],['2 km 后用时','later',1,'s']];
 defs.push(['全程最小估算净空','gap',2,'m'],['全程用时','duration',1,'s']);
 $('metrics').innerHTML=defs.map(([name,z,n,u])=>{
  const v=t=>fmt(t[z],n);
  return '<div class="metric"><small>'+name+' · '+u+'</small><div><strong class="i">'+v(pair[0])+'</strong><span class="vs">→</span><strong class="j">'+v(pair[1])+'</strong></div></div>'
 }).join('');
 $('graphTitle').innerHTML=rear?'上图 · 目标车道　下图 · 接近速度 (m/s)':queue?'上图 · 踏板指令　下图 · 制动加加速度 (m/s³)':'上图 · 车速 (km/h)　<span style="color:#a55121">下图 · 累计时差 L − K (s)</span>';
 $('rate').value=flow?'12':'0.5';
 $('note').textContent='两版共用 K 版周车模型和相同初始条件，自车动作会影响周车响应。右侧为前方，弯道按道路中心线展开。横向差小于 2.2 米的前后车辆中，取平面中心距离减 5 米的最小值作为估算净空。'+(rear?
 '对 K 版后来撤销的每次变道，找出发起时目标车道最近的后车，以蓝色标记出现次数最多的一辆。位置为负表示在自车后方，超出前后 60 米时隐藏。蓝点和红点分别标出这些变道的发起与撤销。事件和相对速度只描述观测结果，无法单独判定撤销原因。':
 queue?'踏板指令为负表示制动。制动加加速度取速度的二阶差分绝对值，仅在本帧或前一帧踏板低于 −0.04 时显示。浅绿区域表示 K 版第二次跟停的评估区间，圆点为两版各自在该次跟停区间的制动加加速度峰值。':
 '浅绿区域从 2 公里开始。用时差按两版首次到达对应里程的帧号相减，每帧 0.1 秒。停稳时按已到达的最大里程对齐。前车净距取前方 60 米内、横向差小于 2.2 米的最近车辆与自车的里程差减 5 米。')+' 仅供仿真复核。';
 for(let j=0;j<2;j++){
  const t=pair[j],a=$('actions'+j);
  a.innerHTML='<b class="'+(j?'j':'i')+'">'+(j?'L':'K')+'</b>';
  function add(f,s,alert=false){
   if(f===null||f===undefined||f>=t.frames.length)return;
   const b=document.createElement('button');b.textContent=s+' · '+label(t,f);if(alert)b.className='risk';
   b.dataset.side=j;b.dataset.frame=f;b.onclick=()=>jump(j,f,true);a.append(b)
  }
  if(rear){
   for(const [begin,end,l,d] of t.attempts){
    add(begin,'发起 L'+l+'→L'+d);
    add(end,'撤销 (+'+time(end-begin)+')',true)
   }
   if(!t.attempts.length){
    a.append('未发生撤销');
    const [f]=pair[0].attempts[0];add(nearest(t,at(pair[0],f)),'K 首次撤销前的发起点')
   }
  }
  if(queue){
   add(t.stops[0],'首次停稳');add(t.stops[1],'第二次停稳');add(t.localPeak,'第二次跟停峰值',true);
   add(t.launch,'第二次起步');add(t.stops[2],'第三次停稳');
   if(t.peak!==t.localPeak)add(t.peak,'全程峰值',true)
  }
  if(flow){
   add(t.split,'分段点');
   for(let m=3000;m<t.station.at(-1);m+=1000)add(first(t,m),'到达');
   add(t.frames.length-1,'终点')
  }
  add(t.closest,'最小净空')
 }
 const start=rear?pair[0].attempts[0][0]:queue?pair[0].localPeak:pair[0].split;
 jump(0,start??0,true);
 if(flow){scope=true;windowAt();paint()}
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
$('summary').hidden=!runs.length;
for(const [name,filter] of [
 ['独立盲测 · 长路',r=>r[0].startsWith('93')],['独立盲测 · 强切入',r=>r[0].startsWith('94')],
 ['已知回归 · 长路',r=>!r[9]&&!r[0].startsWith('93')],['已知回归 · 强切入',r=>r[9]&&!r[0].startsWith('94')]]){
 const rows=runs.filter(filter);if(!rows.length)continue;
 const table=document.createElement('table');
 const paired=rows.every(row=>row[8]!=null),long=!rows[0][9],failed=rows.some(row=>!row[1]);
 const reasons={clean:'碰撞或异常',traffic:'周车状态',route:'到达终点',tracking:'跟踪',gap:'净空',settled:'稳定保持',comfort:'控制平顺性',navigation:'导航',passing:'超车',density:'周车密度',sustained_density:'持续密度',middle_move:'中段换道',final_move:'后段换道',distinct_drivers:'多车参与',interaction:'交互',clearance_2m:'净空 2 米',close_entry:'近距离切入',launch:'起步',brake:'制动',cycles:'跟停次数',retention:'停稳',continuity:'连续性',cutins:'切入',contest:'争道',within_pavement:'道路边界'};

 const head=['场景',...(paired?['K 结果','K 用时 s']:[]),'L 结果','L 用时 s',...(paired?['用时差 s']:[]),'L 行驶 km','L 最小净空 m','L 制动加加速度峰值 m/s³',...(long?['L 完成 / 撤销']:[]),...(failed?['L 未通过项']:[])];
 const status=ok=>'<td class="'+(ok?'':'warn')+'">'+(ok?'通过':'未通过')+'</td>';
 const body=rows.map(([k,ok,dist,n,gap,jerk,c,a,old,short,failures])=>{
  const row=D[k]?'<button data-focus="'+k+'">'+k+'</button>':k;
  const values=[fmt(n/10,1),...(paired?[signed((n-old[1])/10)]:[]),fmt(dist/1000,3),fmt(gap),fmt(jerk),...(long?[c+' / '+a]:[]),...(failed?[failures.map(k=>reasons[k]||k).join('、')||'—']:[])];
  return '<tr><td>'+row+'</td>'+(paired?status(old[0])+'<td>'+fmt(old[1]/10,1)+'</td>':'')+status(ok)+values.map(v=>'<td>'+v+'</td>').join('')+'</tr>'
 }).join('');
 const passed=rows.filter(r=>r[1]).length;
 const prior=paired?'K 通过 '+rows.filter(r=>r[8][0]).length+' / '+rows.length+'　':'';
 table.innerHTML='<caption>'+name+'　'+prior+'L 通过 '+passed+' / '+rows.length+'</caption><thead><tr>'+head.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody>';
 $('batch').append(table);
}
for(const b of document.querySelectorAll('[data-focus]'))b.onclick=()=>{setCase(b.dataset.focus);window.scrollTo(0,0)};
window.onresize=paint;setCase('91003');
</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.root, args.output)
