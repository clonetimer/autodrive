# R2.3-O 本地复核

## 查看结果

打开 `AutoDrive-R23-O.html`，选择四条重点长路，按时间或里程同步 N 和 O。可点击事件或拖动时间轴查看前后帧。道路按里程铺直，车道标签从 1 开始，记录中的车道、车辆和帧号从 0 开始。全部场景表包含每条输入的一行结果。独立长路可以切换两种对照。

将 `AutoDrive-R23-O.zip` 和 `AutoDrive-R23-O-blind.zip` 解压到同一新目录，合并 `round_o23`。主包可单独查看报告、回放、固定回归、交叉对照及各组汇总。盲测包补齐 12 组三版本长路和 16 条短路的 52 份轨迹。

- `source` 已含本版改动。只从本地 N 版升级时，先执行 `git apply --check "$E/R23O.patch"`，再执行 `git apply "$E/R23O.patch"`。从 G 版 `12270dafcde3e17bfcdee480907ef096015c4a6f` 开始，依次使用 H、I、J、K、L、M、N、O 补丁。复核范围是归档的驾驶与 Studio 源码子集。
- `round_o23` 有固定与独立输入、轨迹及评分。长路的 reference 采用 N 规划和 K 车流，matched 采用 N 规划和 O 车流。短路沿用 J。文件以场景编号命名，每秒 10 帧。
- `round_n23` 有 N 评分与四条重点旧轨迹。`study_o23` 有同一批重点长路的两种额外交叉组合。物理试验均单独运行，归档时仅对与对应 N、O 轨迹 SHA-256 完全相同的交叉轨迹复用文件。验证脚本会按编号和哈希取回。
- `trial_o23` 保存首轮固定试验的规划器、测试、完整评分、交叉记录和原日志。与最终版不同的 98009、98002 轨迹在该目录的 round_o23 下，其余与最终版哈希相同。要重跑首轮，可在源码副本中用该目录的两个 Python 文件覆盖 studio/driving 下的同名文件，另选新的 regress 输出目录。`retry.json` 为一次较短保护的探索性试验评分。定点试验汇总在 `pilots.json`，未计入独立样本。
- `checks_o` 保存执行日志和环境记录。使用 Python 3.11.18、MetaDrive 0.4.3 及匹配资产、Panda3D 1.10.13、NumPy 1.26.4。包内不含解释器、仿真器、资产、模型权重、Windows 安装程序或完整 Git 历史。命令按 Bash、LF 换行、开启 Python 断言编写。可降低并发数。

## 校验和重算

从解压根目录开始。第二个校验表和完整 verify 需要两个包。

```bash
export E="$PWD"
sha256sum -c SHA256SUMS.txt
sha256sum -c SHA256SUMS-blind.txt
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
cd "$E/source"
D=docs/development/R23O
python -m unittest discover -s studio/driving
for t in h j k l m n o; do python -m unittest discover -s tools/studio_$t; done
python studio/smoke_drive.py
python studio/smoke_drive.py --long
python tools/studio_o/attribution.py verify "$E" --workers 2
python tools/studio_o/focus.py "$E" --workers 2 > "$E/focus-check.json"
cmp "$E/focus-check.json" "$D/focus.json"
python tools/studio_o/compare.py "$E" "$E/replay-check.html"
cmp "$E/replay-check.html" "$E/AutoDrive-R23-O.html"
python tools/studio_o/campaign.py verify "$E/round_o23" --workers 4
for scope in known blind; do
  python tools/studio_o/paired.py "$E/round_o23" --scope "$scope" > "$E/$scope-check.json"
  cmp "$E/$scope-check.json" "$D/$scope.json"
  python tools/studio_o/clearance.py "$E" --scope "$scope" --baseline "$D/clearance-n.json" > "$E/clearance-$scope-check.json"
  cmp "$E/clearance-$scope-check.json" "$D/clearance-$scope.json"
done
```

