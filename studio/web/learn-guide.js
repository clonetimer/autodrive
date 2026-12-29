"use strict";
(() => {
  // The practice controls only select a recorded exercise. They never submit a Studio job.
  window.courseGuide = ({root, names, release, integrated, jump, page = 0}) => {
    const steps = ["选参数", "看回放", "实跑与复盘"];
    const material = [
      `<h3>在本页练一次仿真设置</h3>
      <p>先复现第 1 课。请把下方练习表调成<b>复合交互、短程、P、种子 2026</b>。这里只检查设置，不会启动仿真。</p>
      <form id="practice">
        <label>交通场景<select name="scene"></select></label>
        <label>路线长度<select name="km"><option value="0">短程</option><option>5 km</option><option>7.5 km</option><option>10 km</option></select></label>
        <label>规划版本<select name="planner"><option value="P">P · 已发布</option><option value="Q">Q · 意图辨识实验版</option><option value="R">R · 持续车流实验版</option></select></label>
        <label>随机种子<input name="seed" type="number" min="1" max="999999" value="2026" required></label>
        <div id="adjust" role="status" hidden></div>
        <button class="solid">检查设置 →</button>
      </form>
      <p class="small">本教程可离线练习。Windows 实操见「实跑与复盘」。</p>`,
      `<h3>车开始制动时，还在向前开吗？</h3>
      <p>打开第 1 课后，找到道路下方的「事件回看」，点「主动制动」。对照左上角的实际车速和道路下方的目标速度、制动指令。</p>
      <div class="callout"><b>两个容易混淆的按钮</b><p>你想看清这一帧，同时让 Studio 继续计算后面的行程。应该点哪个？</p>
      <div class="row"><button id="holdPlayback" class="outline">暂停回放</button><button id="stopRun" class="outline">停止仿真</button></div>
      <div id="meaning" role="status"></div></div>
      <div class="row"><button class="solid" data-jump="0">去第 1 课找事件 →</button></div>
      <p class="small">还想看原理？在每课标题旁点「原理推演」。先预测，再把一次结果固定为对照，最后换个条件自测。</p>`,
      `<h3>用 Windows 版跑自己的第一段行程</h3>
      <ol>
        <li>${integrated ? '回到 <a href="/" target="_blank" rel="noopener">Studio 驾驶页 ↗</a>，确认顶栏显示「本地已连接」。' :
          '打开 <a href="'+release+'" target="_blank" rel="noopener">Windows x64 下载页 ↗</a>，下载 <code>AutoDrive-Studio-R2.3-R-Preview.1-Windows-x64.zip</code>，完整解压，双击 AutoDrive 文件夹内的 <b>AutoDrive.exe</b>。保持终端开启，等驾驶页显示「本地已连接」。'}</li>
        <li>在「仿真设置」保留 <b>复合交互 / 短程 / P / 2026</b>，点「开始仿真」。R 是软件包版本，默认规划器是 P，所以回放显示 R2.3-P。</li>
        <li>准备道路时耐心等待。暂停只影响播放，点「跟随最新」回到实时画面。「停止仿真」会终止任务。</li>
        <li>在「仿真历史」点本次<b>已完成</b>的记录，查看「行程统计」。已完成表示计算结束，即使判定未通过也能复盘。${integrated ? '点击「在开发课中复盘」，可直接带入第 9 课。也可点「下载数据」手动保存。' : 'Preview 1 没有内置课程入口。请在驾驶页点「下载数据」，保留这个教程窗口。'}</li>
        <li>手动带回时，在教程顶部点「导入回放」，选择下载的 <code>drive.json</code>。第 9 课出现「导入 A · 复合交互」后，按自己的统计作答。不要把「下载样例」当作实跑结果。</li>
      </ol>
      <details><summary>没打开浏览器，或找不到上次记录？</summary><p>在原终端复制本次的 127.0.0.1 地址，端口可能改变。请使用默认驾驶页。已停止的任务需重跑，历史文件位于 <code>%LOCALAPPDATA%\\AutoDrive\\Studio-R\\runs</code>。退出前先结束任务，再在终端按 Ctrl+C。</p></details>
      <div class="row"><button id="bring" class="solid">选择自己的回放</button><button data-jump="8" class="outline">先用样例复盘</button></div>`
    ];
    function show(i) {
      root.innerHTML = '<div class="guide-steps"></div><div class="guide-content">'+material[i]+'</div>';
      steps.forEach((s, j) => {
        const b = document.createElement("button");
        b.textContent = (j+1)+"  "+s;
        if (i === j) b.setAttribute("aria-current","step");
        b.onclick = () => show(j);
        root.firstChild.append(b);
      });
      root.querySelectorAll("[data-jump]").forEach(b => b.onclick = () => jump(Number(b.dataset.jump)));
      if (i === 0) {
        const form = root.querySelector("form"), fields = form.elements;
        for (const [key, label] of Object.entries(names)) fields.scene.add(new Option(label, key));
        fields.scene.value = "panic";
        form.onsubmit = e => {
          e.preventDefault();
          const wrong = [
            [fields.scene,"mixed","改为复合交互，这一段既有切入也有急停。"],
            [fields.km,"0","选择短程。5 公里及以上使用另一条路线。"],
            [fields.planner,"P","先用 P 建立基准，下一次再换版本。"],
            [fields.seed,"2026","把种子改回 2026，便于复现相同初始条件。"]
          ].find(([el,want]) => el.value !== want);
          if (!wrong) return show(1);
          const tip = root.querySelector("#adjust");
          tip.hidden = false;
          tip.textContent = wrong[2];
          wrong[0].focus();
        };
      } else if (i === 1) {
        const feedback = root.querySelector("#meaning");
        root.querySelector("#holdPlayback").onclick = () => feedback.textContent = "对。可逐帧查看，随后点「跟随最新」回到实时进度。";
        root.querySelector("#stopRun").onclick = () => feedback.textContent = "这会终止计算，拿不到完整行程。试试另一个按钮。";
      } else {
        root.querySelector("#bring").onclick = () => jump("import");
      }
      root.querySelector("[aria-current]").focus({preventScroll:true});
      root.closest("dialog").scrollTop = 0;
    }
    show(page);
  };

  // One nudge, then a worked explanation, independently of exercise credit.
  const assists = [
    ["在事件区找阶段名，留意“让行”和“主动制动”的差别。向下滚动可看到更多事件。","点 0:09.8 的「主动制动」。第 98 帧车速仍约 30.0 km/h，目标速度已降到 28.1 km/h，制动指令约 0.025。这是一个阶段的开始，离停稳还有一段时间。"],
    ["从“停车等待”开始往后找下一条“恢复起步”，一对算一轮。","按阶段配对得到 9.3 → 13.7 秒、25.9 → 30.7 秒、42.7 → 48.2 秒，共三轮。若要研究实际起步时刻，还要查速度曲线。"],
    ["找第一次风险提示和周车 1 的车道变化，别混用更早的意图提示。","周车 1 在第 34 帧进入 L2。第一次风险提示在第 26 帧。相差 8 帧，按 10 帧/秒换算为 0.8 秒。"],
    ["规划目标先改变。找与第一条开始事件方向一致的完成事件。","L2 → L1 的发起和完成分别在 1.2 秒与 5.8 秒，耗时 4.6 秒。应选 5.8 秒。"],
    ["先看两组通过情况，再检查 R 在长距离路线上还改了什么。","两组都通过，末帧同为 579.4 秒。R 还改变了车流，不能把差异只归给自车规划器。单独研究规划器要固定交通逻辑并做多组配对。"],
    ["先减去车身余量，再用两车的速度差。JSON 中两车速度都以米/秒给出。","净空 16.164 − 5 = 11.164 米。闭合速度 5.0925 − 1.267 = 3.8255 米/秒。11.164 ÷ 3.8255 ≈ 2.92 秒。"],
    ["把 B 调至 3.0 秒，比较表中两个首次提示时刻。阈值差值并不直接等于提示提前量。","两次首次触发的帧号为 112 和 109。相差 3 帧，提前 0.3 秒。命中帧从 3 增至 11。回放轨迹未变。"],
    ["比较末帧时间和最小净空。注意净空只差了几厘米。","B 多用 57.2 − 54.0 = 3.2 秒，最小净空减少 5.054 − 5.028 = 0.026 米。单次结果无法证明调低巡航目标会普遍增加或减少净空。"],
    ["统计自车完成变道的次数。任务判定取自当前行程检查，仿真已完成并不代表检查均通过。","用双侧抢道样例练习时，完成变道为 0 次，任务通过。可写“3.5 秒出现主动制动和周车 2 进入 L2，尚不能从一次记录判断换个速度是否仍会通过”。其他文件请按各自数据复核。"]
  ];
  window.courseAssist = (index, solution) => assists[index][Number(solution)];
})();
