# AutoDrive R2.3-L 本地复核

本次使用 Python 3.11.18、MetaDrive 0.4.3、Panda3D 1.10.13、NumPy 1.26.4 和相应的仿真资源。全程使用无界面物理仿真，记录频率 10 Hz。未启动训练。

## 准备源码

压缩包中的 `source` 包含本次使用的驾驶、Studio 和验证代码子集，已经包含 L 版本。环境已有依赖时，可直接进入该目录复核。压缩包未含解释器、引擎资产、Windows 可执行文件或整个历史仓库。打开包内的 `AutoDrive-R23-L.html` 可直接查看关键路线，不依赖 Python。

以下命令采用 Bash 语法。将 `E` 设置为解压目录的绝对路径。若使用已有的 K 开发树，可在干净分支上应用增量补丁。若从 G 试用提交 `12270dafcde3e17bfcdee480907ef096015c4a6f` 开始，应先按 H、I、J、K 的顺序应用前四份补丁。建议保留 LF 换行以便校验源码哈希。

```bash
git apply --check "$E/R23L.patch"
git apply "$E/R23L.patch"
```

## 复核存档

在包根目录可用 `sha256sum -c SHA256SUMS.txt` 核对文件。进入 `source` 或已应用补丁的仓库根目录执行以下命令。使用普通 Python 模式，保留断言。独立随机样本来自封存的种子和输入，复核不会重新抽样。

```bash
python -m unittest discover -s studio/driving
for t in h j k l; do python -m unittest discover -s tools/studio_$t; done
python studio/smoke_drive.py
python studio/smoke_drive.py --long
python tools/studio_l/campaign.py verify "$E/round_l23" --workers 4
python tools/studio_l/ablation.py verify "$E/ablation_l23"
python tools/studio_l/settle.py verify "$E/settle_l23"
python tools/studio_l/queue_probe.py verify "$E" --workers 4
python tools/studio_l/paired.py "$E/round_l23" > paired-check.json
python tools/studio_l/diagnostics.py "$E" > diagnostics-check.json
python tools/studio_l/compare.py "$E" replay.html
```

`campaign.py verify` 校验源文件指纹、输入、原始轨迹哈希和各项分数。若 L 有未通过项，即使数据完全一致也返回 1，应查看汇总表中的失败原因。K 对照单独保留。消融验证的状态表示数据和存档是否一致。

`diagnostics.py` 读取三条重点路线的 K、L 原始状态，按原随机种子还原延迟与噪声，逐帧检查踏板、转向、目标车道和完整事件序列。对 K 轨迹计算 L 的入场条件只能解释当帧可能触发的预测，不能直接推断后续驾驶结果。因此 91003、91006 另做闭环消融。回放中的车道按 1、2、3 展示，原始轨迹和事件的编号从 0 开始。

## 重新执行仿真

以下各目录须为新路径，避免覆盖既有样本。可根据本地资源降低进程数。每次任务启动独立的物理环境。

```bash
python tools/studio_l/campaign.py regress "$E/repeat-known" --workers 4
python tools/studio_l/ablation.py run "$E/repeat-ablation" --workers 2
mkdir -p "$E/repeat-pairs/cutins"
cp "$E/round_l23/"{regression,manifest}.json "$E/repeat-pairs/"
python tools/studio_l/campaign.py run "$E/repeat-pairs" --workers 4
```

最后一条命令只重跑封存的 8 对长路和 12 条强切入。合并的旧回归分数来自已校验的记录。若还要在此目录执行全量 verify，应保留所复制记录对应的 14 条长路和 12 条短路原始回归文件。不同环境下运行耗时等字段可能令重跑轨迹的文件摘要不同。

若需要另起一轮真正的新样本，先用不同路径完成 regress，之后仅调用一次 seal，再调用 run。既有样本已经公开，后续修改只能将其用作回归。切勿按新样本的结果换种子或重调后复称盲测。


## 补充跟停试验

`settle.py` 是独立试验用的规划器。它只在脚本内替换长路入口。其第一轮开发参数在 91000 上未生效，日志为 `checks/settle-trial.txt`。修订后在 91000 和 91006 跑全程。随后 `queue_probe.py` 使用独立种子封存四条新跟停长路，配对比较正式 L 与补充方案。两组结果在 `settle_l23` 和 `queue_probe` 中，单独统计。

复跑已封存补充样本时，在新目录保留原 `round_l23/manifest.json` 与 `settle_l23/summary.json`，并保留 `queue_probe` 中的原始清单。verify 直接复核包内轨迹。run 专用于另起四条独立样本，需要目标目录下尚无 `queue_probe` 子目录。两个脚本使用启动时冻结的源码哈希。
