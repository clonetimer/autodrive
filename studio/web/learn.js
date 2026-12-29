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
  const release = "https://github.com/clonetimer/autodrive/releases/tag/studio-r2.3-r-preview.1";
  const source = "https://github.com/clonetimer/autodrive/blob/studio-r2.3-r-preview.1/studio/driving/";
  const chapters = [
    ["跑通第一次仿真","在复合交互中找到一次主动制动。这里可以先用样例练习，再去 Studio 运行。","mixed",0],
    ["跟停之后，何时起步？","看完整个停车过程，分清停车指令、车辆真正停稳和重新加速。","queue",65],
    ["提前看见切入","对齐切入风险事件与车道归属变化的时刻，量出这次提示的提前量。","weave",26],
    ["判断变道是否完成","把规划器的目标和车辆的位置分开看，跟踪从发起到回稳的全过程。","navigate",12],
    ["公平比较 P、Q 和 R","控制场景、路线长度和种子，再从实际结果判断版本间有哪些差异。"],
    ["读懂一帧数据","找到最近的前车，用相对距离和速度差估算两车按当前速度接近需要多久。","mixed",109],
    ["写一条风险提示","调整一个参数，直接在同一段数据上复算。观察首次提示和持续帧数的变化。","mixed",109],
    ["改一次巡航规划","只改期望巡航速度，重新运行两次仿真。检验更低的目标速度给行程带来了什么变化。"],
    ["独立验收一段行程","用一段新回放写出有证据的结论。也可以导入自己从 Studio 导出的一到两份 JSON。","contest",0]
  ];
  const groups=["上手与观察","决策与数据","编程与验证"];
  const mobile=matchMedia("(max-width:1050px)");
  const storeKey="AutoDriveCourse-23R.v1";
  const done=new Set();
  let chapter=0, data, extra=[], filenames=[], trace, at=0, playing=false, stamp=0, cursor=0, animation=0;
  let onSeek=null, marks=new Map(), reportMemo="", available=true;
  function saveProgress(){
    try{localStorage.setItem(storeKey,JSON.stringify({chapter,done:[...done]}));}
    catch{available=false;}
    text("storage", available ? "进度保存在当前浏览器" : "本次进度可手动导出");
  }
  try{
    const s=JSON.parse(localStorage.getItem(storeKey)||"{}");
    if(Number.isInteger(s.chapter) && chapters[s.chapter]) chapter=s.chapter;
    if(Array.isArray(s.done)) for(const i of s.done) if(Number.isInteger(i)&&chapters[i]) done.add(i);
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
  function progress(){
    text("amount",done.size+" / "+chapters.length);
    $("progress").value=done.size;
    $("toc").querySelectorAll("button").forEach((b,i)=>{
      if(i===chapter)b.setAttribute("aria-current","step");else b.removeAttribute("aria-current");
      b.classList.toggle("done",done.has(i));
      b.firstChild.textContent=done.has(i)?"✓":pad(i+1);
    });
    saveProgress();
    text("next",chapter===8?(done.size===9?"导出学习记录":"继续未完成课程"):"下一课 →");
  }
  function feedback(ok,msg){
    const box=$("response");
    box.hidden=false;
    box.className=ok?"ok":"";
    box.replaceChildren(node("strong",ok?"本课练习通过":"再试一次"),document.createTextNode(msg));
    if(ok){done.add(chapter);progress();}
  }
  function prompt(title,html){
    $("lesson").innerHTML="<h2>"+title+"</h2>"+html;
  }
  function more(title,html){
    const d=document.createElement("details");d.innerHTML="<summary>"+title+"</summary>"+html;
    $("extras").append(d);
  }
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
  function modal(title,body){
    pause();text("modal-title",title);$("modal-body").innerHTML=body;
    $("dialog").showModal();$("dialog").scrollTop=0;
  }
  $("close").onclick=()=>$("dialog").close();
  $("startGuide").onclick=()=>modal("第一次使用 AutoDrive",`
    <h3>只想先上手</h3><p>本页内置六种短程场景，点击播放或事件即可练习。这里展示已录制的仿真，课程进度只保存在这个浏览器。课程可自由跳转，答对或完成操作后才记为通过。</p>
    <h3>在 Windows 上运行一次</h3>
    <ol><li>打开 <a href="${release}" target="_blank" rel="noopener">Windows x64 下载页</a>，选择名称以 Windows-x64.zip 结尾的便携包。完整解压到短路径，进入含有 <code>AutoDrive.exe</code> 和 <code>runtime</code> 的文件夹。</li>
    <li>双击 <code>AutoDrive.exe</code>，保持终端开启。如未自动打开浏览器，将终端里的本机网址粘贴到地址栏。默认入口无需自备模型。</li>
    <li>在“仿真设置”选择复合交互、短程、P 和种子 2026。点击“开始仿真”，刚开始需要准备地图。暂停只影响回放。查看实时进展可点“跟随最新”。</li>
    <li>结束后点“事件回看”定位，再查看“行程统计”。点“下载数据”，将得到的 JSON 导入第 9 课。要退出先停止仿真，在终端按 Ctrl+C。</li></ol>
    <h3>找不到按钮或旧记录</h3><p>“下载数据”只在完整运行结束后出现。若已停止，需重新完成一次。检查是否误入“经典工作台”。R 版安装包把记录保存在 <code>%LOCALAPPDATA%\\AutoDrive\\Studio-R\\runs</code>，与旧版分开。</p>
    <h3>动手写代码</h3><p>第 7、8 课可下载同一份 Python 实验包。先解压，再看对应目录中的 README.md。课堂回放和导入分析在本地进行，脚本需在自己的电脑上运行。</p>
    <h3>学习进度</h3><p>在不同文件位置、浏览器或本地端口打开时，进度可能不共享。可随时导出学习记录。</p>
    <button class="outline" id="reset">重置本页进度</button>`);
  $("dialog").addEventListener("click",e=>{
    if(e.target.id==="reset"){
      if(e.target.dataset.confirm!=="yes"){e.target.dataset.confirm="yes";e.target.textContent="再次点击，确认清空课程勾选";return;}
      done.clear();$("dialog").close();open(0);
    }
  });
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
    const unit=Math.min(w/76,(h-77)/11.8),x0=w*.34,y0=h*.51;
    const y=d=>y0-(d+3.5)*unit;
    c.strokeStyle="#86bbd313";c.lineWidth=1;c.beginPath();
    for(let x=0;x<w;x+=30){c.moveTo(x,0);c.lineTo(x,h);}
    for(let t=0;t<h;t+=30){c.moveTo(0,t);c.lineTo(w,t);}
    c.stroke();
    c.fillStyle="#425562";c.fillRect(0,y(2.13),w,11.26*unit);
    c.fillStyle="#293e50";c.fillRect(0,y(1.75),w,10.5*unit);
    c.fillStyle="#08c79939";c.fillRect(0,y(1.75-f.target*3.5),w,3.5*unit);
    for (let i=0;i<=3;i++){
      c.setLineDash(i===0||i===3?[]:[unit*3,unit*3]);c.lineDashOffset=f.s*unit;
      c.strokeStyle="#adbfca";c.lineWidth=1.1;
      c.beginPath();c.moveTo(0,y(1.75-i*3.5));c.lineTo(w,y(1.75-i*3.5));c.stroke();
    }
    c.setLineDash([]);
    function car(x,off,ego,num){
      if(x<-3*unit||x>w+3*unit)return;
      const paint=ego?"#54f3c0":"#ffbd69";
      c.save();c.translate(x,y(off));c.scale(unit,unit);
      const rect=(x,y,w,h,r,col)=>{c.beginPath();c.roundRect(x,y,w,h,r);c.fillStyle=col;c.fill();};
      c.shadowColor=ego?"#39f6c08f":"#0006";c.shadowBlur=ego?12:4;
      rect(-2.31,-.94,4.62,1.88,.46,paint);c.shadowBlur=0;
      rect(-1.65,-.8,3.1,1.6,.38,"#132c3b");rect(-1.03,-.65,1.63,1.30,.21,paint);
      for(const t of [-.68,.38]){
        rect(2.01,t,.16,.3,.05,"#fff");rect(-2.25,t,.22,.3,.04,ego&&f.pedal<-.02?"#ff3724":"#d96641");
      }
      if(ego){
        c.strokeStyle=paint;c.lineWidth=.14;c.beginPath();c.moveTo(2.85,-.4);c.lineTo(3.32,0);c.lineTo(2.85,.4);c.stroke();
      }
      c.restore();
      if(!ego&&unit>6){c.fillStyle="#e2f1f8";c.textAlign="center";c.font="10px Segoe UI,sans-serif";c.fillText("#"+num,x,y(off)-unit-1);}
    }
    c.save(); c.beginPath(); c.rect(28,0,w-28,h); c.clip();
    f.cars.forEach(([ds,d],k)=>car(x0+ds*unit,d,false,k+1));car(x0,f.d,true,0);
    c.restore();c.font="11px Segoe UI,sans-serif";c.fillStyle="#deebf3";c.textAlign="left";
    for(let i=0;i<3;i++)c.fillText("L"+(i+1),8,y(-3.5*i)+4);
  }
  let graph;
  function paintChart(){
    const {ctx:c,w,h}=canvas("chart");
    if(!w||!h)return;
    const frames=trace.frames,end=frames.length-1;
    const x=i=>22+(w-28)*i/Math.max(1,end);
    if(!graph||graph.w!==w||graph.h!==h){
      const top=Math.max(10,Math.ceil(frames.reduce((m,f)=>Math.max(m,f.v,f.goal_v),0)*.36)*10);
      const y=v=>h-8-(h-17)*(v*3.6/top);
      c.fillStyle="#5b7483";c.font="10px Segoe UI,sans-serif";c.textAlign="left";
      for(const v of [0,top/2,top]){
        const py=y(v/3.6);c.fillText(v,0,py+3);c.fillStyle="#dce8eb";c.fillRect(22,py,w-28,.8);c.fillStyle="#5b7483";
      }
      for(const key of ["goal_v","v"]){
        c.strokeStyle=key==="v"?"#008a77":"#c18332";c.lineWidth=key==="v"?2:1.4;
        c.setLineDash(key==="v"?[]:[5,3]);c.beginPath();
        frames.forEach((f,i)=>c.lineTo(x(i),y(f[key])));c.stroke();
      }
      c.setLineDash([]);
      const img=document.createElement("canvas"); img.width=c.canvas.width;img.height=c.canvas.height;
      img.getContext("2d").drawImage(c.canvas,0,0);graph={img,w,h,y};
    } else c.drawImage(graph.img,0,0,w,h);
    c.fillStyle="#264a68";c.fillRect(x(at),1,1,h-6);c.beginPath();c.arc(x(at),graph.y(frames[at].v),3.4,0,2*Math.PI);c.fill();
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
  new ResizeObserver(paint).observe($("road"));
  function showRecord(record,start=0,label="样例"){
    trace=record;graph=null;marks=new Map();$("trace").hidden=false;
    text("scene",names[record.request.scene]);text("source",label+" · "+record.version+" · "+(record.request.km?record.request.km+" km":"短程")+" · "+record.request.seed);
    $("seek").max=record.frames.length-1;
    const events=$("events");events.replaceChildren();events.scrollTop=0;
    for (const f of record.frames)for(const message of f.events){
      const b=button("",()=>goto(f.i),"");
      b.append(node("span",time(f.i)),document.createTextNode(message));events.append(b);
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
      block.replaceChildren(node("h3","行程统计"));
      if(user)block.append(node("p","当前文件 · "+filenames[Number(key.at(-1))]));
      block.append(node("p",reportLine(d)));
      if(m.traffic?.thirds?.length===3){
        table(block,[["周车交互","前段","中段","后段"],["平均近车数",...m.traffic.thirds.map(t=>fmt(t.near_mean,2))],
          ["完整换道次数",...m.traffic.thirds.map(t=>t.moves)]]);
        if(!Object.values(m.traffic.coverage).every(Boolean))block.append(node("p","中后段交互覆盖不足。请另记为场景局限。"));
      }
      if(user&&extra.length===2){
        const [a,b]=extra;
        const same=["scene","km","seed"].every(k=>a.request[k]===b.request[k]);
        block.append(node("h3","两份导入记录"),node("p",same?"场景、路线长度和种子一致。还需核对规划器、周车行为与实验参数。":"场景、路线长度或种子不同，不能把结果差异单独归于规划器。"));
        block.append(node("p","A · "+filenames[0]+" · "+reportLine(a)),node("p","B · "+filenames[1]+" · "+reportLine(b)));compareTable(a,b);
      }
      const form=node("form","");
      form.innerHTML='<h3>这段行程完成了几次变道？</h3><div class="row"><input type="number" min="0" step="1" aria-label="完成变道次数" required><span>次</span></div>'+
        '<h3>检查结果是什么？</h3><div class="row"><select aria-label="任务判定" required><option value="">请选择</option><option value="pass">通过</option><option value="fail">未通过</option></select></div>'+
        '<h3>留下一条证据和一个局限</h3><textarea aria-label="我的观察" required maxlength="600" placeholder="写下一个时刻、事件或指标，再说说它不能证明什么。"></textarea>'+
        '<div class="row"><button class="solid">核对记录</button></div>';
      form.onsubmit=e=>{
        e.preventDefault();
        const ok=form.querySelector("input").valueAsNumber===m.changes&&form.querySelector("select").value===(m.ok?"pass":"fail");
        const note=form.querySelector("textarea").value.trim();
        if(!ok)return feedback(false,"对照行程统计。周车进入车道、自车开始变道，都不能直接算作自车完成变道。");
        if(!note)return feedback(false,"请把你观察到的现象记下来。");
        reportMemo=(user&&extra.length===2?"A · "+reportLine(extra[0])+"\nB · "+reportLine(extra[1])+"\n本次核对 "+"AB"[Number(key.at(-1))]:reportLine(d))+"\n"+note;
        feedback(true,"次数与任务判定均已核对。文字笔记留给你自行复核。请立即导出学习记录，刷新仅保留通过进度。");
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
        prompt("找到主动制动",`<ol><li>点道路下方的播放按钮，观察青绿色自车。也可以直接跳到事件。</li>
          <li>在“事件回看”中点击 <b>主动制动</b>，看车速和踏板指令有什么变化。</li></ol>
          <div class="tip">想自己运行？打开 Studio，选择复合交互、短程、P 和种子 2026，点击“开始仿真”。</div>`);
        onSeek=n=>{
          if(n===98) feedback(true,"定位到第 98 帧，9.8 秒。车速约 30.0 km/h，目标降至 28.1 km/h。制动指令约 0.025，车仍在向前走。");
          else if(marks.has(n))feedback(false,"这是另一条事件。先找“主动制动”，再点它对应的时间。");
        };
        more("如何打开 Windows 版？",'<p>下载 <a href="'+release+'" target="_blank" rel="noopener">Windows x64 便携包</a>，完整解压。双击 AutoDrive.exe，在浏览器打开的驾驶页找到“仿真设置”。保留终端窗口。顶部“使用指南”列出了运行、导出和退出步骤。</p>');
        more("找不到事件？","<p>本页的事件区可以滚动。找到 0:09.8，点击即可暂停并定位。绿色曲线表示实测速度，金色虚线表示目标速度。</p>");
        more("在 Studio 保存第一份记录","<p>仿真结束后，打开“行程统计”查看结果，再点“下载数据”。保存 JSON，留到最后一课。终端窗口需要保持开启。</p>");
        break;
      case 1:
        prompt("区分三个阶段","<p>在“拥堵启停”中依次点选主动制动、停车等待和恢复起步。对照速度曲线，数一数有几段停车后重新起步的过程。</p>");
        choice("一共完成几轮跟停与起步？",[["1 轮","查看后面的两段停车记录。"],["3 轮"],["9 轮","每轮有多条阶段变化记录。请以停车和恢复起步配对计数。"]],1,
          "三次停车等待发生在 9.3、25.9、42.7 秒，分别于 13.7、30.7、48.2 秒进入恢复起步阶段。");
        more("为什么起步时还有制动？","<p>阶段代表当前决策，踏板指令还要平滑过渡，车辆也需要响应时间。用逐帧按钮查看速度何时真正升高。工程评价还会另行检查低速持续时间。</p>");
        break;
      case 2:
        prompt("对齐同一辆周车","<p>在连续切入样例中，找到第一次“前方切入风险”，再找到“周车 1 进入 L2”。以第二个时刻减去第一个时刻。</p>");
        numberCheck("提示提前了多少秒？","秒",.8,.01,"第 26 帧到第 34 帧相差 8 帧。10 Hz 记录对应 0.8 秒。“周车 1 趋向 L2”在第 23 帧就已显示，比风险事件早 3 帧。","把两条记录的帧号相减，再除以 10。注意周车编号。");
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
        table(block,rows);
        block.insertAdjacentHTML("beforeend",'<h3>自己复现</h3><p>先跑 P，下载并重命名为 P.json。保持场景、长度和种子不变，改选 R 再下载 R.json。用“导入回放”同时选择两份文件。</p><p><a href="https://github.com/clonetimer/autodrive/actions/runs/52478070542" target="_blank" rel="noopener">查看这组数据的构建记录 ↗</a></p>');
        prompt("先弄清改了什么","<p>P 是默认版。Q 加入意图辨识实验。R 短程沿用 Q，5 公里及以上同时调整周车行为和自车规划。</p>");
        choice("从这两次运行能得出什么？",[["R 的规划一定更高效","两组末帧时间相同，且 R 还改变了交通行为。"],["R 的长程改动没有作用","相近的总指标不能证明逐帧行为完全一致。"],["两组均通过，无法单独归因于规划器"]],2,
          "末段平均近车数略有不同。若要单独看规划器贡献，需要在代码实验里固定同一套周车逻辑，并跨多个种子重复。");
        more("为什么不选短程？","<p>短程不能触发 R 的长路特性。周车交互按里程三等分，平均近车数统计纵向距离小于 60 米的车辆。它表示附近有多少车，不能直接代表驾驶质量。</p>");
        break;
      }
      case 5:{
        const f=data.mixed.frames[109];
        block.hidden=false;block.innerHTML='<h3>固定观察点 · 第 109 帧</h3><pre>i = 109      v = '+fmt(f.v,4)+' m/s\nd = −3.5 m   cars[1] = [16.164, −3.509, 1.267]</pre><p>周车 #2 与自车横向位置接近，位于前方 16.164 米。数组第三项为该车速度，单位 m/s。</p>';
        prompt("算出闭合时间","<p>先保留纵向距离为正、横向相差小于 2.2 米的车辆，再选最近的一辆。第 109 帧选中周车 #2。</p><p>估算净空为 16.164 − 5 米。闭合速度为 5.0925 − 1.267 米/秒。把净空除以闭合速度，保留两位小数。</p>");
        numberCheck("保持速度不变，多久用完净空？","秒",2.92,.011,"约 2.92 秒。前车还在运动，不能直接用自车速度做除数。","估算净空为 11.164 米，速度差约为 3.826 米/秒。请使用同一套单位。");
        more("速度差不为正怎么办？","<p>净空为正且速度差不为正时，按当前匀速假设不会追近。这个简化模型不预测急刹、横向切入和弯道投影误差。</p>");
        break;
      }
      case 6:{
        prompt("只改提示阈值","<p>规则 A 在估算闭合时间不超过 2.5 秒时提示。拖动滑块，把 B 调到 3.0 秒，再比较首次提示时刻。</p>"+
          '<label for="threshold">B 的阈值　<b id="seconds"></b></label><div class="row"><input type="range" id="threshold" min="1" max="5" step="0.1" value="2.5"></div>');
        block.hidden=false;
        const recalc=()=>{
          const b=$("threshold").valueAsNumber;
          text("seconds",fmt(b)+" 秒");
          block.innerHTML='<h3>同一回放上的两条规则</h3>';
          const aHits=hits(trace,2.5),bHits=hits(trace,b);
          const result=(s,n)=>[s,n.length?time(n[0]):"未触发",n.length];
          table(block,[["阈值","首次提示","提示帧数"],result("A · 2.5 s",aHits),result("B · "+fmt(b)+" s",bHits)]);
          const row=node("div","","row");
          if(aHits.length)row.append(button("定位 A",()=>goto(aHits[0])));
          if(bHits.length)row.append(button("定位 B",()=>goto(bHits[0])));
          block.append(row);
          block.append(node("pre","if gap <= 0:\n    return True\nreturn closing > 0 and gap / closing <= "+fmt(b)));
          text("shift","B 设为 3.0 秒后，首次提示提前几秒？");
        };
        $("threshold").oninput=recalc;
        numberCheck("提前量","秒",.3,.01,"首次提示从 11.2 秒提前到 10.9 秒，命中帧数从 3 增至 11。原车 9.8 秒已经进入主动制动阶段，离线提示没有改变驾驶行为。","用两次首次提示的时刻相减。阈值变化量和触发时刻变化量可能不同。");
        $("lesson").querySelector("h3").id="shift";
        const form=$("lesson").querySelector("form"),grade=form.onsubmit;
        form.onsubmit=e=>{e.preventDefault();if($("threshold").valueAsNumber!==3)return feedback(false,"先把 B 调到 3.0 秒，键盘方向键每次调整 0.1 秒。");grade(e);};
        recalc();
        more("用 Python 重算","<p>下载实验包并解压，在 01-alert 目录打开 PowerShell。将路径改为含有 AutoDrive.exe 的实际文件夹。把 B 改成 4 秒，检查是否在第 107 帧首次出现提示。</p><pre>&amp; 'D:\\AutoDrive\\runtime\\python.exe' -B .\\closing_lab.py .\\drive.json --b 4</pre><p>打开 closing_lab.py，读 nearest_front 和 closing_time，再运行同目录的 10 个测试。</p>");
        break;
      }
      case 7:{
        block.hidden=false;
        block.innerHTML="<h2>巡航速度实验</h2><p>同一 P 版短程复合交互，种子 2026。A 为 10 m/s，B 为 9 m/s。两次均重新运行 MetaDrive。</p>";
        const a=data.mixed,b=data.slower;
        compareTable(a,b);
        const row=node("div","","row");
        const show=(d,k)=>{showRecord(d,0,k);for(const [i,btn] of [...row.children].entries())btn.classList.toggle("selected",i===(k==="A"?0:1));};
        row.append(button("回看 A 组",()=>show(a,"A")),button("回看 B 组",()=>show(b,"B")));block.append(row);
        block.insertAdjacentHTML("beforeend","<pre>B_DESIRED = 9.0\n\nclass Trial(simulation.ShortPlanner):\n    @classmethod\n    def from_map(cls, route):\n        return super().from_map(route, desired=B_DESIRED)</pre><p>下载实验包，打开 02-cruise。把 cruise_lab.py 顶部的 9.0 改为 9.5，换一个新输出目录，再运行并比较。</p>");
        prompt("让改动影响下一帧","<p>规划器根据观测生成目标与控制指令，仿真器更新车辆位置，下一帧再重新规划。两组首帧实测车速相同，目标速度已经不同。</p>");
        choice("这次降低巡航目标，结果如何？",[["耗时增加，最小净空也增大","再看净空一行，比较小数点后三位。"],["多用 3.2 秒，最小净空略小"],["两组都通过，说明轨迹一样","查看末帧时间和两组车速曲线。"]],1,"最小净空从 5.054 米降到 5.028 米。只有一次配对实验，尚不足以推荐降低巡航速度。");
        more("在自己的电脑上做闭环实验","<p>在 02-cruise 目录打开 PowerShell，修改下方根目录后执行。脚本创建新结果，不修改 Studio 文件。输出目录不能已存在。</p><pre>$root = 'D:\\AutoDrive'\n&amp; \"$root\\runtime\\python.exe\" -I -B .\\cruise_lab.py --studio \"$root\\studio\" --out .\\run-01</pre><p>使用“导入回放”查看 A 或 B 下的 drive.json。同名文件可先分别复制成 A.json 和 B.json，再一起导入。</p>");
        more("规划决策在源码的哪里？",'<p><a target="_blank" rel="noopener" href="'+source+'simulation.py">simulation.py</a> 的 planner_class 选规划器，drive 里 plan.frame 计算控制，env.step 执行转向与踏板。<a target="_blank" rel="noopener" href="'+source+'runner.py">runner.py</a> 负责记录，<a target="_blank" rel="noopener" href="'+source+'score_f23.py">score_f23.py</a> 单独计算评价。</p>');
        break;
      }
      case 8:completion();break;
    }
  }
  function open(i,focus=true){
    pause();onSeek=null;chapter=i;trace=null;document.body.dataset.lesson=String(i+1);$("response").hidden=true;
    $("notice").hidden=true;
    text("unit","第 "+pad(i+1)+" 课　/　"+groups[Math.floor(i/3)]);
    text("title",chapters[i][0]);text("lead",chapters[i][1]);
    $("extras").replaceChildren();block.replaceChildren();block.hidden=true;
    $("trace").hidden=true;$("previous").disabled=i===0;
    if(chapters[i][2])showRecord(data[chapters[i][2]],chapters[i][3]);
    exercise(i);progress();$("directory").open=!mobile.matches;
    if(focus){$("title").focus({preventScroll:true});window.scrollTo(0,0);}
  }
  function exportNotes(){
    const outline=chapters.map((item,i)=>"- ["+(done.has(i)?"x":" ")+"] "+pad(i+1)+" "+item[0]);
    download("AutoDrive-study.md",["# AutoDrive 智驾开发课","",...outline,"","## 本次验收笔记","",reportMemo||"尚未填写验收笔记。","","记录仅供仿真教学。"].join("\n"),"text/markdown;charset=utf-8");
  }
  function validate(d){
    const r=d?.request,m=d?.metrics,fs=d?.frames;
    if(!r||r.seed<1||r.seed>999999||!Object.hasOwn(names,r.scene)||![0,5,7.5,10].includes(r.km)||!Number.isInteger(r.seed)||
        !["R2.3-P","R2.3-Q","R2.3-R"].includes(d.version)||d.version!=="R2.3-"+(r.planner??"P")||
        !Array.isArray(fs)||!fs.length||fs.length>25001||m?.frames!==fs.length||
        typeof m.ok!=="boolean"||!m.checks||typeof m.checks!=="object"||Array.isArray(m.checks)||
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
  $("notes").onclick=exportNotes;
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
    open(chapter,false);
  }catch(e){
    text("load","未能打开本地课程。请将 HTML 完整下载后用新版 Edge 或 Chrome 打开。");
    $("load").hidden=false;console.error(e);
  }
})();
