# R2.3-N 本地复核

## 阅读与文件布局

单独打开 `AutoDrive-R23-N.html` 即可查看 93004、96003、91000、96001、90001 五组逐帧对照，以及全部场景的结果表。道路按里程铺直，显示车道号从 1 开始。原始记录从 0 开始。跟停对照按仿真时间同步，其他对照按道路里程同步，具体以页面上的同步方式为准。

把 `AutoDrive-R23-N.zip` 解压到一个新目录，再把 `AutoDrive-R23-N-blind.zip` 解压到同一根目录，合并其中的 `round_n23` 目录。主包包含源码子集、测试、补丁、两批汇总、固定轨迹和离线回放。第二包只补全独立测试的 12 对长路轨迹和 16 条短路轨迹。两包各有一份独立的校验表。

- `source` 已是 N 版。若从干净的 M 本地开发树升级，可先执行 `git apply --check "$E/R23N.patch"`，再用 `git apply "$E/R23N.patch"`。从 G 版源码 `12270dafcde3e17bfcdee480907ef096015c4a6f` 开始需依次应用 H、I、J、K、L、M、N 七个补丁。无需给主包的 source 再打补丁。
- 使用 Python 3.11.18、MetaDrive 0.4.3 配套资产、Panda3D 1.10.13 和 NumPy 1.26.4，无界面物理闭环，记录频率为 10 Hz。包内不含 Python 环境、MetaDrive 资产、模型权重、Windows 安装程序及完整 Git 历史。下列命令基于 Bash，保持 LF 换行和 Python 断言开启。并发数可以调低。
- `round_m23` 包含基线汇总、八条诊断轨迹及所有与 N 摘要不同的固定长路轨迹。相同文件按 SHA-256 复用 `round_n23` 的那一份。新盲测的 M 对照轨迹在 `round_n23/reference`。
- `trial_n23` 保存首次联合试验的版本差异、输入、评分和首次运行记录。该轮只使用已公开的固定集。只在独立的 N 源码副本中用该目录的四个控制与测试文件覆盖 `studio/driving` 同名文件，再用对应的 campaign.py 覆盖 `tools/studio_n/campaign.py`，即可复跑初版固定集。该版本未进入随机盲测。

## 依次校验

在合并后的解压根目录中执行以下命令。如只解压主包，可核验主包、运行单元测试、复算八条路线和已知集统计、重建离线页面。

```bash
export E="$PWD"
sha256sum -c SHA256SUMS.txt
sha256sum -c SHA256SUMS-blind.txt
cd "$E/source"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest discover -s studio/driving
for t in h j k l m n; do python -m unittest discover -s tools/studio_$t; done
python studio/smoke_drive.py
python studio/smoke_drive.py --long
D=docs/development/R23N
python tools/studio_n/campaign.py verify "$E/round_n23" --workers 4
python tools/studio_n/traffic_review.py "$E/round_n23" > "$E/traffic-check.json"
cmp "$E/traffic-check.json" "$D/traffic-review.json"
python tools/studio_n/paired.py "$E/round_n23" > "$E/paired-check.json"
cmp "$E/paired-check.json" "$D/paired.json"
python tools/studio_n/diagnostics.py "$E" --workers 2 > "$E/diagnostics-check.json"
cmp "$E/diagnostics-check.json" "$D/diagnostics.json"
for group in known blind; do
  python tools/studio_n/stability.py "$E/round_n23" "$group" > "$E/$group-stability.json"
  python tools/studio_n/exposure.py "$E" "$group" --workers 2 > "$E/$group-exposure.json"
  cmp "$E/$group-stability.json" "$D/$group-stability.json"
  cmp "$E/$group-exposure.json" "$D/$group-exposure.json"
done
python tools/studio_n/compare.py "$E" "$E/replay-check.html"
cmp "$E/replay-check.html" "$E/AutoDrive-R23-N.html"
```

- `verify` 从已封存令牌重建输入，检查源码指纹、输入及轨迹哈希、逐场评分和汇总一致性。退出码 1 可表示校验异常，也可表示核对完成但 N 存在未通过场景。应检查错误栈及最后三行的汇总。M 对照是否通过要单独看 reference。本归档在 98008 缺少末段有效周车变道，verify 正常核对完成后会返回 1。若执行环境遇到非零状态自动中断，请单独运行这条命令并核对最后三行再继续。
- `paired.py` 计算长路同条件差异。固定基线来自已归档的 M 版，盲测对照是当批重跑的 M 版。相同初始交通在闭环中会随自车决策演化。短路沿用 J 版 ShortPlanner，只能用于默认短路入口回归。
- `diagnostics.py` 按记录的原始状态重建各版当时的感知、噪声与延迟，逐帧复核踏板、转向、目标车道和事件。回放不能推断替换控制器后的反事实车流。
- `stability.py` 复核跟车和快速返回。固定 M 的计数取自上轮已核验报告。`exposure.py` 从同批原始轨迹独立统计返回间隔、制动样本与按里程归一的加加速度绝对值积分，并与原评分数据核对。

## 从头运行 MetaDrive

使用新的空路径，保留原始记录。

```bash
python tools/studio_n/campaign.py regress "$E/repeat-known" --workers 4
mkdir -p "$E/repeat-pairs/cutins"
cp "$E/round_n23/"{regression,manifest}.json "$E/repeat-pairs/"
python tools/studio_n/campaign.py run "$E/repeat-pairs" --workers 4
```

第二组仅重跑公开清单内的 12 对长路和 16 条短路。若对该目录做完整 verify，须补齐与原版 regression.json 匹配的固定轨迹，保留原相对路径。跨机器、物理引擎及压缩库版本可能改变轨迹或摘要。

新一批须先通过 regress，再在同一目录各执行一次 seal 和 run。seal 在固定回归后抽取随机令牌并校验固定轨迹。当前代码用于复核本批，去重池截至 M。下一版本应在抽样前把本批的道路、车流和场景编号也纳入历史集合，再使用新的编号。不要替换失败样本。
