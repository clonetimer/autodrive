"use strict";
(() => {
  // Interpret a small, typed expression grammar. Never run the draft as JS or Python.
  // The exported script is printed from the same tree, using only validated leaves.
  const arithmetic = {
    "*": (a,b) => a*b,
    "/": (a,b) => {
      if (b===0) throw Error("计算时除数为零");
      return a/b;
    }
  };
  const comparisons = {
    "<": (a,b) => a<b, ">": (a,b) => a>b, "<=": (a,b) => a<=b,
    ">=": (a,b) => a>=b, "==": (a,b) => a===b, "!=": (a,b) => a!==b
  };
  function parse(draft) {
    const tokens = draft.match(/[a-zA-Z_][a-zA-Z_0-9]*|\d+(?:\.\d+)?|<=|>=|==|!=|\S/g) || [];
    if (!tokens.length) throw Error("先在编辑框里写一个判断条件。");
    if (tokens.length>80) throw Error("表达式太长，请精简到 80 个词或符号以内。");
    let index=0;
    function atom() {
      const word=tokens[index++];
      if (!word) throw Error("表达式还没写完，请补上最后一个值或条件。");
      if (word==="(") {
        const value=expression(0);
        if (tokens[index++]!==")") throw Error("请检查小括号是否配对，以及括号里的运算符。");
        return value;
      }
      if (["gap","closing","threshold"].includes(word))
        return {py:word, bool:false, run:row=>row[word]};
      if (/^\d+(\.\d+)?$/.test(word) && +word<=9999)
        return {py:String(+word)+ (Number.isInteger(+word)?".0":""), bool:false, run:()=>+word};
      throw Error("无法识别“"+word+"”。只填 return 后的表达式，点右上角 ⓘ 查看语法。");
    }
    function combine(left,op,right) {
      const logic=op==="and" || op==="or";
      if (left.bool!==logic || right.bool!==logic)
        throw Error(logic?"and 和 or 两边都要写完整的判断。":"算术和比较的两边都要是数字。请用 and 连接两个比较。");
      const calc=arithmetic[op] || comparisons[op];
      return {
        py:"("+left.py+" "+op+" "+right.py+")",
        bool:!Object.hasOwn(arithmetic,op),
        run(row) {
          const a=left.run(row);
          if (op==="and") return a && right.run(row);
          if (op==="or") return a || right.run(row);
          const value=calc(a,right.run(row));
          if (!Number.isFinite(value) && typeof value!=="boolean") throw Error("数值超出范围");
          return value;
        }
      };
    }
    function expression(min) {
      let left=atom();
      while (index<tokens.length) {
        const op=tokens[index];
        const level=op==="or"?1:op==="and"?2:Object.hasOwn(comparisons,op)?3:Object.hasOwn(arithmetic,op)?4:0;
        if (level<=min) break;
        index++;
        left=combine(left,op,expression(level));
      }
      return left;
    }
    const tree=expression(0);
    if (index!==tokens.length) throw Error("请检查“"+tokens[index]+"”附近的写法。比较相等要写 ==，两个条件之间需要 and 或 or。");
    if (!tree.bool) throw Error("还缺判断条件。返回值应表示是否提示，不能只给出秒数。");
    return tree;
  }

  const edges=[
    ["刚好到达阈值",9,3,3,"阈值包含端点，恰好用完 3 秒也要提示。"],
    ["还有余量",9,3,2.5,"同样的车距和速度差，换了阈值后结论可能改变。"],
    ["正在接近",4,2,2.5,"用净空除以速度差，检查秒数和阈值的大小关系。"],
    ["两车同速",6,0,3,"净空大于零且同速时不会追近。在做除法之前先判断速度差。"],
    ["间距拉大",5,-1,3,"前车更快时，商会是负数，不能把这个负数当作闭合时间。"],
    ["净空为零",0,0,3,"即使同速，估算净空也已经用完。先单独处理净空。"],
    ["净空为负",-1,-1,3,"估算净空用完时要提示，与此刻速度差无关。"]
  ];
  const starter="gap / closing < threshold";
  const answer="gap <= 0 or (closing > 0 and gap / closing <= threshold)";
  const hints=[
    "先处理临界值。预计正好在阈值时用完净空，也要提示。",
    "同速或逐渐远离时不做除法。把保护条件放在 and 左边，左边为假就会跳过右边。",
    "净空已经用完时，直接给出提示。用 or 把这一种情况和正在接近的情况连接起来。"
  ];
  const limits=[2.5,3];
  const expect=(g,c,t)=>g<=0 || (c>0 && g/c<=t);
  const describe=flag=>flag?"提示":"不提示";
  function check(rule,scenes) {
    let failure, passed=0;
    function test(name,gap,closing,threshold,tip) {
      const expected=expect(gap,closing,threshold);
      let actual;
      try { actual=rule.run({gap,closing,threshold}); }
      catch (error) { actual=error.message; }
      if (actual===expected) passed++;
      else if (!failure) {
        const result=typeof actual==="boolean"?describe(actual):actual;
        failure={name,gap,closing,threshold,expected:describe(expected),result,tip};
      }
      return actual===true;
    }
    for (const row of edges) test(...row);
    const boundary=passed;
    const summaries=[];
    for (const [scene,rows] of scenes) {
      for (const t of limits) {
        let first=null, hits=0;
        const before=passed;
        for (const [i,g,c] of rows) {
          if (test(scene+" · 第 "+i+" 帧",g,c,t,"核对这一帧的净空和速度差，检查是否使用了传入的阈值。")) {
            hits++;
            first??=i;
          }
        }
        summaries.push([scene+" · "+t.toFixed(1)+" s",first??"—",hits,(passed-before)+" / "+rows.length]);
      }
    }
    return {failure,boundary,summaries,passed};
  }

  function script(py,scenes) {
    const series=scenes.map(([name,rows])=>'"'+name+'": [\n    '+rows.map(r=>JSON.stringify(r)).join(",\n    ")+"\n]").join(",\n");
    return [
      '"""AutoDrive 第 7 课。运行 python warn_lab.py 复核边界和内置回放，仅用于仿真教学。"""',
      "", "def warn(gap, closing, threshold):", '    """输入净空 (m)、闭合速度 (m/s)、阈值 (s)。"""',
      "    return "+py, "", "",
      "def check(gap, closing, threshold):",
      "    expected = gap <= 0 or (closing > 0 and gap / closing <= threshold)",
      "    result = warn(gap, closing, threshold)",
      "    if result is not expected:",
      "        raise AssertionError((gap, closing, threshold, expected, result))",
      "    return result", "", "",
      "def main():", "    for args in "+JSON.stringify(edges.map(row=>row.slice(1,4)))+":",
      "        check(*args)", '    print("边界检查通过")',
      "    for scene, rows in SCENES.items():", "        for t in "+JSON.stringify(limits)+":",
      "            hits = [i for i, gap, closing in rows if check(gap, closing, t)]",
      '            print(scene, t, "s，首次提示帧", hits[0] if hits else "无", "提示帧数", len(hits))',
      "", "", "# 从 P 版短程种子 2026 的样例中提取，依次为帧号、净空、闭合速度。", "SCENES = {",series,"}",
      "", 'if __name__ == "__main__":', "    main()", ""
    ].join("\n");
  }

  window.renderCodeLab=function(root,data,state,save,download,nearest) {
    const scenes=[["复合交互",data.mixed],["拥堵启停",data.queue]].map(([name,record])=>{
      const rows=[];
      for (const frame of record.frames) {
        const car=nearest(frame);
        if (car) rows.push([frame.i,car.gap,car.closing]);
      }
      return [name,rows];
    });
    const icon=path=>'<svg viewBox="0 0 24 24" aria-hidden="true">'+path+'</svg>';
    const info=icon('<circle cx="12" cy="12" r="9"/><path d="M12 7.5v.1M12 11v5"/>');
    const bulb=icon('<path d="M9 17h6M10 21h4M9 14c-7-7 0-11 3-11s10 4 3 11"/>');
    const eye=icon('<path d="M2 12Q12-2 22 12Q12 26 2 12Z"/><circle cx="12" cy="12" r="3"/>');
    root.innerHTML=[
      '<div class="rule-lab"><div class="rule-heading"><strong>净空已用完或闭合时间不超过阈值时，给出提示。</strong>',
      '<button class="rule-icon" id="rule-info" title="变量、语法与快捷键" aria-label="变量、语法与快捷键" aria-expanded="false" aria-controls="rule-key">'+info+'</button></div>',
      '<div id="rule-key" hidden><div class="rule-vars"><span><code>gap</code>净空 · m</span><span><code>closing</code>自车速度减前车速度 · m/s</span><span><code>threshold</code>提示阈值 · s</span></div>',
      '<p>仅填写一个判断表达式，按 Ctrl + Enter 运行。可用以上变量、0 至 9999 的十进制数、小括号、<code>* /</code>、<code>&lt; &lt;= == != &gt;= &gt;</code> 和 <code>and or</code>。每次比较两个数，最多 80 个词或符号。</p>',
      '<p>仅在本页用内置回放检查，不控制车辆，也不计入成绩。</p></div>',
      '<div class="rule-editor"><label for="rule-draft"><span>def</span> warn(gap, closing, threshold):<br>    <span>return</span> (</label>',
      '<textarea id="rule-draft" spellcheck="false" autocapitalize="off" autocomplete="off" maxlength="500" aria-label="提示规则表达式" rows="2"></textarea>    )</div>',
      '<div class="row rule-actions"><button id="rule-run" class="solid" title="Ctrl + Enter">运行检查</button><button class="outline" id="rule-download" disabled>导出 .py</button>',
      '<button class="rule-icon" id="rule-hint" aria-label="提示 1 / 3" title="提示 1 / 3" aria-controls="rule-hints">'+bulb+'</button>',
      '<button class="rule-icon" id="rule-solve" aria-label="查看参考解法" title="查看参考解法" aria-expanded="false" aria-controls="rule-solution">'+eye+'</button></div>',
      '<div id="rule-hints" aria-live="polite"></div><div id="rule-solution" hidden><pre id="rule-answer"></pre><p>先判断净空是否用完。若还有余量，只有自车更快才计算闭合时间。</p></div>',
      '<div id="rule-result" role="status"></div><div id="rule-scores"></div></div>'
    ].join("");
    const get=id=>root.querySelector("#rule-"+id);
    const input=get("draft"), result=get("result"), scores=get("scores"), out=get("download");
    const node=(tag,label)=>{
      const el=document.createElement(tag); el.textContent=label; return el;
    };
    input.value=typeof state.draft==="string"?state.draft.slice(0,500):starter;
    get("answer").textContent=answer;
    for(const id of ["info","solve"]){
      const button=get(id),panel=root.querySelector("#"+button.getAttribute("aria-controls"));
      button.onclick=()=>{
        panel.hidden=!panel.hidden;
        button.setAttribute("aria-expanded",String(!panel.hidden));
      };
    }
    let step=0;
    get("hint").onclick=()=>{
      get("hints").append(node("p",(step+1)+" · "+hints[step++]));
      if (step<hints.length) {
        const label="提示 "+(step+1)+" / "+hints.length;
        get("hint").title=label;
        get("hint").setAttribute("aria-label",label);
      }
      else get("hint").hidden=true;
    };
    function clear() {
      out.disabled=true; out.onclick=null;
      result.replaceChildren(); result.className=""; scores.replaceChildren();
    }
    input.oninput=()=>{ clear(); state.draft=input.value; save(); };
    input.onkeydown=e=>{
      if ((e.ctrlKey||e.metaKey) && e.key==="Enter") { e.preventDefault(); get("run").click(); }
    };
    get("run").onclick=()=>{
      clear();
      let rule;
      try { rule=parse(input.value); }
      catch (error) { result.textContent=error.message; return; }
      const {failure:f,boundary,summaries,passed}=check(rule,scenes);
      if (f) {
        const fmt=n=>Number(n.toFixed(5));
        result.append(node("strong","请检查 · "+f.name),
          node("div","净空 "+fmt(f.gap)+" m，速度差 "+fmt(f.closing)+" m/s，阈值 "+f.threshold+" s"),
          node("div","预期"+f.expected+"，实际"+f.result+"。"+f.tip));
      } else {
        result.className="rule-ok";
        result.append(node("strong",passed+" 项检查全部通过"),
          node("div","导出后运行 python warn_lab.py 可复核结果。"));
        out.disabled=false;
        out.onclick=()=>download("warn_lab.py",script(rule.py,scenes),"text/plain;charset=utf-8");
      }
      const table=document.createElement("table");
      table.append(node("caption","边界检查 "+boundary+" / "+edges.length+"　·　回放结果"));
      for (const [i,fields] of [["场景与阈值","首次提示帧","提示帧数","通过帧数"],...summaries].entries()) {
        const row=table.insertRow();
        for (const [column,field] of fields.entries()) {
          const cell=node(i?"td":"th",field);
          if(i && !column){
            const [scene,threshold]=field.split(" · ");
            cell.replaceChildren(document.createTextNode(scene),node("span",threshold));
          }
          row.append(cell);
        }
      }
      scores.append(table);
    };
  };
})();