- verify 校验源码与清单指纹，从封存令牌重建抽样，核对 130 条轨迹的输入、帧、终点、车辆和全部评分。只有四组计数均打印且无异常时才算复核完成。程序在候选组有不通过项时返回 1。对照组结果单列。
- focus 从记录的物理状态重新生成感知和噪声，逐帧复核踏板、转向、目标车道和事件。不同规划对未来车流的影响用交叉物理闭环判别。
- paired 复算制动样本、绝对冲击积分和反向变道间隔。已知 N 沿用 N 版已验证的原始评分与统计。clearance 增加后车追近诊断，已知 N 的 38 条统计独立保存在 clearance-n.json。若有完整 N 版归档，可在另一解压根目录执行 `python tools/studio_o/clearance.py "$N_ROOT" --scope baseline > "$E/n-check.json"`，再与该文件比较。
- `oflow/replay.py` 为研发期交通决策复核。可使用完整 N 轨迹运行 `python "$E/oflow/replay.py" "$N_ROOT/round_n23" --source "$E/source" > "$E/traffic-check.json"`。只比较旧轨迹上首次出现变化的决策，此后的状态须依靠闭环确认。

### 复核高冲击样本

bursts 把加加速度绝对值连续大于 5 m/s³ 的帧归成一个区间。peak 数组依次记录最高冲击所在区间的起始帧、长度、峰值帧、峰值。已知集重算需完整的 N 版轨迹，先把其中缺少的长路文件补入本次解压目录的 round_n23。盲测重算仅需本次两包。

```bash
python tools/studio_o/bursts.py "$E" known > "$E/bursts-known-check.json"
cmp "$E/bursts-known-check.json" "$D/bursts-known.json"
python tools/studio_o/bursts.py "$E" blind > "$E/bursts-blind-check.json"
cmp "$E/bursts-blind-check.json" "$D/bursts-blind.json"
```

## 重新运行仿真

请使用新的输出目录，保留原始记录。

```bash
python tools/studio_o/campaign.py regress "$E/repeat-known" --workers 4
mkdir -p "$E/repeat-study"
python tools/studio_o/attribution.py run "$E/repeat-study" --workers 2
mkdir -p "$E/repeat-pairs/cutins"
cp "$E/round_o23/"{regression,manifest}.json "$E/repeat-pairs/"
python tools/studio_o/campaign.py run "$E/repeat-pairs" --workers 4
```

最后一条命令复跑已经公开的独立输入。若在该目录完整 verify，还需补齐与 regression.json 相符的 78 份固定轨迹。不同的物理引擎、平台和压缩库可能影响结果或文件摘要。

下一轮先扩充历史排除集合，包含本轮所有输入和编号。更新场景编号后重新执行 regress，通过后在同一目录执行一次 seal，再执行 run。不得替换失败样本或将相同输入的多个对照组重复计为新样本。整个流程不启动强化学习。

## 短路终点保护的独立试验

正式复核的预期结果为 reference 12/12、matched 12/12、O 长路固定 38/38 和独立 12/12、短路固定 40/40 和独立 15/16。正式验证退出码为 1。原 N 版复跑 101007 与正式 O 的该条轨迹完全一致，核验记录在 `checks_o/legacy.txt`。

完整解压后，补充试验的两批短路轨迹在 `terminal_o23`，由第二包提供。试验脚本仅临时替换当前物理进程的短路类，未改动默认入口。先核验补充试验指纹和所有原始结果。

```bash
python tools/studio_o/terminal.py verify "$E/terminal_o23" --workers 4
```

如需重做探索，`python tools/studio_o/terminal.py run "$E/new-terminal" --workers 4` 会先重跑 56 条已公开短路，全部通过才创建新的随机令牌进行配对测试。该命令用于复核试验流程。下一轮正式评测前应额外排除本批 102000 至 102015 的编号、路形和车流，并改用新编号。

离线页面附有可选控件与绘图自测，安装 Node.js 和 @napi-rs/canvas 后，可在解压根目录运行 `node checks_o/replay-component.js AutoDrive-R23-O.html 1280 360`。此测试使用简化的页面元素与原生画布。
