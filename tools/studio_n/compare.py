"""Build a standalone 10 Hz M/N manoeuvre and braking comparison."""

import argparse
import gzip
import json
import sys
from bisect import bisect_right
from hashlib import sha256
from math import ceil, isclose
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_m.compare import extract as road_frames
from tools.studio_m.compare import jerk, summary
from tools.studio_m.diagnostics import reversals

ROUTES = ("93004", "96003", "91000", "96001", "90001")
BOUNDS = (0.5, 1, 2, 4, 8)


def intervals(turns):
    """Pair each new start with the last completion, including aborted returns."""
    last = None
    pairs = []
    for start, end, a, b, kind in turns:
        if last is not None:
            tick, old_a, old_b = last
            pairs.append([tick, start, a, b, (old_a, old_b) == (b, a), kind])
        if kind == "complete":
            last = end, a, b
    return pairs


def distribution(observations):
    """Each cell stores its count and the frame of its highest sample."""
    bins = [[] for _ in range(len(BOUNDS) + 1)]
    for value, frame in observations:
        bins[bisect_right(BOUNDS, value)].append((value, frame))
    return {
        "mean": mean(v for v, _ in observations) if observations else 0,
        "p95": sorted(observations)[ceil(0.95 * len(observations)) - 1][0]
        if observations
        else None,
        "peak": max(observations, default=(None, None))[0],
        "cells": [[len(cell), max(cell, default=(None, None))[1]] for cell in bins],
    }


def extract(data):
    key = str(data["seed"])
    result = road_frames(data, 6000 if key == "90001" else None)
    rows = data["rows"]
    waits = intervals(result["turns"])
    quick = [[p, q] for p, q, _, _, back, _ in waits if back and q - p < 150]
    if quick != reversals(data["events"]):
        raise ValueError("Return intervals disagree with the M diagnostic")
    result.update(
        waits=waits,
        quick=len(quick),
        shortest=min(
            ((q - p) / 10 for p, q, _, _, back, _ in waits if back), default=None
        ),
    )
    # The M viewer focused on stop windows on 91000. N needs its target lane.
    if key == "91000":
        for r, q in zip(result["frames"], rows, strict=True):
            r[8] = q[8] + 1
    if key == "96001":
        j_samples, d_samples = [], []
        for i, (r, j) in enumerate(zip(result["frames"], jerk(rows), strict=True)):
            # Both distributions use precisely the same braking sample mask.
            d = max(0, 10 * (rows[i][1] - rows[i + 1][1])) if j is not None else None
            r[7] = round(j, 5) if j is not None else None
            r[8] = round(d, 5) if d is not None else None
            if j is not None:
                j_samples.append((j, i))
                d_samples.append((d, i))
        braking = distribution(j_samples)
        result.update(
            brake=braking,
            decel=distribution(d_samples),
            halts=data["metrics"]["stops"],
            brakeCount=len(j_samples),
            jerkMean=braking["mean"],
            edges=BOUNDS,
        )
    return result


