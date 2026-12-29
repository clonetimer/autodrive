"""Create a single-file J versus K viewer from 10 Hz MetaDrive recordings."""

import argparse
import gzip
import itertools
import json
import sys
from collections import Counter
from math import hypot, isclose
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
from interaction_metrics import RANGE, WIDTH, summarize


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
        raise ValueError("No target-lane follower at J's aborted changes")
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
    interactions = summarize(data)
    duration = len(rows) / 10
    moves = Counter(e["frame"] for e in interactions["events"])
    count = 0
    jerk_values = jerk(rows)
    for i, row in enumerate(rows):
        count += moves[i]
        nearby = []
        gap, winner = float("inf"), -1
        for j, (ds, d, _, x, y, _) in enumerate(row[9]):
            if abs(ds) <= RANGE:
                nearby.extend((j, round(ds * 100), round(-d * 100)))
            if abs(d - row[3]) < 2.2:
                clearance = hypot(x - row[10], y - row[11]) - 5
                if clearance < gap:
                    gap, winner = clearance, j
        if winner >= 0:
            gaps.append((gap, i))
        if actor is not None:
            dx, _, u, *_ = row[9][actor]
            extra = (
                [round(dx, 2), round(u * 3.6, 1)] if abs(dx) <= RANGE else [None, None]
            )
        elif data["seed"] == 88007:
            val = jerk_values[i]
            extra = [None if val is None else round(val, 3)]
        else:
            extra = [sum(abs(c[0]) < RANGE for c in row[9]), count]
        frames.append(
            [
                round(row[0], 4),
                round(-row[3] * 100),
                round(row[1] * 3.6, 1),
                round(max(0, -row[2]), 4),
                None if winner < 0 else round(gap, 3),
                winner,
                nearby,
                *extra,
            ]
        )
    minimum, closest = min(gaps)
    if not isclose(minimum, data["metrics"]["gap_m"], abs_tol=1e-6):
        raise ValueError("Minimum clearance differs from native metric")
    if data["seed"] != 88007 and any(
        a[0] > b[0] for a, b in itertools.pairwise(frames)
    ):
        raise ValueError("Non-monotone road station")
    events = []
    for t, kind, a, b, *_ in data["events"]:
        if kind == "start":
            start = t
        if kind == "abort":
            # Reacceleration is an observation during this attempt, not a
            # causal label. Only report a speed increase of 0.5 m/s.
            if actor is not None:
                u0 = rows[start][9][actor][2]
                onset = next(
                    (
                        i
                        for i in range(start + 1, t + 1)
                        if rows[i][9][actor][2] - u0 >= 0.5
                        and rows[i][9][actor][0] < 0
                        and abs(rows[i][9][actor][1] + WIDTH * b) < WIDTH / 2
                    ),
                    None,
                )
                if onset is not None:
                    events.append([onset, "accelerate"])
            events.append([t, kind, a + 1, b + 1])
    stops = data["metrics"]["stops"]
    final = interactions["thirds"][2]
    boundary = data["route"]["finish"] * 2 / 3
    peak = max(range(len(rows)), key=lambda i: jerk_values[i] or 0)
    return {
        "frames": frames,
        "closest": closest,
        "gap": round(minimum, 5),
        "actor": actor,
        "events": events,
        "aborts": sum(e[1] == "abort" for e in events),
        "completions": sum(e[1] == "complete" for e in data["events"]),
        "duration": duration,
        "peak": peak,
        "jerk": jerk_values[peak] or 0,
        "firstStop": stops[0][0] if stops else None,
        "onset": next((i for i, r in enumerate(rows) if r[2] < -0.04), None),
        "launch": stops[0][2] if stops else None,
        "last": next((i for i, r in enumerate(rows) if r[0] >= boundary), None),
        "boundary": boundary,
        "density": final["near_mean"],
        "moves": final["moves"],
        "changes": [e["frame"] for e in interactions["events"]],
        "finalMove": next(
            (e["frame"] for e in interactions["events"] if e["third"] == 2), None
        ),
        "midFinal": min(
            range(len(rows)), key=lambda i: abs(rows[i][0] - 1.25 * boundary)
        ),
    }


