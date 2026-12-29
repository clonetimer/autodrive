# R2.3-H 本地复核

H 是本地研究版本，基于 G 试用版提交 `12270dafcde3e17bfcdee480907ef096015c4a6f`。所有对照均在 MetaDrive 物理仿真中运行，未使用强化学习。保留 G 的原始记录和判定。

## 从证据包复核

先解压证据包，再在 G 版的干净工作树上应用包内的 `R23H.patch`。以下示例从仓库根目录运行。使用 Python 3.11，仿真依赖参考 `tools/studio_g/windows.txt`，保留源码 LF 换行。离线核对已有轨迹不需要训练模型。将 `/path/to/evidence` 替换为解压后的证据根目录。运行时请保留 Python 断言。

```bash
E=/path/to/evidence
git apply --check "$E/R23H.patch"
git apply "$E/R23H.patch"
python -m unittest discover -s studio
python -m unittest discover -s studio/driving
python -m unittest discover -s tools/studio_h
python studio/smoke_drive.py
python tools/studio_h/check_pairs.py "$E/round_g23/blind" /tmp/G-rescored.json
python tools/studio_h/review_h.py "$E/round_g23/blind/82003.json.gz" "$E/round_h23/regression/82003.json.gz" --output /tmp/82003.html
python studio/driving/campaign_h23.py verify regression "$E/round_h23" --workers 2
python studio/driving/campaign_h23.py verify stress "$E/round_h23" --workers 2
python studio/driving/campaign_h23.py verify blind "$E/round_h23" --workers 2
```

每个 verify 会从每帧数据重新计算指标、匹配场景及源码摘要、核对整组汇总。断言失败表示证据不一致。输出汇总后退出码为 1 表示至少一个场景未满足全部标准。可以在其他平台上复算已有轨迹。跨平台重新运行物理引擎时，轨迹可能因数值差异发生变化。

## 新建本地实验

在仓库根目录启动 `python studio/studio.py`，选择 5、7.5 或 10 公里。短程保留原有驾驶逻辑。Studio 中输入的种子用于重新生成场景。批次中的 82003 是记录编号，需使用归档参数复现，在界面直接填入相同数字会得到另一条路线。

要重跑封存场景，只将每组的 manifest.json 复制到新的空白实验目录对应子目录，再使用 run。如下命令会另取一批新的盲测输入，保留之前的批次。

```bash
python studio/driving/campaign_h23.py seal blind fresh_h
python studio/driving/campaign_h23.py run blind fresh_h --workers 4
python studio/driving/campaign_h23.py verify blind fresh_h --workers 2
python tools/studio_h/ablate.py flow_only fresh_h
python tools/studio_h/ablate.py planner_only fresh_h
```

独立抽样在 H 候选源码冻结后进行。六类任务各抽取一个 5–7.5 公里场景和一个 7.5–10 公里场景，每类各有一次带一帧延迟和噪声的感知。另补两个独立抽取的拥堵场景，感知模式各一种。检查每组的道路参数、交通参数和编号互不重复。新批次使用同一场景生成器，无法代表未建模的道路或真实驾驶分布。任何已经读取的批次只可用于回归。

## 指标与判定

- 以道路里程三等分，各段按 10 Hz 实测帧取平均。近车数按道路纵向距离绝对值小于 60 米计数。车道中心距为 3.5 米。
- 原 G 标准要求各段平均至少 3 辆近车。还需在 85 秒后、路线后三分之二内出现近车越线并进入新车道中心附近。原有路线、碰撞、跟停保持、跟踪、舒适性、导航等检查全部保留。
- H 要求中、后段各自平均至少 4 辆近车，每段至少有 1 次完整近车换道，且中后程合计至少涉及 2 辆不同周车。完整换道要求换道前后各连续 6 帧在相邻车道中心 0.35 米内，越线和回稳两次测量时均距自车不超过 60 米，排除横向单帧跳跃、跨多车道跳变以及超过规定时间窗的移动。自车换道、意图预测、竞价或礼让都不能替代完整周车换道。
- 并入本车道包括前方和后方。front_entries 仅计前方。braking 是关联时间窗内观测到踏板由非制动转为连续制动的次数，不能证明制动由该车引发。净空沿用横向距离小于 2.2 米时的车辆中心欧氏距离减 5 米。峰值横向加速度来自速度及航向变化，未引入真实车身和轮胎测量。
- Studio 分开显示驾驶结果和交互覆盖。报告的综合通过数按全套检查计算，覆盖不足的路线保留在分母里。

## 84010 导航补充试验

首次盲测的路线和结论完整保留。补充试验独立使用 tools/studio_h/nav_trial.py。通过 84010 的原始输入做定向复测，另抽取 4 条全新路线，两个长度区间分别包含导航和复合任务。试验只给自车新增一项条件。在选择远离导航目标的车道前，同时预留完成这次变道和从新车道开始导航准备的距离。原有安全间隙、目标截止点及评分保持不变。此项尚未设为本地 Studio 默认策略。

在仓库根目录复核证据包中保存的补充试验，或从主试验轨迹复算协商让行匹配情况。

```bash
python tools/studio_h/nav_trial.py verify "$E/round_h23"
python tools/studio_h/negotiation.py "$E/round_h23/blind" /tmp/negotiation.json
```

要另做一批试验，需先把主试验的三个 manifest.json 以相同目录结构放在新的路径下。用 run 替换 verify，每次生成新样本。二次抽样和 84010 定向复测均不计入原 14 条独立盲测的通过数。
