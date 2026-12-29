"use strict";
(() => {
  // All inputs come from the built-in teaching cases. Nothing runs in the simulator.
  const fixed=(n,places=1)=>n.toFixed(places).replace(/^-0(\.0+)?$/,"0$1");
  function experiment(chapter,data,nearest){
    const {mixed,queue,weave,navigate,windows,slower}=data;
    const event=(record,name)=>record.frames.find(f=>f.events.some(s=>s.startsWith(name))).i;
    const seconds=n=>fixed(n/10)+" 秒";
    const frame=n=>"第 "+n+" 帧";
    switch(chapter){
      case 0:{
        const start=event(mixed,"主动制动");
        return {
          question:"复合交互中，开始制动半秒后，车停了吗？",
          guess:["已经停下","仍在行驶"],answer:1,
          why:"制动指令先变，车速要经过一段时间才会降下来。",
          axis:"制动后经过",range:[0,event(mixed,"停车等待")-start],start:0,trial:5,label:seconds,
          metric:"实际车速",unit:"km/h",read:n=>mixed.frames[start+n].v*3.6,
          formula:n=>frame(start+n)+"，"+fixed(mixed.frames[start+n].v,4)+" m/s × 3.6",
          test:["若改成 2 倍速播放，第 103 帧的车速会变吗？","会翻倍","不会",1,"倍速只改变观看时长。车速来自同一帧记录。"]
        };
      }
      case 1:{
        const start=event(queue,"恢复起步");
        const first=n=>queue.frames.find(f=>f.i>=start&&f.v>=n/10).i;
        return {
          question:"拥堵启停中，把起步判据从车速达到 0.1 改为 1.0 m/s，首次达标会怎样？",
          guess:["更晚","更早"],answer:0,
          why:"首次恢复起步在第 "+start+" 帧。这里只改读数门槛，保持原有速度曲线。",
          axis:"起步速度门槛",range:[1,20],start:1,trial:10,label:n=>fixed(n/10)+" m/s",
          metric:"从指令到达标",unit:"秒",read:n=>(first(n)-start)/10,
          formula:n=>"（"+first(n)+" − "+start+"）帧 ÷ 10 帧/秒",
          test:["另一段在第 307 帧发出起步指令，第 321 帧达标，间隔多久？","1.4 秒","1.5 秒",0,"两帧相隔 14 个采样间隔，起点不算一个间隔。"]
        };
      }
      case 2:{
        const risk=event(weave,"前方切入风险"),enter=event(weave,"周车 1 进入");
        return {
          question:"连续切入中，假设风险消息晚到 0.3 秒，收到时周车 1 已进入 L2 吗？",
          guess:["已进入","还没有"],answer:1,
          why:"风险记在第 "+risk+" 帧，进入记在第 "+enter+" 帧。只推迟消息，提前量为负时消息到得更晚。",
          axis:"假设的延迟",range:[0,12],start:0,trial:3,label:seconds,
          metric:"收到时的提前量",unit:"秒",read:n=>(enter-risk-n)/10,
          formula:n=>"（"+enter+" − "+risk+" − "+n+"）帧 ÷ 10 帧/秒",
          test:["周车 2 的风险在第 61 帧，进入在第 69 帧。延迟 9 帧还有提前量吗？","还剩 0.1 秒","晚到 0.1 秒",1,"第 70 帧才收到，晚了 1 帧。"]
        };
      }
      case 3:{
        const end=event(navigate,"完成变道");
        const first=n=>navigate.frames.find(f=>Math.abs(f.d)<=n/100).i;
        return {
          question:"第一次向 L1 变道时，放宽到距车道中心 50 厘米，能更早达标吗？",
          guess:["能","不能"],answer:0,
          why:"只检查横向位置首次达标的时刻。自车还可能摆动，回放到第 "+end+" 帧才记录完成。",
          axis:"允许偏离中心",range:[1,100],start:10,trial:50,label:n=>n+" 厘米",
          metric:"比完成事件早",unit:"秒",read:n=>(end-first(n))/10,
          formula:n=>"（"+end+" − "+first(n)+"）帧 ÷ 10 帧/秒",
          test:["若下一帧又超出范围，单帧达标能证明已经回稳吗？","不能","能",0,"还要查连续多帧的位置和转向变化，并核对完成事件。"]
        };
      }
      case 4:{
        const mean=(index,n)=>fixed(windows[index].traffic.thirds[2].near_mean,n);
        return {
          question:"5 公里末段，P 和 R 的平均近车数都显示为 8.40。多显示一位会怎样？",
          guess:["仍相同","能看到差异"],answer:1,
          why:"先把两组数各自四舍五入，再比较屏幕上的读数。R 也改了周车行为，差异不能单独归因于规划器。",
          axis:"显示小数位数",range:[0,5],start:2,trial:3,label:n=>n+" 位",
          metric:"显示值之差 R − P",unit:"辆",digits:5,read:n=>Number(mean(1,n))-Number(mean(0,n)),
          formula:n=>mean(1,n)+" − "+mean(0,n),
          test:["若两次耗时和净空都一致，能断定行驶轨迹相同吗？","能","不能",1,"总量可能掩盖过程差异。还要对齐逐帧的速度、车道与控制指令。"]
        };
      }
      case 5:{
        const {gap,closing}=nearest(mixed.frames[109]);
        return {
          question:"第 109 帧，假设前车快 1 m/s，自车不变，匀速闭合时间会怎样？",
          guess:["变长","变短"],answer:0,
          why:"净空固定为 "+fixed(gap,3)+" 米。前车更快，速度差变小。这里假设之后两车都匀速行驶。",
          axis:"前车额外提速",range:[0,30],start:0,trial:10,label:n=>fixed(n/10)+" m/s",
          metric:"估算闭合时间",unit:"秒",digits:2,read:n=>gap/(closing-n/10),
          formula:n=>fixed(gap,3)+" ÷（"+fixed(closing,4)+" − "+fixed(n/10)+"）",
          test:["若两车同速、净空为正，按此假设多久追上？","0 秒","不会追上",1,"相对速度为零，净空保持不变，不能除以零。"]
        };
      }
      case 6:{
        const hits=mixed.frames.filter(f=>nearest(f)?.seconds<=3).map(f=>f.i);
        const trigger=n=>hits.find((i,k)=>i-hits[k-n+1]===n-1);
        return {
          question:"保持 3 秒阈值，要求连续 3 帧命中再提示，首条提示会怎样？",
          guess:["晚 0.2 秒","晚 0.3 秒"],answer:0,
          why:"第 "+hits[0]+" 帧已算第一次，之后再等 2 帧。这里只复算提示，不改变制动或轨迹。",
          axis:"连续命中要求",range:[1,hits.length],start:1,trial:3,label:n=>n+" 帧",
          metric:"首次提示时刻",unit:"秒",read:n=>trigger(n)/10,
          formula:n=>frame(trigger(n))+"，"+trigger(n)+" ÷ 10",
          test:["换成 2.5 秒阈值，仅 3 帧命中。要求连续 4 帧会发生什么？","不提示","晚一帧提示",0,"总共只有 3 帧满足条件。提高连续性要求可能漏掉短暂信号。"]
        };
      }
      case 7:{
        const speed=(d,n)=>d.frames[n].v;
        return {
          question:"把巡航目标从 10 降到 9 m/s，第 7 秒 B 组一定比 A 组慢吗？",
          guess:["一定慢","不一定"],answer:1,
          why:"比较两次实跑的同一时刻。两组遇到车流后分别调整速度，此时可能已处在不同位置。",
          axis:"行程开始后",range:[0,100],start:20,trial:70,label:seconds,
          metric:"实际车速差 B − A",unit:"m/s",digits:2,read:n=>speed(slower,n)-speed(mixed,n),
          formula:n=>"B 组 "+fixed(speed(slower,n),3)+" − A 组 "+fixed(speed(mixed,n),3),
          test:["想知道目标 9.5 m/s 的实际耗时，应该怎么做？","取 A、B 的平均值","重新跑闭环",1,"改变目标会影响后续位置和周车交互，需要对新参数独立运行。"]
        };
      }
      case 8:{
        const records=["mixed","queue","weave","contest","panic","navigate"].map(k=>data[k].metrics);
        const count=n=>records.filter(m=>m.gap_m>=n/10).length;
        return {
          question:"给六个内置短程样例加一道净空检查，从至少 4.5 米改为 5 米，还有几段达标？",
          guess:["4 段","6 段"],answer:0,
          why:"拥堵启停和前车急停的最小净空略低于 5 米。这里只试算额外条件，不修改原任务结论，也不含导入文件。",
          axis:"假设的最低净空",range:[45,110],start:45,trial:50,label:n=>fixed(n/10)+" 米",
          metric:"达标样例占比",unit:"%",deltaUnit:"个百分点",read:n=>count(n)/records.length*100,
          formula:n=>count(n)+" 段 ÷ "+records.length+" 段 × 100%",
          test:["按这六段样例选好阈值，还能把它们当独立盲测吗？","不能","可以",0,"调参已用过这些记录。先固定规则，再用未参与选参的新场景和种子验收。"]
        };
      }
    }
  }

  function node(tag,cls="",label=""){
    const el=document.createElement(tag);
    el.className=cls; el.textContent=label;
    return el;
  }
  function quiz(cls,question,choices,correct,reason,reveal){
    const group=node("section",cls), row=node("div","iq-options"), message=node("p");
    message.setAttribute("role","status");
    group.append(node("h3","",question),row,message);
    choices.forEach((label,i)=>{
      const btn=node("button","outline",label);
      btn.setAttribute("aria-pressed","false");
      if(i!==correct)btn.classList.add("iq-retry");
      btn.onclick=()=>{
        for(const choice of row.children)choice.setAttribute("aria-pressed",String(choice===btn));
        message.textContent=(i===correct?"答对了。":"再想一想。")+reason;
        if(reveal)reveal();
      };
      row.append(btn);
    });
    return group;
  }

  window.renderInquiry=(root,chapter,data,nearest)=>{
    const spec=experiment(chapter,data,nearest),[lo,hi]=spec.range;
    const box=node("div","inquiry"), lab=node("div","iq-lab");
    const ask=quiz("iq-predict",spec.question,spec.guess,spec.answer,spec.why,()=>{lab.hidden=false;});
    lab.hidden=true;
    const control=node("label","iq-control",spec.axis), current=node("b"), slider=node("input");
    slider.type="range"; slider.min=lo; slider.max=hi; slider.value=spec.trial;
    slider.setAttribute("aria-label",spec.axis);
    control.append(current,slider);

    const digits=spec.digits??1, format=v=>fixed(v,digits);
    const values=Array.from({length:hi-lo+1},(_,i)=>spec.read(lo+i));
    const min=Math.min(...values),max=Math.max(...values);
    const x=n=>100*(n-lo)/(hi-lo), y=v=>100-100*(v-min)/(max-min||1);
    const plot=node("div","iq-plot");
    // SVG coordinates are percentages. Symbols stay round at any viewport width.
    const path=values.map((v,i)=>[x(lo+i),y(v)].join(",")).join(" ");
    plot.innerHTML='<svg aria-hidden="true" width="100%" height="100%">'+
      '<svg viewBox="0 0 100 100" preserveAspectRatio="none" overflow="visible">'+
      (min<0&&max>0?'<line x2="100" y1="'+y(0)+'" y2="'+y(0)+'" vector-effect="non-scaling-stroke"/>':"")+
      '<polyline vector-effect="non-scaling-stroke" points="'+path+'"/></svg>'+
      '<circle r="6"/><circle r="4"/></svg>';
    const dots=plot.querySelectorAll("circle");
    const axis=node("div","iq-axis");axis.append(node("span","",format(max)),node("span","",format(min)));
    const graph=node("div","iq-graph");
    graph.append(axis,plot,node("span","",spec.label(lo)),node("span","",spec.label(hi)));
    const panel=node("section","iq-panel"), formula=node("div","iq-formula"), base=node("span","iq-base");
    const delta=node("b","iq-delta"), head=node("div","iq-head"), comparison=node("div","iq-compare");
    base.setAttribute("role","status");
    const info=node("button","iq-info"),value=node("strong","iq-value");
    info.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v.1M12 11v5"/></svg>';
    info.title="计算过程与读图说明";
    info.setAttribute("aria-label",info.title);
    info.setAttribute("aria-expanded","false");
    const detail=node("div","iq-detail");
    detail.id="iq-detail";detail.hidden=true;
    info.setAttribute("aria-controls",detail.id);
    info.onclick=()=>{
      detail.hidden=!detail.hidden;
      info.setAttribute("aria-expanded",String(!detail.hidden));
    };
    detail.append(formula,node("div","","青绿色为当前值，灰色为对照值。拖动滑块只改变本次推演。"));
    head.append(node("span","",spec.metric),value,info,delta);
    const pin=node("button","outline iq-pin","固定为对照"), reset=node("button","text","恢复示例");
    comparison.append(base,pin,reset);
    panel.append(head,detail,graph,control,comparison);
    let ref=spec.start;
    function update(){
      const n=slider.valueAsNumber,a=values[ref-lo],b=values[n-lo];
      current.textContent=spec.label(n);
      slider.setAttribute("aria-valuetext",spec.label(n)+"，"+spec.metric+" "+format(b)+" "+spec.unit);
      dots.forEach((dot,i)=>{
        dot.setAttribute("cx",x(i?n:ref)+"%");dot.setAttribute("cy",y(i?b:a)+"%");
      });
      value.textContent=format(b)+" "+spec.unit;
      formula.textContent=spec.formula(n)+" ≈ "+format(b)+" "+spec.unit;
      base.textContent="对照 "+spec.label(ref)+" · "+format(a)+" "+spec.unit;
      delta.textContent="较对照 "+(b>a?"+":"")+format(b-a)+" "+(spec.deltaUnit||spec.unit);
    }
    slider.oninput=update;
    pin.onclick=()=>{ref=slider.valueAsNumber;update();};
    reset.onclick=()=>{ref=spec.start;slider.value=spec.trial;update();};
    update();
    const [q,a,b,key,reason]=spec.test;
    lab.append(panel,quiz("iq-transfer",q,[a,b],key,reason));
    box.append(ask,lab);root.replaceChildren(box);
  };
})();