def build(root: Path, out: Path):
    payload = {}
    k = root / "round_k23"
    for key in ("88005", "88007", "90001"):
        j = root / ("paired_trial/j" if key == "90001" else "round_j23")
        sides = []
        for folder in [j, k]:
            path = folder / f"{key}.json.gz"
            with gzip.open(path) as f:
                data = json.load(f)
            if data["seed"] != int(key):
                raise ValueError(f"Unexpected trace for {key}")
            if not sides:
                params = data["params"]
                geometry = data["route"]["geometry"]
                actor = rear_actor(data) if key == "88005" else None
            elif params != data["params"] or geometry != data["route"]["geometry"]:
                raise ValueError(f"Unpaired inputs for {key}")
            sides.append(extract(data, actor))
            del data
        payload[key] = sides
    docs = Path(__file__).resolve().parents[2] / "docs/development/R23J"
    baseline = {}
    for path in [
        docs / "summary.json",
        docs / "supplement-j.json",
        k / "reference/summary.json",
    ]:
        if path.is_file():
            baseline.update(json.loads(path.read_bytes()))
    matched_path = k / "matched/summary.json"
    matched = (
        json.loads(matched_path.read_bytes())["results"]
        if matched_path.exists()
        else {}
    )
    summaries = []
    for folder in (k, k / "cutins"):
        if not (folder / "summary.json").exists():
            continue
        for key, m in sorted(
            json.loads((folder / "summary.json").read_bytes()).items()
        ):
            if not key.isdecimal():
                raise ValueError("Invalid case ID")
            counts = m.get("ego_counts", {})
            old = baseline.get(key) if folder == k else None
            if key in payload:
                source = payload[key][1]
                if not isclose(source["duration"], m["frames"] / 10) or not isclose(
                    source["jerk"], m["quality"]["brake_jerk_peak"], abs_tol=1e-6
                ):
                    raise ValueError(f"Summary does not match K trace {key}")
            summaries.append(
                [
                    key,
                    m["ok"],
                    m["distance_m"],
                    m["frames"],
                    m["gap_m"],
                    m["quality"]["brake_jerk_peak"],
                    counts.get("complete", 0) if folder == k else None,
                    counts.get("abort", 0) if folder == k else None,
                    [old["ok"], old["frames"]] if old else None,
                    [matched[key]["ok"], matched[key]["frames"]]
                    if key in matched
                    else None,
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
<title>AutoDrive Studio · 复杂交通与通行效率</title>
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
.metric{padding:0 6px;border-left:1px solid var(--line)}.metric:first-child{border:0;padding-left:0}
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
#play{background:#007363;color:white;border-color:transparent;min-width:68px}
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
td.warn{color:var(--risk);font-weight:650}
@media(max-width:880px){
.roadset{grid-template-columns:1fr}.metrics{grid-template-columns:1fr 1fr;gap:10px 0}.metric:nth-child(3){border:0;padding-left:0}
.metric strong{font-size:clamp(14px,4.25vw,18px)}main,.mast{padding:0 13px}section{padding:13px}h1{font-size:21px}.road{height:107px}
.title{margin:13px 0}.mast{height:53px}.mast small{font-size:11px}.transport{gap:5px}
.transport button,.transport select{padding:6px 9px;font-size:13px}#step{display:none}
nav{width:100%}nav button{flex:1;font-size:clamp(10px,3vw,13px);padding:7px 0}.current b{font-size:15px}.roadset{gap:10px}
.key{gap:7px}small,#desc,footer{font-size:12px}.samples b{width:18px}.vs{margin:0 3px}
}
</style>
<header><div class="mast"><svg class="logo" viewBox="0 0 22 22" aria-hidden="true"><path d="M2 19 9 3h4l7 16h-4L11 8 6 19Z" fill="#fff"/><path stroke="#88e1c4" stroke-width="2" d="M11 12v3m0 1v3"/></svg><div>AutoDrive <span>Studio</span></div><small>J 基线 → K 候选 · 10 Hz</small></div></header>
<main>
<div class="row title"><div><h1 id="title"></h1><div id="desc"></div></div>
<nav id="tabs"><button data-key="88005">88005 后车</button><button data-key="88007">88007 跟停</button><button data-key="90001">90001 车流</button></nav></div>
<section class="metrics" id="metrics"></section>
<section>
<div class="row"><div id="pos"></div><small class="key"><span><i style="background:#35d8bb"></i>自车</span><span><i style="background:#ebbd69"></i>周车</span><span><i style="background:#eb8270"></i>最小净空对应车</span><span id="rear"></span></small></div>
<div class="roadset"><div><div class="box"><b class="i">R2.3-J 基线</b><em id="status0"></em></div><canvas class="road" id="road0"></canvas><div class="current" id="read0"></div></div>
<div><div class="box"><b class="j">R2.3-K 候选</b><em id="status1"></em></div><canvas class="road" id="road1"></canvas><div class="current" id="read1"></div></div></div>
<div class="signal"><b id="graphTitle"></b><div class="key"><strong class="i">┅ J</strong><strong class="j">━ K</strong><button id="scope"></button></div></div>
<canvas id="plot" aria-label="点击轨迹及指令曲线定位"></canvas>
<input id="seek" type="range" aria-label="回放位置">
<div class="transport"><button id="play">▶ 播放</button><button id="prev">上帧</button><button id="next">下帧</button><select id="rate" aria-label="播放速度"><option value="0.5">0.5×</option><option value="1">1×</option><option value="4">4×</option><option value="12">12×</option></select><small id="step"></small></div>
</section>
<section><div class="row"><h2>事件定位</h2><small>点击事件跳转到对应的实测帧</small></div><div class="samples" id="actions0"></div><div class="samples" id="actions1"></div></section>
<section id="summary"><details><summary>查看 K 版回归与独立盲测</summary>
<p>长路用时差为 K 减 J，负值表示 K 更快。盲测长路还单列了固定 K 周车模型、只换回 J 自车规划器的对照。三种组合共用初始条件，每条路线只计一次。点击三个重点场景编号可进入实测回放。</p>
<div id="batch" style="max-width:100%;overflow:auto"></div></details></section>
<footer id="note"></footer></main>
<script>
const D=%%PAYLOAD%%,$=id=>document.getElementById(id);
let key,pair,rear,queue,flow,base,focus,idx,playing=false,start,begin,token=0,scope=false,low,high,axes;
const fmt=(x,n=2)=>x==null?'—':x.toFixed(n);
const time=f=>fmt(f/10,1)+' s';
const label=(t,f)=>queue?time(f):fmt(t.frames[f][0]/1000,3)+' km';
function at(t,f){return queue?f/10:t.frames[f][0]}
function nearest(t,x){
 if(queue)return Math.min(t.frames.length-1,Math.max(0,Math.round(x*10)));
 let a=0,b=t.frames.length-1;
 while(a<b){const m=(a+b)>>1;if(at(t,m)<x)a=m+1;else b=m}
 return a>0&&Math.abs(at(t,a-1)-x)<Math.abs(at(t,a)-x)?a-1:a;
}
function prepare(id){
 const c=$(id),w=c.clientWidth,h=c.clientHeight;
 c.width=2*w;c.height=2*h;const g=c.getContext('2d');g.scale(2,2);return [g,w,h];
}
function road(j,r){
 const [g,w,h]=prepare('road'+j),lh=(h-18)/3,px=w/(flow?123:w<370?50:78),cx=w/2;
 g.fillStyle='#293f52';g.fillRect(0,9,w,h-18);
 for(let l=0;l<4;l++){
  g.setLineDash(l===1||l===2?[12,10]:[]);g.strokeStyle='#839dab';g.beginPath();g.moveTo(0,9+l*lh);g.lineTo(w,9+l*lh);g.stroke()
 }
 g.setLineDash([3,4]);g.strokeStyle='#a7e3d7';g.beginPath();g.moveTo(cx,0);g.lineTo(cx,h);g.stroke();g.setLineDash([]);
 function car(k,d,y){
  const x=cx+d*px,cy=9+lh*(.5+y/350),b=Math.max(flow?12:18,px*4.8),a=Math.min(22,lh*.59);
  g.fillStyle=k===-1?'#35d8bb':rear&&k===pair[0].actor?'#7cc9ff':k===r[5]?'#ff9381':'#ebbd69';
  g.beginPath();g.roundRect(x-b/2,cy-a/2,b,a,Math.min(a/3,5));g.fill();
  g.fillStyle='#183348';g.fillRect(x+b*.24,cy-a*.35,b*.10,a*.7);g.fillRect(x-b*.4,cy-a*.3,b*.07,a*.6);
  g.textAlign='center';g.font='bold '+(flow&&w<400?8:11)+'px sans-serif';g.fillText(k===-1?'›':k+1,x-b*.03,cy+4)
 }
 for(let i=0;i<r[6].length;i+=3)car(r[6][i],r[6][i+1]/100,r[6][i+2]);
 car(-1,0,r[1]);
}

function series(r,j){
 if(rear)return j?r[8]:1+r[1]/350;
 if(queue)return j?r[7]:r[2];
 return r[7+j];
}
function plot(){
 const [g,w]=prepare('plot'),l=37,right=w-12;
 const x=a=>l+(right-l)*(a-low)/(high-low);
 g.font='11px sans-serif';g.textBaseline='middle';
 const y=(v,j)=>rear&&!j?15+(v-1)*25:(j?133:69)-(j?48:55)*v/axes[j];
 g.fillStyle='#f6f8fa';g.fillRect(l,9,right-l,63);g.fillRect(l,83,right-l,51);
 const labels=rear?[[1,0,'L1'],[2,0,'L2'],[3,0,'L3']]:[[axes[0],0,axes[0]],[0,0,'0']];
 for(const [v,j,name] of [...labels,[axes[1],1,axes[1]],[0,1,'0']]){
  g.fillStyle='#526b80';g.textAlign='right';g.fillText(name,l-6,y(v,j));
  g.strokeStyle='#dde5ec';g.beginPath();g.moveTo(l,y(v,j));g.lineTo(right,y(v,j));g.stroke()
 }
 g.save();g.beginPath();g.rect(l,0,right-l,139);g.clip();
 if(flow){
  const bx=x(pair[0].boundary);
  g.fillStyle='#ecf1e6';g.fillRect(bx,9,right-bx,63);g.fillRect(bx,83,right-bx,51)
 }
 for(let j=0;j<2;j++)for(let a=0;a<2;a++){
  const t=pair[a];g.strokeStyle=a?'#007363':'#555fa4';g.lineWidth=a?1.8:2.3;g.setLineDash(a?[]:[5,2]);g.beginPath();let pen=false;
  for(let f=Math.max(0,nearest(t,low)-1);f<=Math.min(t.frames.length-1,nearest(t,high)+1);f++){
   const v=series(t.frames[f],j); if(v===null){pen=false;continue}
   g[pen?'lineTo':'moveTo'](x(at(t,f)),y(v,j));pen=true
  }g.stroke();g.setLineDash([]);
  function dot(f,color){
   if(f===null)return;
   const v=series(t.frames[f],j);if(v===null)return;
   g.fillStyle=color;g.beginPath();g.arc(x(at(t,f)),y(v,j),3.5,0,7);g.fill();
  }
  if(rear)for(const [f,type] of t.events){
   if(type==='abort'&&!j)dot(f,'#b93e32');
   if(type==='accelerate'&&j)dot(f,'#0079b0')
  }
  if(queue)dot(j?t.peak:t.firstStop,a?'#007363':'#555fa4');
  if(flow&&j)for(const f of t.changes)dot(f,a?'#007363':'#555fa4')
 }
 g.restore();g.lineWidth=1;g.strokeStyle='#172e40';g.beginPath();g.moveTo(x(focus),6);g.lineTo(x(focus),136);g.stroke();
 g.textBaseline='alphabetic';g.fillStyle='#526b80';
 const ticks=w<420?3:4;
 for(let i=0;i<=ticks;i++){let t=low+(high-low)*i/ticks;g.textAlign=i===0?'left':i===ticks?'right':'center';g.fillText(queue?fmt(t,1)+' s':fmt(t/1000,scope?2:3)+' km',x(t),153)}
}
function windowAt(){
 const left=Math.min(...pair.map(t=>at(t,0))),right=Math.max(...pair.map(t=>at(t,t.frames.length-1)));
 const span=scope?right-left:Math.min(queue?12:flow?640:125,right-left);
 low=Math.min(right-span,Math.max(left,focus-span*.48));high=low+span;
 $('scope').textContent=scope?'放大当前路段':'查看全程';
 const t=pair[base],s=$('seek');s.min=nearest(t,low);s.max=nearest(t,high);s.value=idx;
}
function paint(){
 focus=at(pair[base],idx);
 if(focus<low-.0001||focus>high+.0001)windowAt();
 $('seek').value=idx;
 $('pos').textContent=queue?'仿真时间 '+time(idx):'里程 '+fmt(focus/1000,3)+' km · '+time(idx);
 $('step').textContent='按 '+(base?'K':'J')+' 版的 0.1 秒步长回放';
 for(let j=0;j<2;j++){
  const t=pair[j],f=j===base?idx:nearest(t,focus),r=t.frames[f];
  if(focus<at(t,0)-.00001||focus>at(t,t.frames.length-1)+.00001){
   $('status'+j).textContent='该位置无记录';$('read'+j).replaceChildren();prepare('road'+j);continue
  }
  $('status'+j).textContent=time(f)+'　'+fmt(r[0],1)+' m　'+fmt(r[2],1)+' km/h';
  const fields=[['估算净空',r[4],2,'m']];
  if(rear)fields.push(['蓝车相对位置',r[7],1,'m'],['蓝车速度',r[8],1,'km/h']);
  if(queue)fields.push(['制动指令',r[3],3,''],['加加速度',r[7],2,'m/s³']);
  if(flow)fields.push(['60 米内周车',r[7],0,'辆'],['周车累计换道',r[8],0,'次']);
  $('read'+j).innerHTML=fields.map(([name,v,n,u])=>'<div><small>'+name+'</small><b>'+(v==null?'—':fmt(v,n)+' '+u)+'</b></div>').join('');
  road(j,r)
 }
 for(const b of document.querySelectorAll('.samples button'))b.classList.toggle('selected',Number(b.dataset.side)===base&&Number(b.dataset.frame)===idx);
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
 key=k;pair=D[k];rear=k==='88005';queue=k==='88007';flow=k==='90001';
 axes=[0,1].map(j=>{
  let mx=1;
  for(const t of pair)for(const r of t.frames)mx=Math.max(mx,series(r,j)??0);
  return Math.ceil(mx/5)*5
 });
 for(const b of document.querySelectorAll('nav button')){
  b.classList.toggle('active',b.dataset.key===k);b.setAttribute('aria-pressed',b.dataset.key===k)
 }
 $('title').textContent=rear?'后车加速与变道撤销':queue?'拥堵跟停与制动平顺性':'长路后段的车流与换道';
 const delta=pair[1].duration-pair[0].duration;
 $('desc').textContent=(queue?'按仿真时间对齐':'按道路里程对齐')+' · '+(Math.abs(delta)<.05?'两版用时相同':'K 版用时'+(delta>0?'增加 ':'减少 ')+fmt(Math.abs(delta),1)+' 秒');
 $('rear').innerHTML=rear?'<i style="background:#7cc9ff"></i>周车 '+(pair[0].actor+1):'';
 const defs=rear?[['自车变道撤销','aborts',0,'次'],['自车变道完成','completions',0,'次']]:
 queue?[['制动加加速度峰值','jerk',2,'m/s³'],['首次停稳时刻','firstStop',1,'s']]:
 [['后段平均周车数','density',2,'辆'],['后段周车换道','moves',0,'次']];
 defs.push(['全程最小估算净空','gap',2,'m'],['行程用时','duration',1,'s']);
 $('metrics').innerHTML=defs.map(([name,z,n,u])=>{
  const v=t=>t[z]==null?'—':fmt(t[z]/(z==='firstStop'?10:1),n);
  return '<div class="metric"><small>'+name+' · '+u+'</small><div><strong class="i">'+v(pair[0])+'</strong><span class="vs">→</span><strong class="j">'+v(pair[1])+'</strong></div></div>'
 }).join('');
 $('graphTitle').textContent=rear?'上图 · 自车车道　下图 · 蓝车速度 (km/h)':queue?'上图 · 自车速度 (km/h)　下图 · 制动加加速度 (m/s³)':'上图 · 附近周车数　下图 · 周车累计换道次数';
 $('rate').value=queue?'0.5':flow?'12':'1';
 $('note').textContent='两版使用相同初始条件，周车响应可能不同。右侧为行驶前方，弯道按道路中心线展开。横向差小于 2.2 米的前后车辆中，取平面中心距离减 5 米的最小值作为估算净空。'+(rear?
 '蓝车是 J 版撤销前最常遇到的目标车道后车，位置为负表示在自车后方。蓝点为变道开始后该车增速达到 0.5 米/秒的首帧，红点为自车撤销。超出前后 60 米时不绘制蓝车速度。':
 queue?'车速低于 0.2 米/秒连续至少 6 帧时，以首帧记为停稳时刻。制动指令取归一化踏板负值的绝对值。加加速度取速度的二阶差分绝对值，仅在相邻两帧至少一次踏板低于 −0.04 时显示。':
 '在 90001 的交叉对照中，单独替换周车模型就复现了后段车流的变化。浅绿色表示道路最后三分之一。上图按帧统计前后 60 米内的周车，下图自起点累计，圆点标记已确认换道的越线时刻。换道计数要求周车在相邻车道中心均稳定至少 6 帧，且越线和进入稳定状态时均在 60 米内。')+' 仅供仿真复核。';
 for(let j=0;j<2;j++){
  const t=pair[j],a=$('actions'+j);
  a.innerHTML='<b class="'+(j?'j':'i')+'">'+(j?'K':'J')+'</b>';
  function add(f,s,alert=false){
   if(f===null||f===undefined)return;
   const b=document.createElement('button');b.textContent=s+' · '+label(t,f);if(alert)b.className='risk';
   b.dataset.side=j;b.dataset.frame=f;b.onclick=()=>jump(j,f,true);a.append(b)
  }
  if(rear)for(const [f,type,l,d] of t.events){
   if(type==='abort')add(f,'撤销 L'+l+'→L'+d,true);
   else add(f,'后车加速')
  }
  if(queue){
   add(t.onset,'首次制动');add(t.firstStop,'首次停稳');add(t.peak,'制动加加速度峰值',true);add(t.launch,'首次起步')
  }
  if(flow){
   add(t.last,'进入后段');add(t.finalMove,'后段首次周车换道');add(t.midFinal,'后段中点')
  }
  add(t.closest,'最小净空')
 }
 const start=rear?pair[0].events.find(e=>e[1]==='abort')?.[0]:queue?pair[0].firstStop:pair[0].midFinal;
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
 ['独立盲测 · 长路',k=>k.startsWith('91')],['独立盲测 · 强切入',k=>k.startsWith('92')],
 ['已知回归 · 长路',k=>!['87','89','91','92'].includes(k.slice(0,2))],['已知回归 · 强切入',k=>['87','89'].includes(k.slice(0,2))]]){
 const rows=runs.filter(r=>filter(r[0]));if(!rows.length)continue;
 const table=document.createElement('table');
 const paired=rows.every(row=>row[8]!=null);
 const controlled=rows.every(row=>row[9]!=null);
 const reasons={clean:'碰撞或异常',traffic:'周车状态',route:'到达终点',tracking:'跟踪',gap:'净空',settled:'稳定保持',comfort:'控制平顺性',navigation:'导航',passing:'超车',density:'周车密度',sustained_density:'持续密度',middle_move:'中段换道',final_move:'后段换道',distinct_drivers:'多车参与',interaction:'交互',clearance_2m:'净空 2 米',close_entry:'近距离切入',launch:'起步',brake:'制动',cycles:'跟停次数',retention:'停稳',continuity:'连续性',cutins:'切入',contest:'争道',within_pavement:'道路边界'};
 const head=['场景',...(paired?['J 结果','J 用时 s']:[]),'K 结果','K 用时 s',...(paired?['用时差 s']:[]),...(controlled?['J 自车 + K 周车 / 用时 s']:[]),'K 行驶 km','K 最小净空 m','K 制动加加速度峰值 m/s³',...(paired?['K 完成 / 撤销']:[]),...(rows.some(row=>!row[1])?['K 未通过项']:[])];
 const status=ok=>'<td class="'+(ok?'':'warn')+'">'+(ok?'通过':'未通过')+'</td>';
 const body=rows.map(([k,ok,dist,n,gap,jerk,c,a,old,ref,failures])=>{
  const row= D[k]?'<button data-focus="'+k+'">'+k+'</button>':k;
  const diff=paired?(n-old[1])/10:0;
  const values=[fmt(n/10,1),...(paired?[(diff>0?'+':'')+fmt(diff,1)]:[]),...(controlled?[(ref[0]?'通过':'未通过')+' / '+fmt(ref[1]/10,1)]:[]),fmt(dist/1000,3),fmt(gap),fmt(jerk),...(paired?[c+' / '+a]:[]),...(rows.some(row=>!row[1])?[failures.map(k=>reasons[k]||k).join('、')||'—']:[])];
  return '<tr><td>'+row+'</td>'+(paired?status(old[0])+'<td>'+fmt(old[1]/10,1)+'</td>':'')+status(ok)+values.map(v=>'<td>'+v+'</td>').join('')+'</tr>'
 }).join('');
 const passed=rows.filter(r=>r[1]).length;
 const prior=paired?'J 通过 '+rows.filter(r=>r[8][0]).length+' / '+rows.length+'　':'';
 table.innerHTML='<caption>'+name+'　'+prior+'K 通过 '+passed+' / '+rows.length+'</caption><thead><tr>'+head.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody>';
 $('batch').append(table);
}
for(const b of document.querySelectorAll('[data-focus]'))b.onclick=()=>{setCase(b.dataset.focus);window.scrollTo(0,0)};
window.onresize=paint;setCase('88005');
</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.root, args.output)
