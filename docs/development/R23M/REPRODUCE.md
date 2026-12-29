# AutoDrive R2.3-M 本地复核

## 直接看回放

解压后打开 `AutoDrive-R23-M.html`。页面包含五条重点路线的 L、M 实测轨迹和全批结果表。选择路段、变道或停车事件可定位到对应的记录帧。跟停回放按仿真时间同步，其余三条按道路里程同步。界面车道从 1 开始计数，原始事件从 0 开始。俯视图使用道路坐标，弯道已展平。

## 运行条件

本地记录采用 Python 3.11.18、MetaDrive 0.4.3 配套资产、Panda3D 1.10.13 和 NumPy 1.26.4。采用无界面物理闭环，10 Hz 记录。源码包不含 Python 环境、引擎资产、完整历史仓库、Windows 安装程序或模型权重。所有命令均为 Bash，保留 Python 断言与文件的 LF 换行。可按资源情况降低并行数。

`source` 已是 M 版驾驶、Studio 和验证代码子集。已有干净的 L 版开发树时，可用 `git apply --check "$E/R23M.patch"` 检查后执行 `git apply "$E/R23M.patch"`。从 G 试用版本 `12270dafcde3e17bfcdee480907ef096015c4a6f` 起步时，按 H、I、J、K、L、M 顺序应用包内补丁。不要对包内现成的 M 源码重复应用。

## 从存档核对

在解压根目录执行以下命令。需要已安装相应依赖。前两行只需 Bash 和 sha256sum。

```bash
export E="$PWD"
sha256sum -c SHA256SUMS.txt
cd "$E/source"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest discover -s studio/driving
for t in h j k l m; do python -m unittest discover -s tools/studio_$t; done
python studio/smoke_drive.py
python studio/smoke_drive.py --long
python tools/studio_m/campaign.py verify "$E/round_m23" --workers 4
python tools/studio_m/paired.py "$E/round_m23" > "$E/paired-check.json"
python tools/studio_m/diagnostics.py "$E" --workers 2 > "$E/diagnostics-check.json"
python tools/studio_m/stability.py "$E" known > "$E/known-check.json"
python tools/studio_m/stability.py "$E" blind > "$E/blind-check.json"
python tools/studio_m/compare.py "$E" "$E/replay-check.html"
cmp "$E/known-check.json" docs/development/R23M/known-stability.json
cmp "$E/blind-check.json" docs/development/R23M/blind-stability.json
cmp "$E/paired-check.json" docs/development/R23M/paired.json
cmp "$E/diagnostics-check.json" docs/development/R23M/diagnostics.json
cmp "$E/replay-check.html" "$E/AutoDrive-R23-M.html"
```

- `verify` 复原输入，校验控制器和生成器指纹、回归记录、轨迹哈希、逐场得分。返回码 1 既可能是校验异常，也可能是全部数据相符而 M 留有未通过场景。结合错误栈和末尾汇总判断。L 盲测对照单独报告。
- `paired.py` 只计算长路对照，保留失败场景。对照来自 L 已核验的固定记录和 M 同批重新实跑的 L 随机长路。短路仍用 J 的短路规划器，单独检查。
- `diagnostics.py` 逐帧还原五条重点路线在 L、M 下的传感器延迟和噪声，复算转向、踏板、目标车道和事件。输入原始周车位置，不能用该方法推出替换控制器后的反事实轨迹。
- `stability.py` 按实测长路事件统计快速返回。已知长路中 9 条 L 原始文件与 M 完全相同，按 SHA-256 对照后复用，另外 9 条单独附在 `round_l23`。
- `trial_m23` 和 `trial2_m23` 留存前两版的规划器、试验脚本、完整回归分数和部分重点轨迹。两版均未抽取盲测。若需重跑，在 M 的独立副本中分别用对应目录的两个 Python 文件替换 `studio/driving/planner_m23.py` 和 `tools/studio_m/campaign.py`，只运行下一节的第一行。这两个试验版本都不用于 Studio 默认驾驶。

## 从头运行物理闭环

使用新目录保留原记录。以下先跑全部固定回归，再使用已经公开的 M 清单复跑同一批随机路线。

```bash
python tools/studio_m/campaign.py regress "$E/repeat-known" --workers 4
mkdir -p "$E/repeat-pairs/cutins"
cp "$E/round_m23/"{regression,manifest}.json "$E/repeat-pairs/"
python tools/studio_m/campaign.py run "$E/repeat-pairs" --workers 4
```

第二组目录只重跑清单内 8 对长路和 12 条强切入。若需在该目录执行全量 verify，还要复制原版 regression.json 对应的全部固定回归轨迹，保持相对路径不变。跨环境重跑可能因引擎、浮点运算和压缩库差异改变轨迹或文件摘要。

另起独立批次时，在新的目录先通过 regress，然后对同一目录各执行一次 seal 和 run。seal 核验固定轨迹，生成一枚新随机令牌并封存道路、车流和源码指纹。任何已运行的场景均应保留。当前脚本只排除了 M 之前的开发和盲测历史，下一版本须将本批清单也加入去重范围，并改用新编号。
