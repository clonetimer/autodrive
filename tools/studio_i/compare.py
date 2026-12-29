"""Self-contained road-station comparison on measured traces."""

import gzip
import json
import sys
from pathlib import Path


def build(root, out):
    pairs = {}
    for key, group in [("85002", "navigation_trial"), ("84010", "blind")]:
        samples = []
        params = None
        for folder in (root / "round_h23" / group, root / "round_i23"):
            with gzip.open(folder / (key + ".json.gz")) as f:
                d = json.load(f)
            deadline = d["route"]["goal_s"]
            rows = d["rows"]
            if samples:
                assert params == d["params"]
            params = d["params"]
            points = [
                [
                    round(r[0] - deadline, 2),
                    round(1 - r[3] / 3.5, 3),
                    round(r[1] * 3.6, 1),
                ]
                for r in rows
                if r[0] > deadline - 1350
            ]
            samples.append(
                {
                    "points": points,
                    "margin": d["metrics"]["margin_m"],
                    "events": [
                        [round(rows[i][0] - deadline), kind, b + 1]
                        for i, kind, a, b, *_ in d["events"]
                        if rows[i][0] > deadline - 1350
                        and kind in ["abort", "complete", "start"]
                    ],
                }
            )
        pairs[key] = {
            "target": params["goal_lane"] + 1,
            "end": round(d["route"]["finish"] - deadline),
            "samples": samples,
        }
    out.write_text(
        HTML.replace("__DATA__", json.dumps(pairs, separators=(",", ":"))),
        encoding="utf-8",
    )


HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>AutoDrive · 导航并线对照</title>
<style>
*{box-sizing:border-box}body{background:#f3f6f8;color:#183348;font:16px/1.6 system-ui;margin:auto;max-width:1040px;padding:4vw 16px}header{display:flex;gap:8px;align-items:center;flex-wrap:wrap}b{color:#00756a;margin-right:auto}button{border:1px solid #c3d2da;border-radius:9px;padding:9px 16px;color:inherit;background:white;cursor:pointer}button.on{color:white;background:#006f64}h1{font-size:clamp(23px,4vw,32px);margin:20px 0 6px}p{color:#526a7a;margin:6px 0 15px}section{background:white;border:1px solid #dce6eb;border-radius:17px;padding:2.5vw;margin-bottom:16px}article{display:flex;justify-content:space-between;flex-wrap:wrap;font-weight:650;font-size:17px}canvas{display:block;width:100%;height:165px}input{accent-color:#00756a;width:100%;margin:12px 0}small{color:#547083}#pos{font-variant-numeric:tabular-nums;text-align:center;font-weight:600}footer{font-size:14px;color:#526a7a}#events{font-size:14px;line-height:2.1}#events button{font:inherit;line-height:1.6;margin:3px;padding:3px 7px}
</style>
<header><b>AutoDrive Studio　/　R2.3-I</b><button id="a" class="on">85002</button><button id="b">84010</button></header>
<h1 id="title"></h1><p>按道路里程对齐两次闭环记录。虚线表示导航截止点，浅绿色区域是目标车道。</p>
<section><article id="h"></article><canvas id="c0"></canvas><article id="i"></article><canvas id="c1"></canvas>
<div id="pos"></div><input aria-label="相对导航截止点的里程" id="bar" type="range" min="-1350" value="-300" step="1">
<small>拖动滑块比较同一里程的速度和横向位置。导航余量按截止里程减去最后一次完成进入目标车道的里程计算。</small></section>
<section><strong>变道事件　</strong><small>点击事件定位，括号中为相对截止点的米数。</small><div id="events"></div></section>
<footer>数据来自本地 MetaDrive 仿真，横向坐标按实际车道宽度 3.5 米换算。85002 对照 H 导航补充候选，84010 对照 H 原始盲测。两个案例均已用于开发。</footer>
<script>
const data=__DATA__,el=id=>document.getElementById(id),bar=el('bar');let k;
function draw(){let d=data[k],s=+bar.value;el('pos').textContent=s<0?'距截止点 '+(-s)+' 米':s?'已过截止点 '+s+' 米':'导航截止点';
d.samples.forEach(({points,margin},j)=>{
let c=el('c'+j),w=c.clientWidth;c.width=w*2;c.height=330;let g=c.getContext('2d');g.scale(2,2);
let x=t=>31+(t+1350)/(1350+d.end)*(w-43),y=l=>34+45*(l-1),color=j?'#007a70':'#586ca7';
let p=points.reduce((a,b)=>Math.abs(b[0]-s)<Math.abs(a[0]-s)?b:a);
let m=margin==null?'未完成':(margin>=0?'提前 ':'逾期 ')+Math.abs(margin).toFixed(1)+' m';
el(j?'i':'h').innerHTML='<span style="color:'+color+'">'+(j?'I':k==='85002'?'H 补充候选':'H')+'　'+m+'</span><span>'+p[2].toFixed(1)+' km/h · L'+p[1].toFixed(2)+'</span>';
g.font='13px system-ui';for(let l=1;l<=3;l++){g.fillStyle=l===d.target?'#e0f5ef':'#f1f5f9';g.fillRect(31,y(l)-21,w-43,42);g.fillStyle='#526678';g.fillText('L'+l,4,y(l)+4)}
g.strokeStyle='#b35c29';g.setLineDash([4,3]);g.beginPath();g.moveTo(x(0),10);g.lineTo(x(0),146);g.stroke();g.setLineDash([]);
g.strokeStyle=color;g.lineWidth=3;g.beginPath();points.forEach(r=>g.lineTo(x(r[0]),y(r[1])));g.stroke();
g.lineWidth=1;g.strokeStyle='#192f44';g.beginPath();g.moveTo(x(s),8);g.lineTo(x(s),147);g.stroke();g.fillStyle=color;g.beginPath();g.arc(x(p[0]),y(p[1]),5,0,7);g.fill();
for(let t of [-1200,-800,-400,0])g.fillText(t+' m',x(t)-17,162)
})}
function load(key){k=key;let d=data[k];el('a').className=k==='85002'?'on':'';el('b').className=k==='84010'?'on':'';el('title').textContent=k+'　进入 L'+d.target+' 的最后 1.35 公里';bar.max=d.end;bar.value=-300;let e=el('events');e.replaceChildren();d.samples.forEach(({events},i)=>{let row=document.createElement('div');row.textContent=i?'I　':'H　';events.forEach(([s,t,l])=>{let b=document.createElement('button');b.textContent=({abort:'撤销',complete:'完成',start:'发起'})[t]+' L'+l+' ('+s+')';b.onclick=()=>{bar.value=s;draw()};row.append(b)});e.append(row)});draw()}
el('a').onclick=()=>load('85002');el('b').onclick=()=>load('84010');bar.oninput=draw;window.onresize=draw;load('85002')
</script></html>"""

if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
