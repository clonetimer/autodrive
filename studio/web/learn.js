"use strict";
(async () => {
  const $ = id => document.getElementById(id);
  const text = (id,value) => { $(id).textContent=value; };
  const pad = n => String(n).padStart(2,"0");
  const time = n => Math.floor(n/600)+":"+pad(Math.floor(n/10)%60)+"."+n%10;
  const fmt = (n, digits=1) => Number.isFinite(n) ? n.toFixed(digits).replace(/^-0(\.0+)?$/,"0$1") : "—";
  const num = Number.isFinite;
  const names = {mixed:"复合交互",queue:"拥堵启停",weave:"连续切入",contest:"双侧抢道",panic:"前车急停",navigate:"导航选道"};
  const phases = {hold:"停车保持",follow:"跟随前车",launch:"起步",cruise:"自主巡航",brake:"主动制动",nav:"导航变道",cutin:"应对切入",abort:"撤销变道",gap:"寻找间隙",lane:"调整车道",clear:"自主巡航",yield:"减速让行",prepare:"准备变道",change:"正在变道",stop:"停车",curve:"弯道行驶",merge:"汇入车流",recover:"回稳",wait:"等待时机"};
  const release = "https://github.com/clonetimer/autodrive/releases/tag/studio-r2.3-r-preview.2";
  const source = "https://github.com/clonetimer/autodrive/blob/studio-r2.3-r-preview.2/studio/driving/";
  const chapters = [
    ["找到制动那一帧","先用回放找出主动制动的时刻，再到 Studio 跑自己的第一次仿真。","mixed",0],
    ["跟停之后，何时起步？","看完整个停车过程，分清停车指令、车辆真正停稳和重新加速。","queue",65],
    ["提前看见切入","对齐切入风险事件与车道归属变化的时刻，量出这次提示的提前量。","weave",26],
    ["判断变道是否完成","把规划器的目标和车辆的位置分开看，跟踪从发起到回稳的全过程。","navigate",12],
    ["比较 P 和 R 的表现","控制场景、路线长度和种子，再从实际结果判断版本间有哪些差异。"],
    ["读懂一帧数据","找到最近的前车，用相对距离和速度差估算两车按当前速度接近需要多久。","mixed",109],
    ["写一条风险提示","先比较两种阈值，再试着写一行判断条件，用两段回放验证它。","mixed",109],
    ["改一次巡航规划","先回看两次独立仿真。想亲自改巡航目标时，用 Python 实验包重新跑一组。"],
    ["独立验收一段行程","用一段新回放写出有证据的结论。也可以导入自己从 Studio 导出的一到两份 JSON。","contest",0]
  ];
  const groups=["上手与观察","决策与数据","编程与验证"];
  const mobile=matchMedia("(max-width:1050px)");
  const storeKey="AutoDriveCourse-23R.v1";
  const done=new Set();
  let chapter=0, data, extra=[], filenames=[], trace, at=0, playing=false, stamp=0, cursor=0, animation=0;
  let onSeek=null, marks=new Map(), reportMemo="", available=true;
  const integrated=location.protocol==="http:" && ["localhost","127.0.0.1"].includes(location.hostname) && location.pathname==="/learn";
  const code={}, notes=chapters.map(()=>"");
  const format="AutoDrive-Course/2";
  const isChapter=i=>Number.isInteger(i)&&i>=0&&i<chapters.length;
  const snapshot=()=>({format,chapter,done:[...done],notes,draft:code.draft??null,reportMemo});
  function saveProgress(){
    if(available){
      try{localStorage.setItem(storeKey,JSON.stringify(snapshot()));}
      catch{available=false;}
    }
    $("storage").hidden=available;
    if(!available)text("storage","自动保存已暂停，请在学习记录里备份。");
  }
  function validBackup(s){
    const short=(v,n)=>typeof v==="string"&&v.length<=n;
    return s?.format===format && isChapter(s.chapter) && Array.isArray(s.done) &&
      s.done.length<=9 && s.done.every(isChapter) && Array.isArray(s.notes) &&
      s.notes.length===chapters.length && s.notes.every(v=>short(v,800)) &&
      (s.draft===null||short(s.draft,500)) && short(s.reportMemo,4000);
  }
  function merge(s){
    s.done.forEach(i=>done.add(i));
    if(!s.format)return; // Original course saved chapter and completion only.
    s.notes.forEach((v,i)=>{if(!notes[i])notes[i]=v;});
    if(s.draft!==null)code.draft??=s.draft;
    reportMemo ||= s.reportMemo;
  }
  try{
    const raw=localStorage.getItem(storeKey);
    if(raw!==null){
      const s=JSON.parse(raw);
      if(validBackup(s)||(isChapter(s?.chapter)&&!s.format&&Array.isArray(s.done)&&s.done.every(isChapter))){
        chapter=s.chapter;merge(s);
      }else available=false;
    }
  }catch{available=false;}

  function download(name,content,type="application/json"){
    const url=URL.createObjectURL(new Blob([content],{type}));
    const a=document.createElement("a");
    a.download=name; a.href=url; document.body.append(a); a.click(); a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  const binary = b64 => Uint8Array.from(atob(b64),c=>c.charCodeAt(0));
  function node(tag,label,cls=""){
    const n=document.createElement(tag);n.textContent=label;n.className=cls;return n;
  }
  function button(label,fn,cls="outline"){
    const b=node("button",label,cls); b.onclick=fn;return b;
  }
  function table(container,rows){
    const t=document.createElement("table");
    for(const [k,values] of rows.entries()){
      const row=t.insertRow();
      for(const value of values) row.append(node(k?"td":"th",value));
    }
    container.append(t);
  }
  // A review opened from Studio lives in a second tab on the same origin.
  window.addEventListener("storage",e=>{
    if(e.key!==storeKey||!e.newValue)return;
    let s;
    try{s=JSON.parse(e.newValue);}catch{return;}
    if(!validBackup(s))return;
    done.clear();s.done.forEach(i=>done.add(i));
    s.notes.forEach((v,i)=>{
      if($("journal")&&Number($("noteLesson").value)===i)return;
      notes[i]=v;
    });
    if(!$("rule-draft"))code.draft=s.draft??undefined;
    reportMemo=s.reportMemo;
    progress(false);
  });
  function progress(persist=true){
    text("amount",done.size+" / "+chapters.length);
    $("progress").value=done.size;
    $("toc").querySelectorAll("button").forEach((b,i)=>{
      if(i===chapter)b.setAttribute("aria-current","step");else b.removeAttribute("aria-current");
      b.classList.toggle("done",done.has(i));
      b.firstChild.textContent=done.has(i)?"✓":pad(i+1);
    });
    if(persist)saveProgress();
    text("next",chapter===8?(done.size===9?"导出学习记录":"继续未完成课程"):"下一课 →");
  }
  function feedback(ok,msg){
    const box=$("response");
    box.hidden=false;
    box.className=ok?"ok":"";
    box.replaceChildren(node("strong",ok?"本课练习通过":"再试一次"),document.createTextNode(msg));
    if(ok){done.add(chapter);progress();}
  }
  // Keep the detailed walkthrough out of the task area, including on small screens.
  const guideBody=document.createElement("div");
  function prompt(title,html){
    guideBody.innerHTML="<h3>"+title+"</h3>"+html;
  }
  function more(title,html){
    const d=document.createElement("details");d.innerHTML="<summary>"+title+"</summary>"+html;
    guideBody.append(d);
  }
  $("taskHelp").onclick=()=>{
    const root=modal("本课说明 · "+chapters[chapter][0]);
    root.append(node("p",chapters[chapter][1]),...guideBody.cloneNode(true).childNodes);
    if(chapter===0){
      const row=node("div","","row");
      row.append(button("练习仿真设置",()=>guide(0),"solid"),button("Windows 实跑指南",()=>guide(2)));
      root.append(row);
    }
  };
  function choice(question,options,correct,explanation){
    const sets=node("div","","choices");
    options.forEach(([label,why],i)=>{
      const b=button("",()=>{
        for (const other of sets.children) other.className="choice";
        b.classList.add(i===correct?"yes":"no");
        feedback(i===correct,i===correct?explanation:why);
      },"choice");
      b.append(node("span","ABC"[i]),document.createTextNode(label));sets.append(b);
    });
    $("lesson").append(node("h3",question),sets);
  }
  function numberCheck(question,unit,answer,epsilon,explanation,hint){
    const form=node("form","","row");
    const n=document.createElement("input");n.type="number";n.step="any";n.required=true;
    n.placeholder="填入数值";n.setAttribute("aria-label",question);
    form.append(n,node("span",unit),node("button","检查","solid"));
    form.onsubmit=e=>{
      e.preventDefault();
      const ok=Math.abs(n.valueAsNumber-answer)<=epsilon;
      feedback(ok,ok?explanation:hint);
    };
    $("lesson").append(node("h3",question),form);
  }
  function modal(title,body="",wide=false){
    hideTip();pause();text("modal-title",title);$("modal-body").innerHTML=body;
    $("dialog").classList.toggle("wide",wide);
    if(!$("dialog").open)$("dialog").showModal();
    $("dialog").scrollTop=0;
    return $("modal-body");
  }
  $("close").onclick=()=>$("dialog").close();
  $("dialog").onclick=e=>{
    if(e.target!==$("dialog"))return;
    const box=e.target.getBoundingClientRect();
    if(e.clientX<box.left||e.clientX>box.right||e.clientY<box.top||e.clientY>box.bottom)e.target.close();
  };
  // Explain compact controls on focus as well as pointer hover. Taps open the action directly.
  const tip=$("tooltip");
  let tipTarget=null;
  function hideTip(){
    tip.hidden=true;
    if(tipTarget)tipTarget.title=tipTarget.getAttribute("aria-label");
    tipTarget=null;
  }
  function showTip(b){
    if($("dialog").open)return;
    hideTip();
    if(b.querySelector("span")?.offsetWidth)return;
    tipTarget=b;
    b.removeAttribute("title");
    const r=b.getBoundingClientRect();
    tip.textContent=b.getAttribute("aria-label");tip.hidden=false;
    tip.style.left=Math.max(6,Math.min(innerWidth-tip.offsetWidth-6,r.x+(r.width-tip.offsetWidth)/2))+"px";
    tip.style.top=(r.bottom+tip.offsetHeight+7<innerHeight?r.bottom+6:r.top-tip.offsetHeight-6)+"px";
  }
  for(const b of document.querySelectorAll("main .icon-btn,header [aria-label],#inquiry")){
    if(b.tagName!=="BUTTON")continue;
    b.addEventListener("pointerenter",e=>{if(e.pointerType==="mouse")showTip(b);});
    b.addEventListener("focus",()=>{if(b.matches(":focus-visible"))showTip(b);});
    for(const name of ["pointerleave","blur","click"])b.addEventListener(name,hideTip);
  }
  addEventListener("scroll",hideTip,true);
  addEventListener("resize",hideTip);
  addEventListener("keydown",e=>{if(e.key==="Escape")hideTip();});

  $("dialog").addEventListener("close",()=>{if(!$("dialog").open)$("modal-body").replaceChildren();});
  function guide(page){
    const root=modal("快速上手");
    window.courseGuide({root,names,release,integrated,page,jump:dest=>{
      $("dialog").close();
      if(dest==="import")$("import").click();else open(dest);
    }});
  }
  $("startGuide").onclick=()=>guide(0);
  $("inquiry").onclick=()=>{
    const root=modal("原理推演 · 第 "+pad(chapter+1)+" 课","",true);
    window.renderInquiry(root,chapter,data,nearest);
  };
  function coding(){
    const root=modal("动手写代码 · 风险提示","",true);
    window.renderCodeLab(root,data,code,saveProgress,download,nearest);
  }
  function assist(solution){
    const title=solution?"参考解法":"提示";
    const root=modal(title+" · 第 "+pad(chapter+1)+" 课");
    root.append(node("h3",chapters[chapter][0]),node("p",window.courseAssist(chapter,solution)));
    if(!solution)root.append(button("再看参考解法",()=>assist(true)));
    else root.append(node("p","查看解法不会改变成绩，回到本课亲自试一遍。","small"));
    $("close").focus();
  }
  $("hint").onclick=()=>assist(false);
  $("solve").onclick=()=>assist(true);
  $("note").onclick=()=>$("records").click();
  $("help").onclick=()=>modal("回放指标词典",`
    <h3>俯视图怎么读</h3><p>为便于观察相对位置，沿道路里程展开弯道，车头朝右。横坐标对应相对纵向距离。L1 到 L3 从左侧车道起编号，图中从上到下排列。绿色带为目标车道，薄荷色为自车，琥珀色为周车。仅显示视野内车辆。</p>
    <h3>速度、踏板与转向</h3><p>每秒记录 10 帧，帧号从 0 开始。图上速度为 km/h，文件中的 v 与 goal_v 为 m/s。踏板正值对应油门、负值对应制动，仪表显示绝对值。踏板和转向都是归一化指令。</p>
    <h3>两种净空</h3><p>当前前车净空从横向相差小于 2.2 米的前车中，选择纵向最近的一辆，用里程差减 5 米估算。行程最小净空还包含后车，使用仿真平面距离减 5 米。横线表示此帧缺少符合条件的目标。</p>
    <h3>事件与评价</h3><p>事件记录状态切换。周车“趋向”来自意图估计，“进入”来自车道归属变化。“任务通过”代表满足该次仿真的检查项，不能推断真实道路安全性。</p>`);

  function nearest(f){
    let item;
    f.cars.forEach(([ds,d,v],k)=>{
      if(ds<=0||Math.abs(d-f.d)>=2.2||item&&ds>=item.ds)return;
      const gap=ds-5,closing=f.v-v;
      item={ds,gap,closing,n:k+1,seconds:gap<=0?0:closing>0?gap/closing:Infinity};
    });
    return item;
  }
  function hits(record,threshold){
    const found=[];
    for(const f of record.frames) if(nearest(f)?.seconds<=threshold)found.push(f.i);
    return found;
  }
  function canvas(id){
    const el=$(id),w=el.clientWidth,h=el.clientHeight,k=Math.min(2,window.devicePixelRatio||1);
    if(el.width!==Math.round(w*k)||el.height!==Math.round(h*k)){el.width=Math.round(w*k);el.height=Math.round(h*k);}
    const ctx=el.getContext("2d");ctx.setTransform(k,0,0,k,0,0);ctx.clearRect(0,0,w,h);
    return {ctx,w,h};
  }
  function paintRoad(f){
    const {ctx:c,w,h}=canvas("road");
    if(!w||!h)return;
    const gutter=w<480?26:33, span=w<480?64:70;
    const unit=Math.min((w-gutter)/span,(h-76)/11.7);
    if(unit<=0)return;
    const x0=gutter+(w-gutter)*(span===64 ? .34 : .37);
    const y=d=>h*.51-(d+3.5)*unit;
    const top=y(1.75),bottom=y(-8.75);
    const fill=(x,y,width,height,color)=>{c.fillStyle=color;c.fillRect(x,y,width,height);};
    function rect(x,y,width,height,radius,color){
      c.beginPath();c.roundRect(x,y,width,height,radius);c.fillStyle=color;c.fill();
    }
    // All coordinates use the same metre scale. The left margin is reserved for lane IDs.
    c.save();
    const bg=c.createLinearGradient(0,0,0,h);
    bg.addColorStop(0,"#10263b");bg.addColorStop(.5,"#183a50");bg.addColorStop(1,"#10283b");
    fill(0,0,w,h,bg);
    for(let i=16;i<w;i+=32)fill(i,0,1,h,"#accde20c");
    for(let i=h/2;i>0;i-=32)for(const p of [i,h-i])fill(0,p,w,1,"#accde20c");
    fill(0,top-unit*.43,w,11.36*unit,"#516478");
    fill(0,top,w,bottom-top,"#2a4054");
    fill(0,y(1.75-f.target*3.5),w,3.5*unit,"#1a5c62");
    for(let i=0;i<=3;i++){
      const edge=i===0||i===3,py=y(1.75-i*3.5);
      c.strokeStyle=edge?"#bad0dc":"#d2e1eda8";c.lineWidth=edge?1.15:1.35;
      c.setLineDash(edge?[]:[unit*2.6,unit*2.4]);c.lineDashOffset=f.s*unit;
      c.beginPath();c.moveTo(0,py);c.lineTo(w,py);c.stroke();
    }
    c.setLineDash([]);
    const cars=[];
    f.cars.forEach(([ds,d],k)=>{
      const x=x0+ds*unit;
      if(x>=gutter-2.4*unit&&x<=w+2.4*unit)cars.push([x,y(d),k+1]);
    });
    cars.push([x0,y(f.d),0]);
    c.save();c.beginPath();c.rect(gutter,0,w-gutter,h);c.clip();
    for(const [x,py,id] of cars){
      const tint=id?"#ffb555":"#47edbd", shine=id?"#ffda92":"#a3ffe5";
      c.save();c.translate(x,py);c.scale(unit,unit);
      c.shadowColor=id?"#0415279c":"#43ffcc9c";c.shadowBlur=id?4:12;c.shadowOffsetY=id?2:0;
      rect(-2.31,-.94,4.62,1.88,.44,tint);
      c.shadowBlur=0;c.shadowOffsetY=0;
      rect(-1.8,-.90,3.62,.09,.04,shine);
      rect(-1.8,.80,3.62,.10,.04,"#0003");
      rect(-1.79,-.76,3.12,1.52,.35,"#112738");
      rect(-1.22,-.62,1.78,1.24,.22,shine);
      rect(-1.12,-.53,1.59,1.08,.18,tint);
      if(unit>6){
        rect(.78,-.55,.31,1.1,.13,"#38546a");
        for(const side of [-1,1])rect(.68,side*.98-.08,.24,.16,.07,tint);
      }
      for(const side of [-1,1]){
        rect(2.02,side*.53-.18,.18,.36,.07,"#fff");
        rect(-2.26,side*.53-.18,.24,.36,.06,!id&&f.pedal<-.02?"#ff422c":"#b34e34");
      }
      if(!id){
        c.strokeStyle=tint;c.lineWidth=.17;c.beginPath();c.moveTo(2.9,-.45);c.lineTo(3.36,0);c.lineTo(2.9,.45);c.stroke();
      }
      c.restore();
    }
    c.restore();
    const margin=c.createLinearGradient(gutter-2,0,gutter+12,0);
    margin.addColorStop(0,"#102a3f92");margin.addColorStop(1,"#102a3f00");
    fill(0,top,w,bottom-top,margin);
    c.textAlign="center";c.textBaseline="middle";c.font="600 10px 'Segoe UI',sans-serif";
    for(let i=0;i<3;i++){
      const laneY=y(-3.5*i),selected=f.target===i;
      c.fillStyle=selected?"#8ffde1":"#d2e1ed";
      c.fillText("L"+(i+1),gutter/2,laneY+.5);
    }
    // Use whichever end of the vehicle has room for its ID, never cover another car.
    const labels=[];
    for(const [x,py,id] of cars){
      if(!id||x<gutter+unit||x>w-unit)continue;
      const label="#"+id,half=c.measureText(label).width/2+3;
      for(const dir of [1,-1]){
        const xx=x+dir*(2.38*unit+half);
        if(xx-half<gutter||xx+half>w||
           cars.some(([cx,cy,k])=>Math.abs(cx-xx)<(k?2.35:3.5)*unit+half&&Math.abs(cy-py)<unit+6)||
           labels.some(([cx,cy,r])=>Math.abs(cx-xx)<r+half&&Math.abs(cy-py)<12))continue;
        c.fillStyle="#f0f5fc";c.fillText(label,xx,py+.5);labels.push([xx,py,half]);break;
      }
    }
    c.restore();
  }

  let graph;
  function paintChart(){
    const {ctx:c,w,h}=canvas("chart");
    if(!w||!h)return;
    const frames=trace.frames,end=frames.length-1;
    const x=i=>22+(w-28)*i/Math.max(1,end);
    if(!graph||graph.w!==w||graph.h!==h){
      const top=Math.max(10,Math.ceil(frames.reduce((m,f)=>Math.max(m,f.v,f.goal_v),0)*.36)*10);
      const y=v=>h-24-(h-33)*(v*3.6/top);
      c.fillStyle="#5b7483";c.font="10px Segoe UI,sans-serif";c.textAlign="left";
      for(const v of [0,top/2,top]){
        const py=y(v/3.6);c.fillText(v,0,py+3);c.fillStyle="#dce8eb";c.fillRect(22,py,w-28,.8);c.fillStyle="#5b7483";
      }
      // Ticks refer to actual frame times, independent of the selected playback speed.
      const ticks=Math.min(end,w<440?3:6);
      for(let k=0;k<=ticks;k++){
        const i=ticks?Math.round(end*k/ticks):0;
        c.textAlign=k===0?"left":k===ticks?"right":"center";
        c.fillText(time(i),x(i),h-4);
      }
      for(const key of ["goal_v","v"]){
        c.strokeStyle=key==="v"?"#008a77":"#c18332";c.lineWidth=key==="v"?2:1.4;
        c.setLineDash(key==="v"?[]:[5,3]);c.beginPath();
        frames.forEach((f,i)=>c.lineTo(x(i),y(f[key])));c.stroke();
        if(key==="v"){
          c.lineTo(x(end),y(0));c.lineTo(x(0),y(0));c.closePath();
          const shade=c.createLinearGradient(0,0,0,y(0));
          shade.addColorStop(0,"#03998221");shade.addColorStop(1,"#03998203");
          c.fillStyle=shade;c.fill();
        }
      }
      c.setLineDash([]);
      const img=document.createElement("canvas"); img.width=c.canvas.width;img.height=c.canvas.height;
      img.getContext("2d").drawImage(c.canvas,0,0);graph={img,w,h,y};
    } else c.drawImage(graph.img,0,0,w,h);
    c.fillStyle="#264a68";c.fillRect(x(at),1,1,h-24);c.beginPath();c.arc(x(at),graph.y(frames[at].v),3.4,0,2*Math.PI);c.fill();
  }
  function paint(){
    if(!trace||$("trace").hidden)return;
    const f=trace.frames[at], n=nearest(f);
    text("v",fmt(f.v*3.6));text("phase",phases[f.phase]||f.phase);
    text("lane","目标 L"+(f.target+1));text("frame","第 "+at+" 帧");
    text("clock",time(at)+" / "+time(trace.frames.length-1));
    text("gap",fmt(n?.gap));text("target",fmt(f.goal_v*3.6));text("steer",fmt(f.steer,3));
    text("pedalName",f.pedal<0?"制动指令":"油门指令");text("pedal",fmt(Math.abs(f.pedal),3));
    text("intent",f.intent==="未见明显横移"?"":f.intent);
    $("seek").value=at;
    for(const b of $("events").querySelectorAll(".on"))b.classList.remove("on");
    for(const b of marks.get(at)||[])b.classList.add("on");
    paintRoad(f);paintChart();
  }
  function pause(){
    cancelAnimationFrame(animation);
    playing=false;
    $("play").setAttribute("aria-label","播放");$("play").title="播放";
    $("play").querySelector("path").setAttribute("d","M7 4v16l12-8Z");
  }
  function goto(i,manual=true){
    pause();at=Math.max(0,Math.min(Math.round(i),trace.frames.length-1));paint();
    if(manual&&onSeek)onSeek(at);
  }
  function play(now){
    if(!playing)return;
    // A click can arrive after the browser timestamps the current display frame.
    const dt=Math.min(250,Math.max(0,now-stamp));
    cursor+=dt*parseFloat($("rate").value)/100;stamp=Math.max(stamp,now);
    const i=Math.min(Math.floor(cursor),trace.frames.length-1);
    if(i!==at){at=i;paint();}
    if(at===trace.frames.length-1)pause();else animation=requestAnimationFrame(play);
  }
  $("play").onclick=()=>{
    if(playing)return pause();
    if(at===trace.frames.length-1)goto(0,false);
    cursor=at;playing=true;stamp=performance.now();
    $("play").setAttribute("aria-label","暂停");$("play").title="暂停";
    $("play").querySelector("path").setAttribute("d","M6 5h4v14H6zM14 5h4v14h-4z");
    animation=requestAnimationFrame(play);
  };
  $("prevFrame").onclick=()=>goto(at-1);$("nextFrame").onclick=()=>goto(at+1);
  $("seek").oninput=e=>goto(Number(e.target.value));
  $("chart").onclick=e=>goto((e.offsetX-22)/Math.max(1,$("chart").clientWidth-28)*(trace.frames.length-1));
  $("save").onclick=()=>download("drive.json",JSON.stringify(trace));
  const resize=new ResizeObserver(paint);
  resize.observe($("road"));resize.observe($("chart"));
  function showRecord(record,start=0,label="样例"){
    trace=record;graph=null;marks=new Map();$("trace").hidden=false;
    $("timeline").hidden=false;
    $("save").before($("help"));
    $("save").title=label.startsWith("导入")?"另存回放":"下载样例";
    $("save").setAttribute("aria-label",$("save").title);
    text("scene",names[record.request.scene]);text("source",label+" · "+record.version+" · "+(record.request.km?record.request.km+" km":"短程")+" · "+record.request.seed);
    $("seek").max=record.frames.length-1;
    const events=$("events");events.replaceChildren();events.scrollTop=0;
    for (const f of record.frames)for(const message of f.events){
      const b=button("",e=>{
        goto(f.i);
        // On a phone the selected event may be an entire screen below the road.
        if(e.detail&&$("road").getBoundingClientRect().top<0 && matchMedia("(max-width:839px)").matches)
          $("road").scrollIntoView({block:"start"});
      },"");
      b.dataset.kind=/制动|风险/.test(message)?"warning":/变道|起步/.test(message)?"move":"normal";
      b.append(node("span",time(f.i)),node("i",""),node("span",message));events.append(b);
      if(!marks.has(f.i))marks.set(f.i,[]);
      marks.get(f.i).push(b);
    }
    text("count",events.childElementCount);
    if(!events.childElementCount)events.append(node("p","这次行程未记录事件。"));
    goto(start,false);
  }
  const block=$("experiment");
  function compareTable(a,b){
    const m=a.metrics,n=b.metrics;
    table(block,[["指标","A","B"],
      ["首帧目标速度 (m/s)",fmt(a.frames[0].goal_v),fmt(b.frames[0].goal_v)],
      ["末帧时间 (s)",fmt((a.frames.length-1)/10),fmt((b.frames.length-1)/10)],
      ["最小净空 (m)",fmt(m.gap_m,3),fmt(n.gap_m,3)],
      ["完成变道 (次)",m.changes,n.changes],
      ["横向加速度峰值 (m/s²)",fmt(m.peak_lateral,3),fmt(n.peak_lateral,3)],
      ["任务判定",m.ok?"通过":"未通过",n.ok?"通过":"未通过"]]);
  }
  function reportLine(d) {
    const m=d.metrics,r=d.request;
    const fails=Object.entries(m.checks).filter(([,pass])=>!pass).map(([name])=>name);
    const param=num(d.experiment?.desired_mps)?" · 巡航 "+fmt(d.experiment.desired_mps)+" m/s":"";
    return [names[r.scene],d.version+param,r.km?r.km+" km":"短程","种子 "+r.seed, m.ok?"通过":"未通过 "+fails.join("、"),
      "末帧 "+time(d.frames.length-1),"最小净空 "+fmt(m.gap_m,3)+" m","完成变道 "+m.changes+" 次",
      "横向加速度峰值 "+fmt(m.peak_lateral,3)+" m/s²"].join(" · ");
  }
  function switchMetric(chart){
    $("plot").hidden=!chart;block.hidden=chart;
    $("chartTab").setAttribute("aria-pressed",String(chart));
    $("summaryTab").setAttribute("aria-pressed",String(!chart));
    if(chart)paint();
  }
  $("chartTab").onclick=()=>switchMetric(true);
  $("summaryTab").onclick=()=>switchMetric(false);
  function completion(){
    const menu=document.createElement("select");menu.setAttribute("aria-label","待验收回放");
    for(const [key,label] of Object.entries(names))menu.add(new Option(label,key));
    extra.forEach((d,i)=>menu.add(new Option("导入 "+"AB"[i]+" · "+names[d.request.scene],"user"+i)));
    menu.value=extra.length?"user0":"contest";
    prompt("交一份验收记录","<p>先选一段样例，或用顶部的“导入回放”打开自己的文件。可点选事件、查看统计，再写下一项观察。</p>");
    $("lesson").append(menu);
    const inspection=node("div","");$("lesson").append(inspection);
    function change(){
      const key=menu.value;
      const user=key.startsWith("user");
      const d=user?extra[Number(key.at(-1))]:data[key];
      const m=d.metrics;
      showRecord(d,0,user?"导入 "+"AB"[Number(key.at(-1))]:"样例");
      $("response").hidden=true;inspection.replaceChildren();block.hidden=false;
      $("metricSwitch").hidden=false;switchMetric(false);
      block.replaceChildren();
      if(user)block.append(node("p",filenames[Number(key.at(-1))],"file-name"));
      const metrics=node("div","","metrics summary-metrics");
      for(const [key,value] of [["任务判定",m.ok?"通过":"未通过"],["完成变道",m.changes+" 次"],["最小净空",fmt(m.gap_m,3)+" m"],["末帧时间",fmt((d.frames.length-1)/10)+" s"]]){
        const item=node("div",key);item.append(node("b",value));metrics.append(item);
      }
      block.append(metrics);
      if(!m.ok)block.append(node("p","未通过项　"+Object.keys(m.checks).filter(k=>!m.checks[k]).join("、"),"warning"));
      if(num(d.experiment?.desired_mps))block.append(node("p","巡航目标 "+fmt(d.experiment.desired_mps)+" m/s","small"));
      block.append(node("p","横向加速度峰值  "+fmt(m.peak_lateral,3)+" m/s²","small"));
      if(m.traffic?.thirds?.length===3){
        table(block,[["周车交互","前段","中段","后段"],["平均近车数",...m.traffic.thirds.map(t=>fmt(t.near_mean,2))],
          ["完整换道次数",...m.traffic.thirds.map(t=>t.moves)]]);
        if(!Object.values(m.traffic.coverage).every(Boolean))block.append(node("p","中后段交互覆盖不足。请另记为场景局限。"));
      }
      if(user&&extra.length===2){
        const [a,b]=extra;
        const same=["scene","km","seed"].every(k=>a.request[k]===b.request[k]);
        block.append(node("h3","两份导入记录"),node("p",same?"场景、路线长度、种子一致":"场景、路线长度或种子不同，无法单独归因于规划器。",same?"small":"warning"));
        for(const [j,d] of extra.entries())block.append(node("p","AB"[j]+" · "+filenames[j]+" · "+d.version+" · "+names[d.request.scene]+" · "+(d.request.km?d.request.km+" km":"短程")+" · "+d.request.seed,"file-name"));
        compareTable(a,b);
      }
      const form=node("form","","review");
      form.innerHTML='<div class="review-row"><label>完成变道（次）<input type="number" min="0" step="1" aria-label="完成变道次数" required></label>'+
        '<label>任务判定<select aria-label="任务判定" required><option value="">请选择</option><option value="pass">通过</option><option value="fail">未通过</option></select></label></div>'+
        '<label>证据与局限<textarea aria-label="我的观察" required maxlength="600" placeholder="记录一个现象和一个局限"></textarea></label>'+
        '<button class="solid">核对记录</button>';
      form.onsubmit=e=>{
        e.preventDefault();
        const ok=form.querySelector("input").valueAsNumber===m.changes&&form.querySelector("select").value===(m.ok?"pass":"fail");
        const note=form.querySelector("textarea").value.trim();
        if(!ok)return feedback(false,"对照行程统计。周车进入车道、自车开始变道，都不能直接算作自车完成变道。");
        if(!note)return feedback(false,"请把你观察到的现象记下来。");
        reportMemo=(user&&extra.length===2?"A · "+reportLine(extra[0])+"\nB · "+reportLine(extra[1])+"\n本次核对 "+"AB"[Number(key.at(-1))]:reportLine(d))+"\n"+note;
        feedback(true,"已核对次数与任务判定。请自行复核文字结论，打开「学习记录」可导出本次验收笔记。");
      };
      inspection.append(form);
    }
    menu.onchange=change;change();
    more("怎样复核一次失败？","<p>先保留失败的 JSON，记录未通过的检查名。用相同场景、长度、种子和版本复现，再只改一个条件。在新种子上独立复测，并记录每次结果。</p><p>clean 检查事故或提前结束，tracking 检查跟踪误差，gap 检查净空，settled 检查回稳，comfort 检查舒适性，navigation 检查导航目标。</p>");
    more("一条合格的观察","<p>例如，双侧抢道样例在 3.5 秒出现主动制动和周车进入 L2。虽然本次任务通过，仍不能由一次回放推断其他车速组合下是否也能通过。</p>");
  }
  function exercise(i){
    switch(i){
      case 0:
        prompt("找到主动制动",`<ol><li>点播放，观察青绿色自车。</li>
          <li>在「事件回看」点 <b>主动制动</b>。对照实际车速、目标速度和制动指令。</li></ol>`);
        $("lesson").innerHTML="<h3>在事件回看中点选「主动制动」</h3>";
        onSeek=n=>{
          if(n===98) feedback(true,"定位到第 98 帧，9.8 秒。车速约 30.0 km/h，目标降至 28.1 km/h。制动指令约 0.025，车仍在向前走。");
          else if(marks.has(n))feedback(false,"这是另一条事件。先找“主动制动”，再点它对应的时间。");
        };
        more("为什么开始制动后车还在走？","<p>踏板指令影响车辆后续运动。点上方「原理推演」，拖动时间滑块，看看半秒后和三秒后车速分别是多少。</p>");
        break;
      case 1:
        prompt("区分三个阶段","<p>在“拥堵启停”中依次点选主动制动、停车等待和恢复起步。对照速度曲线，数一数有几段停车后重新起步的过程。</p>");
        choice("一共完成几轮跟停与起步？",[["1 轮","查看后面的两段停车记录。"],["3 轮"],["9 轮","每轮有多条阶段变化记录。请以停车和恢复起步配对计数。"]],1,
          "三次停车等待发生在 9.3、25.9、42.7 秒，分别于 13.7、30.7、48.2 秒进入恢复起步阶段。");
        more("为什么起步时还有制动？","<p>阶段代表当前决策，踏板指令还要平滑过渡，车辆也需要响应时间。用逐帧按钮查看速度何时真正升高。工程评价还会另行检查低速持续时间。</p>");
        break;
      case 2:
        prompt("对齐同一辆周车","<p>在连续切入样例中，找到第一次“前方切入风险”，再找到“周车 1 进入 L2”。以第二个时刻减去第一个时刻。</p>");
        numberCheck("首次风险提示比周车 1 进入 L2 早几秒？","秒",.8,.01,"第 26 帧到第 34 帧相差 8 帧。10 Hz 记录对应 0.8 秒。“周车 1 趋向 L2”在第 23 帧就已显示，比风险事件早 3 帧。","把两条记录的帧号相减，再除以 10。注意周车编号。");
        more("提前量越长越好吗？","<p>周车可能向车道线靠近后撤回。要同时记录错误提示和不必要减速。切入风险、车道归属变化和完成并线有不同定义。</p>");
        break;
      case 3:
        prompt("看目标，也看位置","<p>导航选道样例从 L2 出发。点第一条“开始变道”，再点第一条“完成变道”。观察绿色目标带与青色自车的位置。</p>");
        choice("第一条变道何时完成？",[["1.2 秒，目标切到 L1","此时自车还在 L2，目标已经改变。"],["5.8 秒，记录完成变道"],["12.4 秒，下一次变道开始","这是另一次操作，第一条完成记录更早。"]],1,
          "1.2 秒发起，5.8 秒完成，耗时 4.6 秒。后续选道要结合车流和导航目标，这段行程最终驶向 L3。");
        more("JSON 里如何辨认车道？","<p>target 表示目标车道，lane 表示规划器维护的车道编号，从 0 开始。横向位置 d 更直接地反映实际运动。L1、L2、L3 的中心分别在 0、−3.5、−7 米。</p>");
        break;
      case 4:{
        const [a,b]=data.windows;
        block.hidden=false;block.innerHTML='<h2>同一条 5 公里路线</h2><p>Windows 发布验收 · 复合交互 · 种子 2026</p>';
        const rows=[["指标","P","R"]];
        for(const [label,fn] of [["末帧时间 (s)",d=>fmt((d.frames-1)/10)],["最小净空 (m)",d=>fmt(d.gap_m,3)],["完成变道 (次)",d=>d.changes],["末段平均近车数",d=>fmt(d.traffic.thirds[2].near_mean,3)],["末段周车换道 (次)",d=>d.traffic.thirds[2].moves],["任务判定",d=>d.ok?"通过":"未通过"]])rows.push([label,fn(a),fn(b)]);
        block.firstChild.append($("help"));
        table(block,rows);
        block.append(node("p","R 在长路线同时调整周车行为和自车规划。","context"));
        prompt("规划版本","<p>P 是默认版。Q 加入意图辨识实验。R 短程沿用 Q，5 公里及以上同时调整周车行为和自车规划。</p>");
        more("自己复现",'<p>先跑 P，下载并重命名为 P.json。保持场景、长度和种子不变，改选 R 再下载 R.json。用“导入回放”同时选择两份文件。</p><p><a href="https://github.com/clonetimer/autodrive/actions/runs/52478070542" target="_blank" rel="noopener">查看这组数据的构建记录 ↗</a></p>');

        choice("从这两次运行能得出什么？",[["R 的规划一定更高效","两组末帧时间相同，且 R 还改变了交通行为。"],["R 的长程改动没有作用","相近的总指标不能证明逐帧行为完全一致。"],["两组均通过，无法单独归因于规划器"]],2,
          "末段平均近车数略有不同。若要单独看规划器贡献，需要在代码实验里固定同一套周车逻辑，并跨多个种子重复。");
        more("为什么不选短程？","<p>短程不能触发 R 的长路特性。周车交互按里程三等分，平均近车数统计纵向距离小于 60 米的车辆。它表示附近有多少车，不能直接代表驾驶质量。</p>");
        break;
      }
      case 5:{
        const f=data.mixed.frames[109];
        block.hidden=false;
        const car=nearest(f);
        block.innerHTML='<h3>第 109 帧 · 周车 #'+car.n+'</h3>';
        table(block,[["纵向距离","车身余量","自车速度","前车速度"],
          [fmt(car.ds,3)+" m","5 m",fmt(f.v,4)+" m/s",fmt(f.cars[car.n-1][2],3)+" m/s"]]);
        prompt("算出闭合时间","<p>先保留纵向距离为正、横向相差小于 2.2 米的车辆，再选最近的一辆。第 109 帧选中周车 #2。</p><p>估算净空为 16.164 − 5 米。闭合速度为 5.0925 − 1.267 米/秒。把净空除以闭合速度，保留两位小数。</p>");
        numberCheck("第 109 帧起，保持匀速多久用完净空？","秒",2.92,.011,"约 2.92 秒。前车还在运动，不能直接用自车速度做除数。","估算净空为 11.164 米，速度差约为 3.826 米/秒。请使用同一套单位。");
        more("速度差不为正怎么办？","<p>净空为正且速度差不为正时，按当前匀速假设不会追近。这个简化模型不预测急刹、横向切入和弯道投影误差。</p>");
        break;
      }
      case 6:{
        prompt("只改提示阈值","<p>当估算闭合时间不超过阈值时提示。规则 A 固定为 2.5 秒。拖动滑块，把 B 调到 3.0 秒，再比较首次提示时刻。这里只复算提示，原有踏板指令和轨迹保持不变。</p>");
        $("lesson").innerHTML='<label for="threshold">B 的阈值<b id="seconds"></b></label><div class="row"><input type="range" id="threshold" min="1" max="5" step="0.1" value="2.5"></div>';
        block.hidden=false;
        const recalc=()=>{
          const b=$("threshold").valueAsNumber;
          text("seconds",fmt(b)+" 秒");
          block.replaceChildren();
          const aHits=hits(trace,2.5),bHits=hits(trace,b);
          const result=(s,n)=>[s,n.length?time(n[0]):"未触发",n.length];
          table(block,[["阈值","首次提示","提示帧数"],result("A · 2.5 s",aHits),result("B · "+fmt(b)+" s",bHits)]);
          const row=node("div","","row");
          if(aHits.length)row.append(button("定位 A",()=>goto(aHits[0])));
          if(bHits.length)row.append(button("定位 B",()=>goto(bHits[0])));
          block.append(row);

          text("shift","B 设为 3.0 秒后，首次提示提前几秒？");
        };
        $("threshold").oninput=recalc;
        numberCheck("提前量","秒",.3,.01,"首次提示从 11.2 秒提前到 10.9 秒，命中帧数从 3 增至 11。原车 9.8 秒已经进入主动制动阶段，离线提示没有改变驾驶行为。","用两次首次提示的时刻相减。阈值变化量和触发时刻变化量可能不同。");
        $("lesson").querySelector("h3").id="shift";
        const form=$("lesson").querySelector("form"),grade=form.onsubmit;
        form.onsubmit=e=>{e.preventDefault();if($("threshold").valueAsNumber!==3)return feedback(false,"先把 B 调到 3.0 秒，键盘方向键每次调整 0.1 秒。");grade(e);};
        recalc();
        const edit=button("动手写代码 →",coding,"outline");
        edit.id="coding";edit.setAttribute("aria-haspopup","dialog");
        $("lesson").append(edit);
        more("用 Python 重算","<p>下载实验包并解压，在 01-alert 目录打开 PowerShell。将路径改为含有 AutoDrive.exe 的实际文件夹。把 B 改成 4 秒，检查是否在第 107 帧首次出现提示。</p><pre>&amp; 'D:\\AutoDrive\\runtime\\python.exe' -B .\\closing_lab.py .\\drive.json --b 4</pre><p>打开 closing_lab.py，读 nearest_front 和 closing_time，再运行同目录的 10 个测试。</p>");
        break;
      }
      case 7:{
        block.hidden=false;
        block.innerHTML="<h2>巡航目标对照</h2><p>复合交互 · P · 短程 · 种子 2026</p>";
        const a=data.mixed,b=data.slower;
        compareTable(a,b);
        const row=$("viewSwitch");row.hidden=false;
        function view(k){
          pause();
          for(const [i,btn] of [...row.children].entries())btn.setAttribute("aria-pressed",String(i===k));
          $("trace").hidden=$("timeline").hidden=!k;
          block.hidden=Boolean(k);
          if(k)showRecord(k===1?a:b,0,k===1?"A":"B");
          else block.firstChild.append($("help"));
        }
        ["对照结果","回看 A 组","回看 B 组"].forEach((label,i)=>row.append(button(label,()=>view(i),"")));
        view(0);
        prompt("让改动影响下一帧","<p>两次独立运行 MetaDrive，A 组期望巡航速度为 10 m/s，B 组为 9 m/s。首帧实际车速相同，目标速度已经不同。控制指令改变车辆位置，下一帧再重新规划。</p>");
        more("修改巡航参数","<pre>B_DESIRED = 9.0\n\nclass Trial(simulation.ShortPlanner):\n    @classmethod\n    def from_map(cls, route):\n        return super().from_map(route, desired=B_DESIRED)</pre><p>下载实验包，打开 02-cruise。把 cruise_lab.py 顶部的 9.0 改为 9.5，换一个新输出目录，再运行并比较。</p>");
        choice("降低巡航目标后，结果如何？",[["耗时增加，最小净空也增大","再看净空一行，比较小数点后三位。"],["多用 3.2 秒，最小净空略小"],["两组都通过，说明轨迹一样","查看末帧时间和两组车速曲线。"]],1,"最小净空从 5.054 米降到 5.028 米。只有一次配对实验，尚不足以推荐降低巡航速度。");
        more("在自己的电脑上做闭环实验","<p>在 02-cruise 目录打开 PowerShell，修改下方根目录后执行。脚本创建新结果，不修改 Studio 文件。输出目录不能已存在。</p><pre>$root = 'D:\\AutoDrive'\n&amp; \"$root\\runtime\\python.exe\" -I -B .\\cruise_lab.py --studio \"$root\\studio\" --out .\\run-01</pre><p>使用“导入回放”查看 A 或 B 下的 drive.json。同名文件可先分别复制成 A.json 和 B.json，再一起导入。</p>");
        more("规划决策在源码的哪里？",'<p><a target="_blank" rel="noopener" href="'+source+'simulation.py">simulation.py</a> 的 planner_class 选规划器，drive 里 plan.frame 计算控制，env.step 执行转向与踏板。<a target="_blank" rel="noopener" href="'+source+'runner.py">runner.py</a> 负责记录，<a target="_blank" rel="noopener" href="'+source+'score_f23.py">score_f23.py</a> 单独计算评价。</p>');
        break;
      }
      case 8:completion();break;
    }
  }
  function project(){
    const root=modal("综合练习 · "+groups[Math.floor(chapter/3)]);
    const event=(d,name)=>d.frames.filter(f=>f.events.includes(name)).map(f=>f.i);
    const a=data.panic,b=data.contest;
    const [first,last]=event(a,"主动制动"),stop=event(a,"停车等待")[0],resume=event(a,"恢复起步")[0];
    const f=b.frames[event(b,"主动制动")[0]], car=nearest(f);
    let problem;
    if(chapter===2){
      problem={
        title:"两条制动事件算几次跟停？",
        intro:"换到前车急停样例。先把停车等待与下一次恢复起步配成一组，再往前找离停车最近的主动制动。",
        rows:[["事件","帧号","时刻"],...[first,last,stop,resume].map(i=>[a.frames[i].events[0],i,time(i)])],
        tasks:[["有几次完整的跟停与起步？","次",1,"要有停车和恢复起步两个事件，单独一次制动不能算一轮。"],
          ["最后一次主动制动到停车等待相隔多久？","秒",(stop-last)/10,"用停车等待帧减去离它最近的主动制动帧，再除以 10。"]],
        why:"两次主动制动对应一组停车与起步。3.9 秒描述的是两个阶段之间的间隔，要确认停稳时刻还须查看实测车速。"
      };
    }else if(chapter===5){
      problem={
        title:"自车已经制动，为什么简化公式没有提示？",
        intro:"双侧抢道样例第 "+f.i+" 帧。按本课筛选方法，当前最近前车为周车 #"+car.n+"。请用下表数据复算。",
        rows:[["第 "+f.i+" 帧","观测值"],["纵向距离",fmt(car.ds,3)+" m"],["自车速度",fmt(f.v,3)+" m/s"],["周车速度",fmt(f.cars[car.n-1][2],3)+" m/s"]],
        tasks:[["减去 5 米后，估算净空是多少？","米",car.gap,"从纵向距离减去 5 米，不要用整段行程的最小净空。"],
          ["闭合速度是多少？保留符号。","米/秒",car.closing,"用自车速度减去周车速度。前车更快时应得到负数。"]],
        why:"净空为正且两车正在远离，按当前速度不会追近。回放在同一帧还记录了周车进入 L2。只看纵向速度差无法解释规划器的全部决策。"
      };
    }else{
      const pairs=Object.entries(names).map(([k,label])=>[label,hits(data[k],2.5).length,hits(data[k],3).length]);
      problem={
        title:"调大阈值，哪些场景才出现新提示？",
        intro:"比较阈值 A 和 B 在六段内置回放上的命中帧数。找出由零变为有提示的场景，再统计新增帧数。",
        rows:[["场景","A · 2.5 秒","B · 3 秒"],...pairs],
        tasks:[["原本未触发，改后触发的场景有几个？","个",pairs.filter(([,x,y])=>!x&&y).length,"只数左列为零、右列大于零的行。"],
          ["六段回放总共多了多少提示帧？","帧",pairs.reduce((sum,[,x,y])=>sum+y-x,0),"逐行计算 B 减 A，再相加。不要只统计新增场景。"]],
        why:"只有拥堵启停从零变为有提示。多出的帧可能来自同一个事件。要判断新阈值是否减少漏报，还需独立标注和未参与选参的测试场景。"
      };
    }
    root.append(node("h3",problem.title),node("p",problem.intro));
    table(root,problem.rows);
    const form=node("form",""),result=node("div","","tip");
    result.hidden=true;result.setAttribute("role","status");
    for(const [i,[question,unit]] of problem.tasks.entries()){
      const label=node("label",question),line=node("div","","row"),input=document.createElement("input");
      input.required=true;input.type="number";input.step="any";input.id="task-"+i;label.htmlFor=input.id;
      line.append(input,node("span",unit));form.append(label,line);
    }
    form.append(node("button","检查两项结果","solid"),result);
    form.onsubmit=e=>{
      e.preventDefault();
      const i=problem.tasks.findIndex(([,unit,want],j)=>Math.abs(form.elements[j].valueAsNumber-want)>(unit==="个"||unit==="帧"||unit==="次"?0:.005));
      result.hidden=false;
      result.className=i<0?"tip":"tip retry";
      result.textContent=i<0?"两项都对。"+problem.why:"第 "+(i+1)+" 项再想想。"+problem.tasks[i][3];
    };
    form.className="project";
    root.append(form,node("p","本练习使用内置样例，独立于九课进度。","small"));
  }
  function open(i,focus=true){
    pause();onSeek=null;chapter=i;trace=null;document.body.dataset.lesson=String(i+1);$("response").hidden=true;
    $("notice").hidden=true;
    text("unit",pad(i+1));
    $("unit").setAttribute("aria-label","第 "+(i+1)+" 课");
    text("title",chapters[i][0]);
    $("save").before($("help"));
    $("lesson").replaceChildren();guideBody.replaceChildren();
    $("timeline").hidden=$("metricSwitch").hidden=$("viewSwitch").hidden=true;
    $("viewSwitch").replaceChildren();$("plot").hidden=i===5||i===6;
    $("extras").replaceChildren();block.replaceChildren();block.hidden=true;
    $("trace").hidden=true;$("previous").disabled=i===0;
    if(chapters[i][2])showRecord(data[chapters[i][2]],chapters[i][3]);
    exercise(i);
    if(i%3===2){
      const lab=button("综合练习 ↗",project,"text");
      lab.id="project";lab.setAttribute("aria-haspopup","dialog");$("extras").prepend(lab);
    }
    progress();$("directory").open=!mobile.matches;
    if(focus){$("title").focus({preventScroll:true});window.scrollTo(0,0);}
  }
  function exportNotes(){
    const outline=chapters.flatMap((item,i)=>{
      const entry="- ["+(done.has(i)?"x":" ")+"] "+pad(i+1)+" "+item[0];
      return notes[i]?[entry,"",...notes[i].split("\n").map(line=>"      "+line),""]:[entry];
    });
    const report=(reportMemo||"尚未填写验收笔记。").split("\n").map(line=>"    "+line);
    download("AutoDrive-study.md",["# AutoDrive 智驾开发课","",...outline,"","## 最近一次验收","",...report,"","仅供仿真教学。"].join("\n"),"text/markdown;charset=utf-8");
  }
  $("records").onclick=()=>{
    modal("学习记录 · 已通过 "+done.size+" / 9",`
      <div class="row"><label for="noteLesson">笔记</label><select id="noteLesson"></select></div>
      <textarea id="journal" maxlength="800" aria-label="课堂笔记" placeholder="我改了什么？哪一帧支持我的判断？"></textarea>
      <p class="small" id="localTip" hidden></p>
      <div id="reviewNote" hidden><h3>最近一次验收</h3><p id="memo"></p></div>
      <div class="row"><button class="solid" id="notes">导出笔记</button><button class="outline" id="backup">备份进度</button><button class="outline" id="restore">导入备份</button></div>
      <input type="file" id="restoreFile" accept="application/json,.json" hidden>
      <div id="restoreStatus" role="status"></div>
      <details><summary>换电脑或换浏览器时怎么做？</summary>
        <p>换端口、浏览器或文件位置前，先备份为 JSON。导入会合并已通过课次，并补充空白的笔记、草稿和验收记录，保留本机已有内容。回放文件需要另行保存。</p>
        <button id="reset" class="text">清除本机的通过标记</button>
      </details>`);
    const menu=$("noteLesson"),journal=$("journal"),status=$("restoreStatus");
    chapters.forEach((c,i)=>menu.add(new Option((done.has(i)?"✓ ":"")+pad(i+1)+" "+c[0],String(i))));
    menu.value=String(chapter);
    const tip=()=>{$("localTip").hidden=available;if(!available)text("localTip","自动保存不可用。关闭页面前请备份进度。");};
    menu.onchange=()=>{journal.value=notes[menu.value];};menu.onchange();tip();
    journal.oninput=()=>{notes[menu.value]=journal.value;saveProgress();tip();};
    if(reportMemo){$("reviewNote").hidden=false;text("memo",reportMemo);}
    $("notes").onclick=exportNotes;
    $("backup").onclick=()=>download("AutoDrive-progress.json",JSON.stringify(snapshot(),null,2));
    $("restore").onclick=()=>$("restoreFile").click();
    $("restoreFile").onchange=async e=>{
      const file=e.target.files[0];e.target.value="";
      if(!file)return;
      try{
        if(file.size>128*1024)throw Error();
        const s=JSON.parse(await file.text());
        if(!validBackup(s))throw Error();
        if(!status.isConnected)return;
        merge(s);progress();$("records").click();
        text("restoreStatus","合并完成。已保留本机已有的笔记、草稿和验收记录。");
      }catch{status.textContent="请选择「备份进度」导出的 JSON。行程文件请用「导入回放」。";}
    };
    $("reset").onclick=e=>{
      if(!e.target.dataset.confirm){e.target.dataset.confirm="yes";e.target.textContent="再点一次清除勾选，保留笔记和草稿";return;}
      done.clear();$("dialog").close();open(0);
    };
    journal.focus();
  };
  function validate(d){
    const r=d?.request,m=d?.metrics,fs=d?.frames;
    if(!r||r.seed<1||r.seed>999999||!Object.hasOwn(names,r.scene)||![0,5,7.5,10].includes(r.km)||!Number.isInteger(r.seed)||
        !["R2.3-P","R2.3-Q","R2.3-R"].includes(d.version)||d.version!=="R2.3-"+(r.planner??"P")||
        !Array.isArray(fs)||!fs.length||fs.length>25001||m?.frames!==fs.length||
        typeof m.ok!=="boolean"||!m.checks||typeof m.checks!=="object"||Array.isArray(m.checks)||
        Object.keys(m.checks).some(k=>!/^[a-z_]{1,40}$/.test(k))||Object.keys(m.checks).length>24||
        !Object.keys(m.checks).length||!Object.values(m.checks).every(v=>typeof v==="boolean")||
        Object.values(m.checks).every(Boolean)!==m.ok||!Number.isInteger(m.changes)||m.changes<0||
        !(num(m.gap_m)||m.gap_m===null)||!num(m.peak_lateral))
      throw Error("请选择 R2.3-R 便携包中从“下载数据”获得的完整行程 JSON，包含设置、逐帧数据和评价。");
    if(m.traffic&&(!Array.isArray(m.traffic.thirds)||m.traffic.thirds.length!==3||
        !m.traffic.thirds.every(t=>num(t.near_mean)&&Number.isInteger(t.moves))||!m.traffic.coverage))
      throw Error("这份文件的分段交通统计不完整。");
    for(const [i,f] of fs.entries()){
      if(f?.i!==i||![f.s,f.v,f.d,f.goal_v,f.pedal,f.steer].every(num)||![0,1,2].includes(f.target)||
          typeof f.phase!=="string"||typeof f.intent!=="string"||!Array.isArray(f.cars)||
          !f.cars.every(car=>Array.isArray(car)&&car.length===3&&car.every(num))||
          !Array.isArray(f.events)||!f.events.every(e=>typeof e==="string"))
        throw Error("第 "+i+" 帧缺失或格式不正确，请重新下载完整记录。");
    }
    return d;
  }
  $("import").onclick=()=>{pause();$("files").click();};
  $("files").onchange=async e=>{
    const files=[...e.target.files];e.target.value="";
    if(!files.length)return;
    try{
      if(files.length>2||files.some(f=>f.size>64*1024*1024)) throw Error("请一次选择一到两份不超过 64 MB 的 JSON。");
      const records=[];
      for(const f of files)records.push(validate(JSON.parse(await f.text())));
      const order=records.length===2&&records[0].experiment?.arm==="B"&&records[1].experiment?.arm==="A"?[1,0]:records.map((_,i)=>i);
      extra=order.map(k=>records[k]);filenames=order.map(k=>files[k].name);open(8);
    }catch(err){
      text("notice",err instanceof SyntaxError?"无法解析 JSON。请使用行程结束后的“下载数据”，不要导入 ZIP 或 CSV。":err.message);
      $("notice").hidden=false;$("notice").scrollIntoView({block:"nearest"});
    }
  };
  $("kit").onclick=()=>download("AutoDrive-Python-Labs.zip",binary(window.courseKit),"application/zip");
  $("previous").onclick=()=>open(Math.max(0,chapter-1));
  $("next").onclick=()=>{
    if(chapter<8)open(chapter+1);
    else if(done.size<9)open(chapters.findIndex((_,i)=>!done.has(i)));
    else exportNotes();
  };
  mobile.onchange=()=>$("directory").open=!mobile.matches;
  for (const [i,lesson] of chapters.entries()){
    if(i%3===0)$("toc").append(node("h3",groups[i/3]));
    const b=button("",()=>open(i),"");
    b.append(node("span",pad(i+1)),document.createTextNode(lesson[0]));$("toc").append(b);
  }
  try{
    const stream=new Blob([binary(window.courseSamples)]).stream().pipeThrough(new DecompressionStream("gzip"));
    data=await new Response(stream).json();
    for(const key of [...Object.keys(names),"slower"])validate(data[key]);
    $("load").hidden=true;
    document.querySelector("main").hidden=false;
    const match=integrated && /^#review\/([a-f0-9]{24})$/.exec(location.hash);
    if(match){
      try{
        const response=await fetch("/download/"+match[1]+"/drive.json",{cache:"no-store"});
        if(!response.ok)throw Error();
        extra=[validate(await response.json())];filenames=["来自 Studio · "+match[1].slice(-6)];
        chapter=8;
      }catch{
        open(chapter,false);
        text("notice","未能读取这次行程。请在 Studio 选择已完成的记录，下载数据后再手动导入。");
        $("notice").hidden=false;return;
      }
    }
    open(chapter,false);
  }catch(e){
    text("load","未能打开本地课程。请将 HTML 完整下载后用新版 Edge 或 Chrome 打开。");
    $("load").hidden=false;console.error(e);
  }
})();
