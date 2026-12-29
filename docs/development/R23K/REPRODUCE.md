# R2.3-K 本地复核

使用 Python 3.11、MetaDrive 0.4.3、Panda3D 1.10.13、NumPy 1.26.4 和匹配的仿真资源。本轮未训练模型。驾驶闭环使用无界面物理仿真，每个场景一个进程。数据为 10 Hz 记录，所有轨迹均按首次结果归档。

证据包附带本地验证使用的驾驶与工作台源码子集 source，可在依赖齐全的环境中直接复核。也可在干净的 R2.3-J 开发树中执行以下操作。E 为解压后的证据目录绝对路径，保留源码 LF 换行。若从 G 试用提交 12270dafcde3e17bfcdee480907ef096015c4a6f 起步，先依次应用包内 H、I、J 三个补丁。不要向已经包含 K 的 source 重复应用补丁。

```bash
git apply --check "$E/R23K.patch"
git apply "$E/R23K.patch"
```

## 复核原始记录

从 K 源码根目录运行下列命令。验收脚本不允许关闭 Python 断言。环境记录见 checks/environment.txt。

```bash
python -m unittest discover -s studio/driving
python -m unittest discover -s tools/studio_h
python -m unittest discover -s tools/studio_j
python -m unittest discover -s tools/studio_k
python studio/smoke_drive.py
python tools/studio_k/campaign.py verify "$E/round_k23" --workers 4
python tools/studio_k/matched.py verify "$E/round_k23"
python tools/studio_k/ablation.py verify "$E/ablation_k23"
python tools/studio_k/paired.py "$E/round_k23" > paired-check.json
python tools/studio_k/diagnostics.py "$E" > diagnostics-check.json
python tools/studio_k/compare.py "$E" replay.html
```

campaign.py 校验冻结源码、历史输入和随机生成器，再读取所有压缩轨迹核对帧数、车辆初始位置、地图片段、导航目标、碰撞、终止、控制品质、周车交互、轨迹摘要和场景清单。K 出现未通过样本时返回 1，即使原始数据完整。matched.py 单独复核同周车条件下的 J 自车对照，出现未通过的对照样本同样返回 1。ablation.py 验证 90001 的两组交叉试验是否与归档相符，保留使用旧车流时的覆盖失败。

## 复跑仿真

在 E 下指定一个全新的目录 NEW，仅复制 round_k23/manifest.json 和 round_k23/regression.json，另建空 cutins 子目录。campaign.py run 仅对封存的新样本及其 J 对照启动物理引擎，旧回归分数从已完成的回归记录读入。要把复跑目录也用于全量 verify，还应把原始的 10 条回归长路和 12 条回归短路轨迹按原层级复制进去。matched.py run 启动同车流对照。复跑计算耗时等诊断字段可能导致压缩文件哈希变化。

```bash
python tools/studio_k/campaign.py run "$NEW" --workers 4
python tools/studio_k/matched.py run "$NEW"
python tools/studio_k/ablation.py run "$E/repeat-ablation"
```

如需单独重跑固定回归，在一个尚不存在的目录运行以下命令。

```bash
python tools/studio_k/campaign.py regress "$E/repeat-known" --workers 4
```

本次为先回归、再封存、后盲测。seal 仅在回归完成并通过重点检查后生成清单，禁止替换已有清单。后续版本应另起编号并排除本轮所有已披露样本。不得将当前记录或重跑计作新增盲测。训练、云端构建与公开试用版均未变动。

## 撤销原因复盘

```bash
python tools/studio_k/review.py "$E/round_k23/91003.json.gz" "$E/round_k23/90001.json.gz" > review-check.json
```

按原始位置、航向和种子重建感知输入，再逐帧执行 K 规划器。程序逐帧比对踏板、转向及目标车道，再比对全部变道事件。这项复盘没有形成新的驾驶样本。review.json 中 nearest_rear 依次为观测纵向坐标差、零基车辆索引、车速与估算加速度，采用横向距目标车道中心小于 1.85 米、后方 75 米内的最近车辆。rear 也可能来自预测中的横穿或邻道车辆，不能直接等同于该观测列表中的最近后车。
