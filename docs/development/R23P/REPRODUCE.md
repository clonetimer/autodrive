# R2.3-P 本地闭环与复核

本分支由 G 预览版 12270dafcde3e17bfcdee480907ef096015c4a6f 恢复 H 到 O，恢复提交为 9c88366bb0ce0977c3faf662aabfc97ecbce6ff8。重现 O 的原始失败时请使用该提交和 O 的两份原始轨迹包。P 的源码指纹已变更，不能用 P 的指纹替换 O 封存时的指纹。

## 运行条件

物理验证使用 CPython 3.11.18、MetaDrive Simulator 0.4.3、NumPy 1.26.4 和 Panda3D 1.10.13。依赖见 tools/studio_p/windows.txt。MetaDrive 与资产应同为 0.4.3，资产摘要见 tools/studio_p/windows.py。源码验证用 LF 换行，请勿关闭 Python 的 assert。下列命令从仓库根目录运行。开启大规模测试前请检查磁盘和内存，可以下调并发进程数。

~~~bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest discover -s studio/driving
for name in h j k l m n o p; do python -m unittest discover -s "tools/studio_$name"; done
python studio/smoke_drive.py
python studio/smoke_drive.py --long
~~~

工作台合同测试需要 Playwright。浏览器脚本用真实服务启动短程物理试验、核对事件帧、回放、刷新后的历史记录和 JSON 导出。可以用 --chromium 指定本机浏览器，用 --python 指定已安装 MetaDrive 的解释器。

~~~bash
python -m unittest discover -s studio
python tools/studio_p/smoke_browser.py
~~~

## 固定回归与独立留出

使用新目录执行。regress 重新跑 50 条长路和 72 条短路。固定集包含 O 版的全部 78 条回归、28 条原盲测和 16 条终点补充试验。这些输入都已公开。固定回归通过后才能 seal。一次封存一个新令牌，后续执行 run 和 verify 都必须使用原清单。P 与 O 两组共享初始路形、车流与感知参数，各自重新运行物理引擎，每个场景只算一次独立输入。独立长路按任务、长度与感知延迟交叉抽样，短路按原强切入生成器抽样，每组一半开启延迟。对全部历史路形和车流分别去重，拒绝复用。保留所有不通过项。

~~~bash
E="$PWD/round_p23"
python tools/studio_p/campaign.py regress "$E" --workers 4
python tools/studio_p/campaign.py seal "$E"
python tools/studio_p/campaign.py run "$E" --workers 4
python tools/studio_p/campaign.py verify "$E" --workers 4
python tools/studio_p/quality.py "$E" > "$E/quality.json"
~~~

已有原始记录时从 verify 开始。verify 校验封存令牌、控制器、输入、评分、轨迹、文件清单及摘要。run 和 verify 在 P 组有失败时均返回 1，程序异常需要单独诊断。collect 仅供分批运行固定回归时汇总使用，要求每次仿真产生对应的 records 文件，逐条检查代码指纹并从原始轨迹重算后才能进入封存环节。

## 定向试验与候选控制

终点试验保留 101007 的路形、感知种子和两次切入，在三个不同时刻降低前车目标速度。三组都是定向样本。两种调速试验和弱横移信号试验都不参与正式盲测，Studio 不导入这些脚本。

~~~bash
python tools/studio_p/terminal_probes.py run probes
python tools/studio_p/terminal_probes.py verify probes
python tools/studio_p/studies/approach.py pilot1 98003 trial-A
python tools/studio_p/studies/approach.py pilot1 98010 trial-A
python tools/studio_p/studies/approach.py pilot2 98010 trial-B
for key in 100003 98010 98003; do python tools/studio_p/weak_intent.py weak "$key"; done
~~~

## 观察指标

制动冲击的统计规则沿用 O 版，每 0.1 秒采样。只有相邻两个纵向指令中至少一个低于 −0.04 时，计入对应的纵向加加速度绝对值。连续超过 5 m/s³ 的样本合并成一个区间。另按总里程和总制动时间分别计算区间频率，并计算每公里绝对冲击积分。该分布阈值不改变原验收条件。

长路末段从总里程的三分之二开始统计，分开记录周车变道、前方变道、前方并入自车道和近时段伴随制动。前方以跨线时相对里程为正判定。伴随制动仅表示时间接近。后向接近时间采用 O 版匀速近似。所有结论仅适用于当前仿真条件。

## 末段交互和实际拦截

同一条已公开短路上，保留最初两次抢道。在第 360 或 408 帧，安排 9 号邻车并入、并入并降低目标速度，或向车道线试探 1.12 米后回正。速度和位置仍由物理闭环产生，降低目标速度不保证实际车速进一步降低。每组重新运行 O、P，检查 8 秒窗口内的实测动作。末段交互和终点时间干预均不计入盲测。

~~~bash
python tools/studio_p/encounters.py run encounters
python tools/studio_p/encounters.py verify encounters
python tools/studio_p/terminal_effects.py "$E" baseline probes encounters > terminal-effects.json
~~~

最后一条命令需要 baseline/round_o23/cutins 和 baseline/terminal_o23/reference/cutins 下的 O 版原始记录。仅在无导航和收窄的短路统计实际拦截。计数条件为 O 在约束距离内出现启动事件且 P 当帧没有启动。另列 O 可以完成且通过、P 完成数减少的潜在代价。未形成实际启动的投票不计入拦截。观察窗口把无干预的 101007 作为同时间对照。

## 版本与失败记录

首轮 P 使用提交 8cc3fb070add31dbcc0939ba5a8a96152a037801。要还原 100004 的首轮失败或弱意图试验，使用此提交和相应的原始数据。首次回归有一例舒适性失败，当时没有生成独立盲测。修复后重新执行完整固定回归。弱意图试验与前期两种调速候选均不进入默认控制器。

Windows 预览流程从解压目录执行短程和 5 公里测试，再由 Chromium 检查解压程序的回放和导出。复核已解压程序时可运行以下命令。

~~~powershell
python -m playwright install --only-shell chromium
python tools/studio_p/smoke_browser.py --exe 'D:\AutoDrive\AutoDrive.exe'
~~~