def build(root: Path, out: Path):
    payload = {}
    prior = root / "round_m23"
    current = root / "round_n23"
    baseline = (
        summary(prior) | summary(prior / "cutins") | summary(current / "reference")
    )
    scores = summary(current)
    for key in ROUTES:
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
            elif params != data["params"] or geometry != data["route"]["geometry"]:
                raise ValueError(f"Unpaired inputs for {key}")
            side = extract(data)
            if records:
                m = records[key]
                quality = m["quality"]
                if sha256(path.read_bytes()).hexdigest() != m["trace_sha256"]:
                    raise ValueError(f"Digest differs from summary {path}")
                if (
                    side["duration"] != m["frames"] / 10
                    or not isclose(
                        side["jerk"], quality["brake_jerk_peak"], abs_tol=1e-6
                    )
                    or (
                        key == "96001"
                        and (
                            side["brakeCount"] != quality["brake_frames"]
                            or not isclose(
                                side["jerkMean"],
                                quality["brake_jerk_mean"],
                                abs_tol=1e-7,
                            )
                        )
                    )
                ):
                    raise ValueError(f"Metrics differ from summary {path}")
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
                    m["quality"]["brake_jerk_mean"],
                    counts.get("complete", 0),
                    counts.get("abort", 0),
                    [old["ok"], old["frames"], old["quality"]["brake_jerk_mean"]]
                    if old
                    else None,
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
<title>AutoDrive Studio · 连续变道与制动平顺性</title>
<style>
:root{--ink:#152d42;--soft:#526b80;--i:#555fa4;--j:#007363;--risk:#b93e32;--line:#dee6ed}
*{box-sizing:border-box}
body{margin:0 auto;background:#f3f6f9;font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei","Noto Sans CJK SC",sans-serif;color:var(--ink);font-variant-numeric:tabular-nums}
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
nav{gap:3px;background:#e4ebf1;border-radius:10px;padding:4px}
nav button{padding:7px 9px;background:none;font-weight:600;font-size:14px;border:0}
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

.title h1{line-height:1.34}
#segments{display:grid;gap:5px;grid-template-columns:repeat(auto-fit,minmax(85px,1fr));margin-top:10px}
#segments button{font-size:13px;padding:7px 4px;color:var(--soft);line-height:1.35}
#segments button strong{display:block;font-size:15px;color:var(--ink);margin:2px 0}
#segments button[data-sign="-1"] strong{color:var(--j)}
#segments button[data-sign="1"] strong{color:#a55121}
#segments button.active{border-color:var(--j);background:#eaf6f3}
#sections small{font-size:12px}
#segmentRead{font-size:13px;margin-top:9px;line-height:1.7}
#segmentRead b{display:inline-block}
.samples .risk{border-color:#edc8c3}
.samples .risk.selected{background:#fff5f3;color:#ad4238}
#summary p{font-size:13px;color:var(--soft)}
#badge{font-weight:600}
@media(max-width:1010px){
nav{width:100%}nav button{flex:1;font-size:13px;padding:6px 2px}
}
@media(max-width:580px){
nav button{font-size:12px;line-height:1.5;flex-basis:0;padding:4px 0}
nav button span{display:block}
#segments{grid-template-columns:repeat(3,1fr)}
#segments button strong,#segmentRead{font-size:13px}
#desc{font-size:12px}#detail span{margin-right:9px}
#summary caption{white-space:normal;max-width:300px}
.roadset{margin-top:9px}
}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:10px}
.waitset{margin-top:8px;display:flex;gap:6px;flex-wrap:wrap}
.waitset button{padding:5px 8px;font-size:13px;line-height:1.45}
.waitset .risk{border-color:#e6b8b5;background:#fff7f2}
.waitset .selected{outline:2px solid currentColor;outline-offset:-2px}
#distribution select{font-size:13px}
#stats{font-size:14px;font-weight:600;margin-bottom:14px}
#stats span{margin-left:10px;display:inline-block}
#bars{display:grid;grid-template-columns:72px repeat(2,1fr);align-items:center;gap:6px 16px;margin-bottom:12px;font-size:13px}
#bars button{text-align:right;border:1px solid transparent;padding:4px 6px;position:relative;isolation:isolate;overflow:hidden;font-size:13px;background:#f4f6fa}
#bars button:not(:disabled):hover,#bars .selected{border-color:currentColor}
#bars button:disabled{color:#8194a0;cursor:default}
#bars button i{height:100%;position:absolute;left:0;top:0;background:currentColor;opacity:.2;z-index:-1}
#bars b{color:var(--soft);font-weight:500}
#bars strong{display:inline-block;width:60px}
#bars em{font-style:normal}
#bars button .label{float:left;font-weight:700}
#variable{padding:5px 8px}
#note{overflow-wrap:anywhere}
@media(max-width:680px){
#timing .two{grid-template-columns:1fr}
#distribution .two{gap:5px;font-size:12px}
#bars{grid-template-columns:45px 1fr 1fr;gap:5px}
#bars button{font-size:11px;padding:5px 3px}
#bars strong{width:40px}
#stats span{margin:0;display:block}
#stats{margin-bottom:7px}
#bars b{font-size:11px}
#bars em{font-size:10px}
.waitset button{font-size:12px}
.metrics .metric small{font-size:11px}
.current b{font-size:13px}
}
</style>
<header><div class="mast"><svg class="logo" viewBox="0 0 22 22" aria-hidden="true"><path d="M2 19 9 3h4l7 16h-4L11 8 6 19Z" fill="#fff"/><path stroke="#88e1c4" stroke-width="2" d="M11 12v3m0 1v3"/></svg><div>AutoDrive <span>Studio</span></div><small>M 基线 → N 候选 · 10 Hz</small></div></header>
<main>
<div class="row title"><div><h1 id="title"></h1><div id="desc"></div></div>

<nav id="tabs" aria-label="选择路线"></nav></div>
<section class="metrics" id="metrics"></section>
<section id="player">
<div class="row"><div id="pos"></div><small class="key"><span><i style="background:#35d8bb"></i>自车</span><span><i style="background:#ebbd69"></i>周车</span><span><i style="background:#eb8270"></i>最近车</span><span id="badge"></span></small></div>
<div class="roadset"><div><div class="box"><b class="i">R2.3-M 基线</b><em id="status0"></em></div><canvas class="road" id="road0"></canvas><div class="current" id="read0"></div></div>
<div><div class="box"><b class="j">R2.3-N 候选</b><em id="status1"></em></div><canvas class="road" id="road1"></canvas><div class="current" id="read1"></div></div></div>
<div id="detail"></div><div class="signal"><b id="graphTitle"></b><div class="key"><strong class="i">┅ M</strong><strong class="j">━ N</strong><button id="scope"></button></div></div>
<canvas id="plot" aria-label="点击轨迹及指令曲线定位"></canvas>
<input id="seek" type="range" aria-label="回放位置">
<div class="transport"><button id="play">▶ 播放</button><button id="prev">上帧</button><button id="next">下帧</button><select id="rate" aria-label="播放速度"><option value="0.5">0.5×</option><option value="1">1×</option><option value="4">4×</option><option value="12">12×</option></select><small id="step"></small></div>
</section>
<section id="timing">
 <div class="row"><h2>连续变道间隔</h2><small>从上一次完成到下一次发起 · 选择间隔查看发起帧</small></div>
 <div class="two"><div id="intervals0"></div><div id="intervals1"></div></div>
</section>
<section id="distribution">
 <div class="row"><h2>制动样本分布</h2><select id="variable" aria-label="选择制动指标"><option value="brake">绝对加加速度 · m/s³</option><option value="decel">减速度 · m/s²</option></select></div>
 <div class="two" id="stats"></div>
 <div id="bars"></div>
 <small>每组下界计入，上界不计入。条长表示该版本制动样本占比。点击条形定位到组内最大值。</small>
</section>
<section id="sections"><div class="row"><h2>分段用时差</h2><small>点击区段定位起点 · N 减 M，负值更快</small></div><div id="segments"></div><div id="segmentRead"></div></section>
<section><div class="row"><h2>事件定位</h2><small>点击事件，以对应版本逐帧播放</small></div><div class="samples" id="actions0"></div><div class="samples" id="actions1"></div></section>
<section id="summary"><details><summary>查看 N 版回归与独立盲测</summary>
<p>每对长路采用相同的初始交通条件。用时差为 N 减 M，负值表示 N 用时更短。可横向滚动表格，点击重点场景编号返回回放。</p>
<div id="batch" style="max-width:100%;overflow:auto"></div></details></section>
<footer id="note"></footer></main>
<script>
const D=%%PAYLOAD%%,$=id=>document.getElementById(id);
let key,pair,turn,queue,flow,base,focus,idx,playing=false,start,begin,token=0,scope=false,low,high,axes;
const fmt=(x,n=2)=>x==null?'—':x.toFixed(n);
const time=f=>fmt(f/10,1)+' s';
const label=(t,f)=>queue?time(f):fmt(t.frames[f][0]/1000,3)+' km';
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
 // A 10 Hz car usually overshoots the finish by a fraction of a metre.
 // Align both final ticks on the finish gate, retain raw positions in the readout.
 if(!queue)for(const t of pair){
  let station=-Infinity;
  t.station=t.frames.map(r=>station=Math.min(t.finish,Math.max(station,r[0])));
 }
 if(flow){
  const end=Math.min(...pair.map(t=>t.station.at(-1)));
  const marks=new Set([0,split(),end]);
  for(const t of pair)for(const x of t.station)if(x<=end)marks.add(x);
  pair.diff=[...marks].sort((a,b)=>a-b).filter(x=>x<=end).map(x=>[x,deltaAt(x)]);
 }
}

const config={
 '93004':['往返','混合道路的变道往返'],
 '96003':['导航','导航途中的变道间隔'],
 '91000':['跟停','跟停后的车道选择'],
 '96001':['制动','制动平顺性与强度'],
 '90001':['通行','长距离跟车与通行效率',6000]
};
const split=()=>config[key][2];
const mode=r=>['跟车','巡航','制动','变道','撤销','停稳','起步','准备','过弯','切入','让行','并线'][r[9]]||'行驶';
const lane=r=>1+r[1]/350;
const arms=['M','N'],colors=['i','j'];
function prepare(id){
 const c=$(id),w=c.clientWidth,h=c.clientHeight;
 c.width=2*w;c.height=2*h;const g=c.getContext('2d');g.scale(2,2);return [g,w,h];
}
function road(j,r){
 const [g,w,h]=prepare('road'+j),lh=(h-18)/3,px=w/(flow?123:turn?92:w<370?50:78),cx=w/2;
 g.fillStyle='#293f52';g.fillRect(0,9,w,h-18);
 for(let l=0;l<4;l++){
  g.setLineDash(l===1||l===2?[12,10]:[]);g.strokeStyle='#839dab';g.beginPath();g.moveTo(0,9+l*lh);g.lineTo(w,9+l*lh);g.stroke()
 }
 g.setLineDash([3,4]);g.strokeStyle='#a7e3d7';g.beginPath();g.moveTo(cx,0);g.lineTo(cx,h);g.stroke();g.setLineDash([]);
 function car(k,d,y){
  const x=cx+d*px,cy=9+lh*(.5+y/350),b=Math.max(flow||turn?14:18,px*4.8),a=Math.min(22,lh*.59);
  g.fillStyle=k===-1?'#35d8bb':k===r[5]?'#ff9381':'#ebbd69';
  g.beginPath();g.roundRect(x-b/2,cy-a/2,b,a,Math.min(a/3,5));g.fill();
  g.fillStyle='#183348';
  if(b>=20){g.fillRect(x+b*.24,cy-a*.35,b*.10,a*.7);g.fillRect(x-b*.4,cy-a*.3,b*.07,a*.6)}
  g.textAlign='center';g.font='bold '+(b<20?9:11)+'px sans-serif';g.fillText(k===-1?'›':k+1,x-b*.03,cy+4)
 }
 for(let i=0;i<r[6].length;i+=3)car(r[6][i],r[6][i+1]/100,r[6][i+2]);
 car(-1,0,r[1]);
}


function series(r,j){
 if(turn)return j?lane(r):r[8];
 if(queue)return j?r[brakeField]:Math.max(0,-r[3]);
 return r[2];
}
function limits(j){
 if(turn)return [3,1];
 if(queue&&!j)return [0,1];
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
  if(flow){
   const start=Math.max(l,x(split()));if(start<right){g.fillStyle='#e7f4ef';g.fillRect(start,top,right-start,62)}
  }
  if(turn)for(const t of pair)for(const [from,to] of t.waits.filter(rapid)){
   const start=Math.max(l,x(at(t,from))),end=Math.min(right,x(at(t,to)));
   if(start<end){g.fillStyle='#ffecdd';g.fillRect(start,top,end-start,62)}
  }
  const rows=turn?[1,2,3]:[...axes[j]];
  if(axes[j][0]<0&&axes[j][1]>0){
   // Keep the zero crossing legible even if one bound is very near it.
   if(Math.abs(y(rows[0],j)-y(0,j))<11)rows.shift();
   if(Math.abs(y(rows.at(-1),j)-y(0,j))<11)rows.pop();
   rows.push(0)
  }
  for(const v of rows){
   g.fillStyle='#526b80';g.textAlign='right';g.fillText((turn?'L':'')+v,l-6,y(v,j));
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
    if(pen&&turn&&!j)g.lineTo(x(at(t,f)),y(series(t.frames[f-1],j),j));
    g[pen?'lineTo':'moveTo'](x(at(t,f)),y(v,j));pen=true
   }g.stroke();g.setLineDash([]);
   const dot=(f,c)=>point(at(t,f),series(t.frames[f],j),j,c);
   if(turn&&!j){
    for(const [from,to] of t.waits.filter(rapid)){dot(from,'#1486b0');dot(to,'#b93e32')}
   }
   if(queue&&j){const peak=brakeField===7?t.peak:t.decel.cells.filter(c=>c[0]).at(-1)?.[1];if(peak!=null)dot(peak,color)}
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
 const display=$('detail');
 const span=(name,val,color='')=>'<span>'+name+'　<b class="'+color+'">'+val+'</b></span>';
 if(flow){
  const now=deltaAt(focus),initial=deltaAt(split());
  const view=v=>v==null?'—':signed(v)+' s';
  display.innerHTML=span('累计用时差',view(now))+span(split()/1000+' km 后新增差值',focus<split()||now==null||initial==null?'—':view((Math.round(now*10)-Math.round(initial*10))/10))+'<em>负值表示 N 更快</em>';
  refreshSegments();
  return;
 }
 display.innerHTML=pair.map((t,j)=>{
  const f=j===base?idx:nearest(t,focus),r=t.frames[f],name=arms[j],color=colors[j];
  if(focus<at(t,0)||focus>at(t,t.frames.length-1))return span(name,'—',color);
  if(queue){
   return span(name+' · '+time(f),r[8]===null?'非制动样本':'减速度 '+fmt(r[8],2)+' m/s²',color)
  }
  const wait=t.waits.find(w=>w[0]<=f&&f<=w[1]&&rapid(w));
  if(wait)return span(name+' · '+time(f),'快速返回间隔 '+time(wait[1]-wait[0]),color);
  const attempt=t.turns.find(([s,e])=>s<=f&&(e===null||f<=e));
  const status=attempt?(f===attempt[1]?(attempt[4]==='abort'?'撤销':'完成'):'变道中')+' · '+time(f-attempt[0]):mode(r);
  return span(name+' · '+time(f),status,color)
 }).join('')+'<em>'+(queue?'圆点为下图全程峰值':'蓝点为上次完成，红点为快速返回发起')+'</em>';
}
function windowAt(){
 const left=Math.min(...pair.map(t=>at(t,0))),right=Math.max(...pair.map(t=>at(t,t.frames.length-1)));
 const span=scope?right-left:Math.min(queue?16:flow?690:300,right-left);
 low=Math.min(right-span,Math.max(left,focus-span*.48));high=low+span;
 $('scope').textContent=scope?'局部放大':'查看全程';
 const t=pair[base],s=$('seek');s.min=nearest(t,low);s.max=nearest(t,high);s.value=idx;
}
function paint(){
 focus=at(pair[base],idx);
 if(focus<low-.0001||focus>high+.0001)windowAt();
 $('seek').value=idx;
 $('pos').textContent=queue?'仿真时间 '+time(idx):'里程 '+fmt(focus/1000,3)+' km';
 $('step').textContent='按 '+(arms[base])+' 版的 0.1 秒步长回放';
 for(let j=0;j<2;j++){
  const t=pair[j],f=j===base?idx:flow?first(t,focus):nearest(t,focus),r=t.frames[f];
  if(!r||focus<at(t,0)-.00001||focus>at(t,t.frames.length-1)+.00001){
   $('status'+j).textContent='该位置无记录';$('read'+j).replaceChildren();prepare('road'+j);continue
  }
  $('status'+j).textContent=time(f)+'　'+fmt(r[0],1)+' m　'+fmt(r[2],1)+' km/h　'+mode(r);
  const fields=[['估算净空',r[4],2,'m']];
  if(turn)fields.push(['目标车道',r[8],0,''],['横向位置',lane(r),2,'']);
  if(queue)fields.push(['制动指令',Math.max(0,-r[3]),3,''],['加加速度',r[7],2,'m/s³']);
  if(flow)fields.push(['前车净距',r[7],1,'m'],['目标车道',r[8],0,'']);
  $('read'+j).innerHTML=fields.map(([name,v,n,u])=>'<div><small>'+name+'</small><b>'+(v==null?'—':(name==='目标车道'?'L':'')+fmt(v,n)+' '+u)+'</b></div>').join('');
  road(j,r)
 }
 for(const b of document.querySelectorAll('button[data-frame]'))b.classList.toggle('selected',Number(b.dataset.side)===base&&Number(b.dataset.frame)===idx);
 details();plot()
}
function stop(){playing=false;token++;$('play').textContent='▶ 播放'}
function jump(j,f,reset=false){
 stop();base=j;idx=Math.min(Math.max(f,0),pair[base].frames.length-1);focus=at(pair[j],idx);
 if(reset){scope=false;windowAt()}
 paint()
}
function reveal(){
 const box=$('player').getBoundingClientRect();
 if(box.top<0||box.bottom>window.innerHeight)$('player').scrollIntoView({block:'start'})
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


function buildSegments(){
 $('sections').hidden=!flow;
 $('segments').replaceChildren();
 if(!flow)return;
 pair.sections=[];
 for(let i=1;i<pair[0].points.length&&i<pair[1].points.length;i++){
  const [a,b]=pair.map(t=>t.points[i]);
  if(Math.abs(a[0]-b[0])>.05)continue;
  const from=pair[0].points[i-1][0],to=a[0],start=pair[0].points[i-1][1];
  const values=pair.map(t=>t.points[i][1]-t.points[i-1][1]);
  const follow=pair.map(t=>t.frames.slice(t.points[i-1][1],t.points[i][1]).filter(r=>mode(r)==='跟车').length);
  const secs=(values[1]-values[0])/10;
  const label=x=>x%1000?fmt(x/1000,2):x/1000;
  const name=label(from)+'–'+label(to)+' km';
  const button=document.createElement('button');
  button.innerHTML=name+'<strong>'+signed(secs)+' s</strong>';
  button.dataset.sign=Math.sign(secs);
  button.onclick=()=>{jump(0,start,true);low=from;high=to;$('seek').min=start;$('seek').max=Math.min(a[1],pair[0].frames.length-1);paint();reveal()};
  $('segments').append(button);pair.sections.push({button,name,from,to,values,follow})
 }
}
function refreshSegments(){
 let current=null;
 for(const seg of pair.sections){
  const chosen=seg.from<=focus&&(focus<seg.to||seg===pair.sections.at(-1));
  if(chosen)current=seg;
  seg.button.classList.toggle('active',chosen);
 }
 const s=current;
 $('segmentRead').innerHTML=s?s.name+'　'+s.values.map((v,j)=>'<b class="'+colors[j]+'">'+arms[j]+' '+time(v)+'（跟车 '+time(s.follow[j])+'）</b>').join('　')+'　'+
 (s.values[0]===s.values[1]?'两版等时':'N 版'+(s.values[1]>s.values[0]?'多用 ':'节省 ')+time(Math.abs(s.values[0]-s.values[1]))):'无共同区间';
}
let brakeField=7;
function selectBrakeField(){
 if(!queue)return;
 brakeField=$('variable').value==='decel'?8:7;
 axes=[0,1].map(limits);
 $('graphTitle').innerHTML='上图 · 制动指令　下图 · '+(brakeField===7?'制动加加速度 (m/s³)':'制动减速度 (m/s²)')
}
const rapid=w=>w[4]&&w[1]-w[0]<150;
function buttonFor(side,frame,label){
 const b=document.createElement('button');
 b.dataset.side=side;b.textContent=label;
 if(frame==null)b.disabled=true;
 else{
  b.dataset.frame=frame;
  b.onclick=()=>{jump(side,frame,true);reveal()}
 }
 return b
}
function showIntervals(){
 $('timing').hidden=!turn;
 if(!turn)return;
 pair.forEach((t,j)=>{
  const target=$('intervals'+j),fast=t.waits.filter(rapid);
  target.innerHTML='<b class="'+colors[j]+'">'+arms[j]+'　'+fast.length+' 次快速返回</b>';
  const set=document.createElement('div');set.className='waitset';target.append(set);
  if(!t.waits.length){set.textContent='无连续变道';return}
  for(const w of t.waits){
   const [from,to,a,b,back,kind]=w;
   const tag=rapid(w)?'快速返回':back?'返回':'继续';
   const text=tag+' L'+a+'→L'+b+' · '+time(to-from)+(kind==='abort'?' · 已撤销':'');
   const button=buttonFor(j,to,text);
   button.title='上次完成 '+time(from)+'，当前发起 '+time(to);
   if(rapid(w))button.classList.add('risk');
   set.append(button)
  }
 })
}
function showBins(){
 $('distribution').hidden=!queue;
 if(!queue)return;
 const attr=$('variable').value,edges=pair[0].edges;
 $('stats').innerHTML=pair.map((t,j)=>{
  const d=t[attr];
  return '<div class="'+colors[j]+'">'+arms[j]+' · '+t.brakeCount+' 帧<span>均值 '+fmt(d.mean,3)+'</span><span>95 分位 '+fmt(d.p95,2)+'</span><span>峰值 '+fmt(d.peak,2)+'</span></div>'
 }).join('');
 const bars=$('bars');bars.replaceChildren();
 for(let i=0;i<=edges.length;i++){
  const name=document.createElement('b');
  name.textContent=i===0?'0–'+edges[0]:i===edges.length?'≥ '+edges.at(-1):edges[i-1]+'–'+edges[i];
  bars.append(name);
  pair.forEach((t,j)=>{
   const [count,f]=t[attr].cells[i],pct=t.brakeCount?100*count/t.brakeCount:0;
   const b=buttonFor(j,f,'');b.className=colors[j];
   b.innerHTML='<i style="width:'+fmt(pct,3)+'%"></i><span class="label">'+arms[j]+'</span><em>'+count+' 帧</em><strong>'+fmt(pct,1)+'%</strong>';
   b.title=f==null?'无样本':'组内峰值在 '+time(f);
   bars.append(b)
  })
 }
}
$('variable').onchange=()=>{selectBrakeField();showBins();paint()};
function setCase(k){
 key=k;pair=D[k];queue=k==='96001';flow=!!split();turn=!queue&&!flow;
 align();if(queue){$('variable').value='brake';selectBrakeField()}else axes=[0,1].map(limits);
 buildSegments();showIntervals();showBins();
 for(const b of document.querySelectorAll('nav button')){
  b.classList.toggle('active',b.dataset.key===k);b.setAttribute('aria-pressed',b.dataset.key===k)
 }
 $('title').textContent=config[k][1];
 const delta=pair[1].duration-pair[0].duration;
 $('desc').textContent=(queue?'按仿真时间对齐':'按道路里程对齐')+' · '+(Math.abs(delta)<.05?'两版全程用时相同':'N 版全程用时'+(delta>0?'增加 ':'减少 ')+fmt(Math.abs(delta),1)+' 秒');
 $('badge').textContent='右侧为前方';
 const defs=turn?[['快速返回','quick',0,'次'],['最短返回间隔','shortest',1,'s'],['完成变道','completions',0,'次'],['撤销变道','aborts',0,'次']]:
 queue?[['制动加加速度均值','jerkMean',3,'m/s³'],['制动加加速度峰值','jerk',2,'m/s³'],['制动样本','brakeCount',0,'帧'],['全程用时','duration',1,'s']]:
 [[split()/1000+' km 后用时','later',1,'s'],['累计跟车','followTime',1,'s'],['最小估算净空','gap',2,'m'],['全程用时','duration',1,'s']];
 $('metrics').innerHTML=defs.map(([name,z,n,u])=>{
  const v=t=>fmt(t[z],n);
  return '<div class="metric"><small>'+name+(u?' · '+u:'')+'</small><div><strong class="i">'+v(pair[0])+'</strong><span class="vs">→</span><strong class="j">'+v(pair[1])+'</strong></div></div>'
 }).join('');
 if(!queue)$('graphTitle').innerHTML=turn?'上图 · 目标车道　下图 · 自车横向位置':'上图 · 车速 (km/h)　<span style="color:#a55121">下图 · 累计时差 N − M (s)</span>';
 $('rate').value=flow?'12':turn?'1':'0.5';
 $('note').textContent='两版使用相同的初始交通条件，自车动作会改变周车响应。右侧为前方，弯道沿中心线展开。估算净空取横向差小于 2.2 米的前后车辆中，中心直线距离减 5 米的最小值。'+(turn?
 '完成变道后不足 15 秒即发起回到原车道的尝试记为快速返回，含后续撤销。橙色区间从上次完成起算。最短返回间隔包含所有反向发起，未发生返回时以横线标记。横向位置以车道中心为刻度。':
 queue?'制动指令为负踏板的绝对值。制动样本取本帧或前一帧踏板低于 −0.04 的时刻，排除首尾帧。加加速度为速度的二阶差分绝对值。减速度用本帧到下一帧的速度下降量除以 0.1 秒，速度上升时记 0。95 分位为由小到大排列第 ⌈0.95 × 样本数⌉ 个值。':
 '浅绿区域从 '+split()/1000+' 公里开始。时差以两版首次到达指定里程的帧号相减，每帧 0.1 秒。最后一段计入终点帧。累计跟车按各自标为跟车状态的总帧数计算。前车净距取前方 60 米内且横向差小于 2.2 米的最近车辆与自车的里程差减 5 米。')+' 仅供仿真复核。';
 for(let j=0;j<2;j++){
  const t=pair[j],a=$('actions'+j);
  a.innerHTML='<b class="'+colors[j]+'">'+arms[j]+'</b>';
  function add(f,s,alert=false,field=null){
   if(f==null||f>=t.frames.length)return;
   const b=document.createElement('button');b.textContent=s+' · '+label(t,f);if(alert)b.className='risk';
   b.dataset.side=j;b.dataset.frame=f;b.onclick=()=>{
    if(field){$('variable').value=field;selectBrakeField();showBins()}
    jump(j,f,true);reveal()
   };a.append(b)
  }
  if(turn||flow){
   if(turn){
    for(const [from,to,l,d] of t.waits.filter(rapid)){
     add(from,'上次完成 L'+d+'→L'+l);add(to,'快速返回 L'+l+'→L'+d+' · 间隔 '+time(to-from),true)
    }
    if(!t.quick)a.append('未出现快速返回');
   }
   for(const [begin,end,l,d,outcome] of t.turns){
    const path=' L'+l+'→L'+d;
    if(outcome==='abort'){
      if(!turn||!t.waits.some(w=>rapid(w)&&w[1]===begin))add(begin,'发起'+path);
      add(end,'撤销 (+'+time(end-begin)+')',true)
    }else if(outcome==='complete'){
     if(!turn||!t.waits.some(w=>rapid(w)&&w[0]===end))add(end,'完成'+path)
    }
    else add(begin,'发起'+path)
   }
  }
  if(queue){
   add(t.peak,'制动加加速度峰值',true,'brake');
   for(const [i,entry] of t.halts.entries())add(entry[0],'第 '+(i+1)+' 次停稳');
   add(t.decel.cells.filter(c=>c[0]).at(-1)?.[1],'减速度峰值',false,'decel');
  }
  if(flow){
   for(const [start,len]of t.follows)add(start,'连续跟车 '+time(len));
   add(t.split,'分段点');
   add(t.frames.length-1,'终点')
  }
  add(t.closest,'最小净空')
 }
 const t=pair[0],wait=t.waits.find(rapid);
 const start=turn?wait?.[0]:queue?t.peak:t.split;
 jump(0,start??t.peak,true);
 if(flow){scope=true;windowAt();paint()}
}
for(const k of ['93004','96003','91000','96001','90001']){
 if(!D[k])continue;
 const tab=document.createElement('button');
 tab.innerHTML=k+' <span>'+config[k][0]+'</span>';
 tab.dataset.key=k;tab.onclick=()=>setCase(k);
 $('tabs').append(tab)
}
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
 ['独立盲测 · 长路',r=>r[0].startsWith('98')],['独立盲测 · 强切入',r=>r[0].startsWith('99')],
 ['已知回归 · 长路',r=>!r[10]&&!r[0].startsWith('98')],['已知回归 · 强切入',r=>r[10]&&!r[0].startsWith('99')]]){
 const rows=runs.filter(filter);if(!rows.length)continue;
 const table=document.createElement('table');
 const paired=rows.every(row=>row[9]!=null),long=!rows[0][10],failed=rows.some(row=>!row[1]);
 const reasons={clean:'碰撞或异常',traffic:'周车状态',route:'到达终点',tracking:'跟踪',gap:'净空',settled:'稳定保持',comfort:'控制平顺性',navigation:'导航',passing:'超车',density:'周车密度',sustained_density:'持续密度',middle_move:'中段换道',final_move:'后段换道',distinct_drivers:'多车参与',interaction:'交互',clearance_2m:'净空 2 米',close_entry:'近距离切入',launch:'起步',brake:'制动',cycles:'跟停次数',retention:'停稳',continuity:'连续性',cutins:'切入',contest:'争道',within_pavement:'道路边界'};

 const head=['场景',...(paired?['M 结果','M 用时 s']:[]),'N 结果','N 用时 s',...(paired?['用时差 s']:[]),'N 行驶 km','N 最小净空 m',...(paired?['M 制动加加速度均值 m/s³']:[]),'N 制动加加速度均值 m/s³','N 制动加加速度峰值 m/s³',...(long?['N 完成 / 撤销']:[]),...(failed?['N 未通过项']:[])];
 const status=ok=>'<td class="'+(ok?'':'warn')+'">'+(ok?'通过':'未通过')+'</td>';
 const body=rows.map(([k,ok,dist,n,gap,jerk,mean,c,a,old,short,failures])=>{
  const row=D[k]?'<button data-focus="'+k+'">'+k+'</button>':k;
  const values=[fmt(n/10,1),...(paired?[signed((n-old[1])/10)]:[]),fmt(dist/1000,3),fmt(gap),...(paired?[fmt(old[2],3)]:[]),fmt(mean,3),fmt(jerk),...(long?[c+' / '+a]:[]),...(failed?[failures.map(k=>reasons[k]||k).join('、')||'—']:[])];
  return '<tr><td>'+row+'</td>'+(paired?status(old[0])+'<td>'+fmt(old[1]/10,1)+'</td>':'')+status(ok)+values.map(v=>'<td>'+v+'</td>').join('')+'</tr>'
 }).join('');
 const passed=rows.filter(r=>r[1]).length;
 const prior=paired?'M 通过 '+rows.filter(r=>r[9][0]).length+' / '+rows.length+'　':'';
 table.innerHTML='<caption>'+name+'　'+prior+'N 通过 '+passed+' / '+rows.length+'</caption><thead><tr>'+head.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody>';
 $('batch').append(table);
}
for(const b of document.querySelectorAll('[data-focus]'))b.onclick=()=>{setCase(b.dataset.focus);window.scrollTo(0,0)};
window.onresize=paint;setCase('93004');
</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.root, args.output)
