"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const names = Object.fromEntries([...$("scene").options].map(o => [o.value, o.text]));
  const notes = {
    mixed: "两车先后切入，随后前车急停。观察跟停、起步与导航变道。",
    weave: "前方两车从不同方向连续并入，观察自车如何预留空间。",
    contest: "左右车辆短时间内同时争抢车道，观察自车制动和让行。",
    panic: "前车突然刹停，观察自车制动时机、停车距离与恢复行驶。",
    queue: "车队交替停车和起步，观察自车是否稳稳停住、及时跟上。",
    navigate: "前车缓行，观察自车如何超越慢车并按导航进入目标车道。"
  };
  const phases = {
    hold:"停车保持", follow:"跟随前车", launch:"起步", cruise:"自主巡航", brake:"制动",
    nav:"导航变道", cutin:"应对切入", abort:"撤销变道", gap:"寻找间隙", lane:"调整车道",
    clear:"自主巡航", yield:"减速让行", prepare:"准备变道", change:"正在变道", stop:"停车",
    curve:"弯道行驶", merge:"汇入车流", recover:"回稳", wait:"等待时机"
  };
  const states = {running:"仿真中", complete:"已完成", failed:"运行失败", cancelled:"已停止"};
  const lane = n => Number.isInteger(n) && n >= 0 ? "L" + (n + 1) : "—";
  const fixed = (v, n = 1) => Number.isFinite(v) ? v.toFixed(n) : "—";
  const formatTime = tick => Math.floor(tick/600) + ":" + String(Math.floor(tick/10)%60).padStart(2,"0");
  const formatDate = date => new Date(date).toLocaleString("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false
  });
  const idle = () => ({status: "", frames: []});
  let token = "", active = null, id = null, job = idle(), history = [];
  let pending = false, connected = false, playing = false, follow = false, current = 0;
  let requestNumber = 0, refreshTimer = 0, readTimer = 0, lastDrawn = -1;
  const road = $("road"), ctx = road.getContext("2d");
  let curve = stationMap([[0,32,0],[32,120,1/100]]);
  const previewMap = stationMap([[0,24,0],[24,120,1/90]]);
  const example = {
    s:0, d:-3.5, yaw:0,
    cars:[[-14,-7], [-9,0], [21,0], [30,-7], [38,-3.5]]
  };

  async function api(url, data) {
    const opts = data === undefined ? {} : {
      method:"POST", headers:{"X-Studio-Token":token,"Content-Type":"application/json"},
      body:JSON.stringify(data)
    };
    const response = await fetch(url,{...opts,cache:"no-store"});
    const result = await response.json();
    if (!response.ok) throw Error(result.error || "请求未成功，请刷新后重试。");
    return result;
  }

  function message(text = "") {
    $("alert").textContent = text;
    $("alert").hidden = !text;
  }

  function placeholder(box, text) {
    const p = document.createElement("p");
    p.className = "empty";
    p.textContent = text;
    box.replaceChildren(p);
  }

  for (const button of document.querySelectorAll(".help")) {
    const dialog = $(button.getAttribute("aria-controls"));
    button.onclick = () => dialog.showModal();
    dialog.querySelector(".close").onclick = () => dialog.close();
    dialog.onclick = e => {
      if (e.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      if (e.clientX < rect.left || e.clientX > rect.right ||
          e.clientY < rect.top || e.clientY > rect.bottom) dialog.close();
    };
  }

  function showSummary(visible) {
    $("summary").hidden = !visible;
    $("events").hidden = visible;
    $("eventView").setAttribute("aria-pressed", String(!visible));
    $("summaryView").setAttribute("aria-pressed", String(visible));
  }
  $("eventView").onclick = () => showSummary(false);
  $("summaryView").onclick = () => showSummary(true);

  function settingsChanged() {
    $("sceneName").textContent = names[$("scene").value];
    $("guide").textContent = notes[$("scene").value];
    if (!id) $("heading").textContent = names[$("scene").value];
    controls();
  }

  function controls() {
    const driving = active && id === active && job.status === "running";
    $("connection").textContent = connected ? "本地已连接" : "连接中";
    $("connection").classList.toggle("online", connected);
    $("fields").disabled = pending || Boolean(active);
    $("run").hidden = !!driving;
    $("run").disabled = pending || !connected || Boolean(active);
    $("stop").hidden = !driving;
    $("stop").disabled = pending;
    const short = $("config").elements.km.value === "0";
    const version = $("planner").value;
    const info = version === "R"
      ? short ? "R 的短程与 Q 相同。选择 5 公里或更长路线可体验持续车流和并线规划。" : "R 同时调整周车行为与自车规划。"
      : version === "Q" ? "Q 用于验证周车意图辨识。" : "P 是当前已发布的默认版本。";
    $("hint").textContent = info + (short ? "短程适合快速体验。" : "长距离仿真耗时较长，可随时停止。");
    $("busy").hidden = !active || !!driving;
    $("latest").hidden = job.status !== "running";
    $("latest").setAttribute("aria-pressed", String(follow));
    $("latest").disabled = $("slider").disabled = $("play").disabled = $("home").disabled = !job.frames.length;
    const playLabel = playing || follow ? "暂停" : "播放";
    $("play").classList.toggle("playing", playing || follow);
    $("play").title = playLabel;
    $("play").setAttribute("aria-label",playLabel);
    $("download").hidden = job.status !== "complete";
    if (!$("download").hidden) $("download").href = "/download/" + encodeURIComponent(id) + "/drive.json";
  }

  function listHistory() {
    const box = $("history");
    box.replaceChildren();
    for (const item of history) {
      const b = document.createElement("button");
      const desc = document.createElement("span");
      const time = document.createElement("small");
      const status = document.createElement("em");
      desc.textContent = (names[item.scene] || "自主驾驶") + (item.lineage ? " · " + item.lineage : "");
      time.textContent = formatDate(item.started);
      desc.append(time);
      status.textContent = states[item.status] || "等待中";
      status.dataset.state = item.status;
      b.append(desc,status);
      b.setAttribute("aria-current", String(item.id === id));
      b.disabled = pending || Boolean(active && active !== item.id);
      b.onclick = () => selectRun(item.id,item.status === "running");
      box.append(b);
    }
    if (!history.length) placeholder(box,"暂无记录");
  }

  async function refresh(restore = false) {
    clearTimeout(refreshTimer);
    const seq = ++requestNumber;
    try {
      const state = await api("/api/state");
      if (seq !== requestNumber || pending) return;
      if (!connected) message();
      token = state.token;
      connected = true;
      active = state.active;
      history = state.history.filter(item => item.kind === "drive");
      const recent = history.find(item => item.id === active) || (restore && history.find(item => item.status === "complete"));
      if (recent && recent.id !== id) selectRun(recent.id, recent.status === "running");
      else listHistory();
    } catch (error) {
      if (seq === requestNumber) {
        connected = false;
        message("无法连接本地工作台，请确认服务正在运行，或按刷新重试。");
      }
    } finally {
      controls();
      if (seq === requestNumber && !pending && (!connected || active)) refreshTimer = setTimeout(refresh,3000);
    }
  }

  async function submit(action, data) {
    clearTimeout(refreshTimer);
    requestNumber++;
    pending = true;
    message();
    controls();
    listHistory();
    try {
      const result = await api("/api/" + action, data);
      if (action === "drive") {
        active = result.id;
        selectRun(result.id,true,data);
      } else {
        active = null;
        pause();
        if (id) selectRun(id,false);
      }
    } catch (error) {
      message(error.message);
    } finally {
      pending = false;
      controls();
      refresh();
    }
  }

  function selectRun(nextId, live, request) {
    clearTimeout(readTimer);
    id = nextId;
    job = {...idle(),status:live ? "running" : "",request};
    current = 0;
    lastDrawn = -1;
    follow = false;
    playing = live;
    message();
    showSummary(false);
    $("events").scrollTop = 0;
    $("summary").replaceChildren();
    $("events").replaceChildren();
    $("eventCount").textContent = "";
    $("slider").max = 0;
    listHistory();
    metadata();
    render(0);
    controls();
    read(job, id);
  }

  async function read(target, selected) {
    try {
      const received = await api("/api/drive/" + encodeURIComponent(selected) + "?after=" + (target.frames.at(-1)?.i ?? -1));
      if (target !== job) return;
      const {frames, ...info} = received;
      Object.assign(job, info);
      if (info.geometry?.length) curve = stationMap(info.geometry);
      if (job.retry) { job.retry = false; message(); }
      if (frames.length) {
        $("events").querySelector(".empty")?.remove();
        const events = document.createDocumentFragment();
        for (const row of frames) {
          if (row.i <= (job.frames.at(-1)?.i ?? -1)) continue;
          const index = job.frames.length;
          job.frames.push(row);
          for (const text of row.events || []) {
            const b = document.createElement("button");
            const time = document.createElement("b");
            time.textContent = formatTime(row.i) + "." + row.i%10;
            const label = document.createElement("span");
            label.textContent = text;
            b.append(time,label);
            b.dataset.frame = index;
            b.onclick = () => {
              seek(index);
              if (matchMedia("(max-width: 850px)").matches) {
                document.querySelector(".driving").scrollIntoView({block:"nearest"});
              }
            };
            events.append(b);
          }
        }
        $("events").append(events);
        $("slider").max = Math.max(0,job.frames.length-1);
        if (follow) current = job.frames.length-1;
      }
      if (job.error) message(job.error);
      if (job.status === "running") readTimer = setTimeout(() => read(target,selected),350);
      else {
        if (selected === active) { active = null; refresh(); }
        if (follow || !job.frames.length) pause();
      }
      metadata();
      render(current);
      controls();
    } catch (error) {
      if (target !== job) return;
      job.retry = true;
      message("读取仿真记录失败。 " + error.message);
      if (job.status === "running") readTimer = setTimeout(() => read(target,selected),1500);
    }
  }

  function metadata() {
    const req = job.request, m = job.metrics;
    const scene = req?.scene || history.find(item => item.id === id)?.scene || $("scene").value;
    $("heading").textContent = names[scene] || "自主驾驶";
    $("context").textContent = req ? (req.km ? req.km+" km" : "短程") + " · 种子 " + req.seed + " · " + (job.version || ("R2.3-" + (req.planner || "P"))) : "";
    if (id) {
      $("status").textContent = m ? (m.ok ? "任务通过" : "未通过") : states[job.status] || "读取中";
      $("status").dataset.state = m ? (m.ok ? "ok" : "warn") : job.status === "failed" ? "warn" : job.status;
    }
    $("summaryView").hidden = !m;
    const warnings = $("warnings");
    warnings.replaceChildren();
    if (m) {
      const summary = $("summary");
      summary.replaceChildren();
      for (const text of [
        "全程 " + fixed(m.distance_m) + " m",
        "最小净空 " + fixed(m.gap_m,2) + " m",
        "变道 " + (m.changes ?? "—") + " 次",
        "横向加速度峰值 " + fixed(m.peak_lateral,2) + " m/s²"
      ]) {
        const item = document.createElement("span");
        item.textContent = text;
        summary.append(item);
      }
      if (job.status === "complete") {
        const review = document.createElement("a");
        review.href = "/learn#review/" + encodeURIComponent(id);
        review.target = "_blank";
        review.rel = "noopener";
        review.textContent = "在开发课中复盘 ↗";
        summary.append(review);
      }
      if (m.traffic) {
        const item = document.createElement("span");
        const {thirds, actors, coverage} = m.traffic;
        const moves = thirds.map(x => x.moves).join(" / ");
        const counts = thirds.map(x => fixed(x.near_mean, 1)).join(" / ");
        item.textContent = `前、中、后段 · 平均近车 ${counts} 辆 · 完整换道 ${moves} 次 · 中后段参与换道 ${actors} 辆`;
        item.className = "coverage";
        summary.append(item);
        if (!Object.values(coverage).every(Boolean)) {
          const label = document.createElement("strong");
          label.textContent = "中后段交互覆盖不足";
          warnings.append(label);
        }
      }
      if (!m.ok) {
        const reasons = {clean:"事故或提前终止",traffic:"周车交互",route:"完成路线",
          tracking:"轨迹跟踪",gap:"车辆净空",settled:"末段回稳",comfort:"舒适性",
          navigation:"导航目标",cutins:"切入次数",contest:"同时抢道",passing:"超越慢车",
          brake:"制动响应",cycles:"跟停起步",launch:"起步时机",retention:"停车保持",continuity:"行驶连续性"};
        const failed = Object.entries(m.checks || {}).filter(([,ok])=>!ok).map(([k])=>reasons[k]||k);
        const label = document.createElement("strong");
        label.textContent = "未通过项目　" + failed.join("、");
        warnings.append(label);
      }
    }
    warnings.hidden = !warnings.childElementCount;
    const count = $("events").querySelectorAll("button").length;
    $("eventCount").textContent = count ? String(count) : "";
    if (!count) placeholder($("events"), "暂无事件");
  }

  // The horizontal axis follows the tangent to the leftmost lane at the ego station.
  function stationMap(parts) {
    const advance = (x,y,h,k,ds) => {
      if (!k) return [x+ds*Math.cos(h), y+ds*Math.sin(h), h];
      const end = h+k*ds;
      return [x+(Math.sin(end)-Math.sin(h))/k, y+(Math.cos(h)-Math.cos(end))/k, end];
    };
    const starts = [];
    let p = [0,0,0];
    for (const [begin,end,k] of parts) {
      starts.push(p);
      p = advance(...p,k,end-begin);
    }
    return (s,d=0) => {
      let j = 0;
      while (j < parts.length-1 && s >= parts[j][1]) j++;
      const [x,y,h] = advance(...starts[j],parts[j][2],s-parts[j][0]);
      return [x-d*Math.sin(h),y+d*Math.cos(h),h];
    };
  }

  function draw(f, preview) {
    const width = road.clientWidth, height = road.clientHeight;
    const density = Math.min(2,window.devicePixelRatio || 1);
    const w = Math.round(width*density), h = Math.round(height*density);
    if (road.width !== w || road.height !== h) { road.width = w; road.height = h; }
    ctx.setTransform(density,0,0,density,0,0);
    ctx.clearRect(0,0,width,height);
    const map = preview ? previewMap : curve;
    const scale = Math.min(height/22,width/(width < 540 ? 47 : 68));
    const [x0,y0,h0] = map(f.s,-3.5), c = Math.cos(h0), s = Math.sin(h0);
    function at(ds,d) {
      const [x,y,h] = map(f.s+ds,d);
      return [width*.37+((x-x0)*c+(y-y0)*s)*scale,
        height*.50+((x-x0)*s-(y-y0)*c)*scale, h0-h];
    }
    ctx.strokeStyle = "#a9e3ed0e";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x=0;x<width;x+=34) {ctx.moveTo(x,0);ctx.lineTo(x,height);}
    for (let y=0;y<height;y+=34) {ctx.moveTo(0,y);ctx.lineTo(width,y);}
    ctx.stroke();
    const back = Math.ceil(width*.5/scale), front = Math.ceil(width*.84/scale);
    function line(d, a, b, begin = true) {
      for (let k=0;k<=Math.abs(b-a);k++) {
        const [x,y] = at(a+Math.sign(b-a)*k,d);
        if (!k && begin) ctx.moveTo(x,y); else ctx.lineTo(x,y);
      }
    }
    function band(offset,half,color) {
      ctx.beginPath();
      line(offset+half,-back,front);line(offset-half,front,-back,false);
      ctx.closePath();ctx.fillStyle=color;ctx.fill();
    }
    function edge(offset,color,size) {
      ctx.beginPath();line(offset,-back,front);
      ctx.strokeStyle=color;ctx.lineWidth=size;ctx.stroke();
    }
    band(-3.5,6.12,"#0b1a26");
    band(-3.5,5.88,"#425562");
    band(-3.5,5.25,"#283c4c");
    band(preview?-3.5:-3.5*f.target,1.71,"#01b7993b");
    edge(1.75,"#bdd3d9",1.6);edge(-8.75,"#bdd3d9",1.6);
    for (let t=Math.floor((f.s-back)/6)*6;t<front+f.s;t+=6) {
      // Start at a fixed world station so the markings move past the ego.
      const a = t - f.s;
      if (a < -back-3 || a > front) continue;
      for (const offset of [-1.75,-5.25]) {
        ctx.beginPath();line(offset,a,a+3);
        ctx.strokeStyle="#a3b4be";ctx.lineWidth=1.45;ctx.stroke();
      }
    }
    if (!preview) {
      ctx.beginPath();
      for (let j=Math.max(0,Math.floor(current)-90);j<=Math.floor(current);j++) {
        const r = job.frames[j], [x,y] = at(r.s-f.s,r.d);
        ctx.lineTo(x,y);
      }
      ctx.lineWidth=2.5;ctx.strokeStyle="#68ebbfaa";ctx.stroke();
    }
    function vehicle(ds,d,speed,index,ego=false) {
      if (ds < -back || ds > front) return;
      const [x,y,rotation] = at(ds,d);
      if (x < -45 || x > width+45 || y < -25 || y > height+25) return;
      ctx.save();
      ctx.translate(x,y);
      ctx.rotate(rotation-(ego ? f.yaw : 0));
      ctx.scale(scale,scale);
      ctx.shadowColor=ego?"#30edbd88":"#061c28a6";ctx.shadowBlur=ego?14:6;ctx.shadowOffsetY=2;
      function shape(x,y,w,h,r,fill) {
        ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.fillStyle=fill;ctx.fill();
      }
      const paint = ego ? "#53efbe" : "#fbb65e";
      const body = ctx.createLinearGradient(0,-.94,0,.94);
      body.addColorStop(0,ego?"#b1ffe6":"#ffdf9c");
      body.addColorStop(.23,paint);
      body.addColorStop(.75,paint);
      body.addColorStop(1,ego?"#17b48d":"#dc853b");
      shape(-2.31,-.94,4.62,1.88,.48,body);
      ctx.shadowColor="transparent";ctx.shadowBlur=0;ctx.shadowOffsetY=0;
      shape(-1.67,-.81,3.05,1.62,.45,"#102634");
      shape(-1.08,-.65,1.62,1.30,.21,body);
      shape(-.03,-.87,.09,1.74,.04,paint);
      for (const y of [-1.05,.83]) shape(.9,y,.19,.22,.08,paint);
      for (const y of [-.72,.41]) {
        shape(1.99,y,.16,.31,.07,"#fff8d5");
        shape(-2.23,y,.16,.31,.07,ego && f.pedal<-.06?"#ff3223":"#e16050");
      }
      if (ego) {
        ctx.beginPath();ctx.moveTo(2.78,-.42);ctx.lineTo(3.26,0);ctx.lineTo(2.78,.42);
        ctx.lineWidth=.15;ctx.strokeStyle=paint;ctx.stroke();
      }
      ctx.restore();
      if (!preview && !ego && scale>10 && y>55 && y<height-45) {
        ctx.font="11px Segoe UI,sans-serif";ctx.fillStyle="#f5fbfd";ctx.textAlign="center";
        ctx.fillText('#' + (index+1) + ' · ' + fixed(speed*3.6,0),x,y-1.05*scale-3);
      }
    }
    f.cars.forEach(([ds,d,v],index) => vehicle(ds,d,v,index));
    vehicle(0,f.d,f.v,0,true);
  }

  function render(index) {
    const i = Math.floor(index), f = job.frames[i];
    if (lastDrawn !== i) {
      for (const button of $("events").querySelectorAll(".current")) button.classList.remove("current");
      if (f?.events?.length) {
        for (const button of $("events").querySelectorAll('[data-frame="' + i + '"]')) button.classList.add("current");
      }
    }
    lastDrawn = f ? i : -1;
    $("slider").value = i;
    const end = Math.max(0,job.frames.length-1);
    $("slider").style.setProperty("--played", (end ? i*100/end : 0) + "%");
    $("time").textContent = formatTime(i) + "." + i%10 + " / " + formatTime(end) + "." + end%10;
    draw(f || example,!f);
    $("phase").textContent = f ? phases[f.phase] || f.phase || "自主驾驶" : "场景示意";
    $("speed").textContent = f ? fixed(f.v*3.6) : "—";
    $("targetSpeed").textContent = f ? fixed(f.goal_v*3.6) : "—";
    $("lane").textContent = f ? lane(f.target) : "—";
    $("steer").textContent = fixed(f?.steer,3);
    $("pedalLabel").textContent = !f ? "纵向指令" : f.pedal<0 ? "制动指令" : "油门指令";
    $("pedal").textContent = f ? fixed(Math.abs(f.pedal),3) : "—";
    $("traffic").textContent = f ? f.cars.length + " 辆" : "";
    let gap = Infinity;
    if (f) for (const [ds,d] of f.cars) if (ds>0 && Math.abs(f.d-d)<2.2) gap = Math.min(gap,ds-5);
    $("gap").textContent = fixed(gap);
    $("nav").textContent = !f ? "三车道 · 俯视" : (job.goal == null ? "自主选道" :
       "导航 " + lane(job.goal) + (job.deadline > f.s ? " · 剩余 " + fixed(job.deadline-f.s,0) + " m" : " · 目标区"));
    const intent = f ? f.intent || "未检测到明显意图变化" : "—";
    $("intent").textContent = intent.replace(/周车 (\d+) 趋向 /g,"#$1 → ");
    $("progress").textContent = f ? fixed(f.s,0) + " / " + fixed(job.length,0) + " m" :
       job.status === "running" ? "正在准备道路与车辆…" : id ? states[job.status] || "读取中…" : "";
  }

  function pause() {
    playing = false;
    follow = false;
    controls();
  }

  function seek(index) {
    if (!job.frames.length) return;
    pause();
    current = Math.max(0,Math.min(index,job.frames.length-1));
    render(current);
  }

  let last = performance.now();
  function animate(now) {
    if (playing && job.frames.length) {
      current = Math.min(current+Math.min(250,now-last)*Number($("rate").value)/100,job.frames.length-1);
      if (Math.floor(current) !== lastDrawn) render(current);
      else if (current < job.frames.length-1) {
        // Interpolate only screen positions between adjacent 10 Hz samples.
        const j = Math.floor(current), a = job.frames[j], b = job.frames[j+1];
        const blend = (u,v) => u + (v-u)*(current-j);
        const cars = a.cars.map(([ds,d,v],k) => {
          const other = b.cars[k];
          if (!other || Math.abs(other[0]-ds)>4) return [ds,d,v];
          return [blend(ds,other[0]),blend(d,other[1]),v];
        });
        draw({...a,s:blend(a.s,b.s),d:blend(a.d,b.d),yaw:blend(a.yaw,b.yaw),cars},false);
      }
      if (current >= job.frames.length-1 && job.status !== "running") seek(current);
    }
    last = now;
    requestAnimationFrame(animate);
  }
  $("slider").oninput = e => seek(Number(e.target.value));
  $("home").onclick = () => seek(0);
  $("latest").onclick = () => { seek(job.frames.length-1); follow = true; controls(); };
  $("play").onclick = () => {
    if (playing || follow) return pause();
    if (current >= job.frames.length-1 && job.status !== "running") seek(0);
    playing = true;
    controls();
  };
  $("config").onchange = settingsChanged;
  $("shuffle").onclick = () => { $("seed").value = 1+Math.floor(Math.random()*999999); };
  $("config").onsubmit = e => {
    e.preventDefault();
    if (active || pending || !connected) return;
    submit("drive", {planner:$("planner").value,scene:$("scene").value,km:Number(e.target.elements.km.value),seed:Number($("seed").value)});
  };
  $("stop").onclick = () => submit("stop",{});
  $("refresh").onclick = () => refresh(true);
  new ResizeObserver(() => render(current)).observe(road);
  settingsChanged();
  metadata();
  listHistory();
  render(0);
  refresh(true);
  requestAnimationFrame(animate);
})();
