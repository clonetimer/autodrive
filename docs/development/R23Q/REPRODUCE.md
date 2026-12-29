# R2.3-Q 复核方法

使用 P 试用版 [5fd57b4](https://github.com/clonetimer/autodrive/commit/5fd57b4503a7a16f6d94ef3e97c592a593c63707) 的 Python 3.11.18、MetaDrive Simulator 0.4.3、NumPy 1.26.4、Panda3D 1.10.13 及 0.4.3 资产。依赖和资源摘要分别见 tools/studio_p/windows.txt 与 tools/studio_p/windows.py。在仓库根目录运行命令，保持 LF 行尾和 Python 断言开启。重现封存记录应检出对应控制器提交。以下命令以 Bash 为例。

## 工作台

运行 `python studio/studio.py`，选择 P 或 Q 即可用相同种子做两次实验。原先只提供场景、种子、长度的请求仍选择 P。实验版本在历史记录、回放和 JSON 中留存。正式 Windows 预览包未包含此开发分支。

~~~bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest discover -s studio
python -m unittest discover -s studio/driving
for name in h j k l m n o p q; do python -m unittest discover -s "tools/studio_$name"; done
python studio/smoke_drive.py --planner Q
python studio/smoke_drive.py --planner Q --long
python tools/studio_q/browser.py
~~~

浏览器测试需要 Playwright 和 Chromium。可用 --python 指定物理引擎解释器，用 --chromium 指定浏览器。Studio 的随机种子用于生成道路。报告中的归档编号用于查找已冻结的输入参数，直接将编号填入 Studio 种子框不会生成相同的路形与车流。

## 固定与盲测

在空目录名上运行 regress。它复用全部 150 条已公开 P 输入并重新运行 Q 物理闭环。保持原有检查，并额外核对 103003 的变道完成和撤销次数、100003 的高冲击帧、区间和积分。probes 在 101007 的已公开道路上用 15 组干预重新运行 P 和 Q。两者都通过后才抽取新输入。

~~~bash
E="$PWD/round_q23"
python tools/studio_q/campaign.py regress "$E" --workers 4
python tools/studio_q/probes.py run qprobes --workers 4
python tools/studio_q/probes.py verify qprobes --workers 4
python tools/studio_q/campaign.py seal "$E"
python tools/studio_q/campaign.py run "$E" --workers 4
python tools/studio_q/campaign.py verify "$E" --workers 4
python tools/studio_q/quality.py "$E" > "$E/quality.json"
~~~

新抽样使用密码学随机源生成令牌。每份清单只可封存一次。主盲测沿用原来的 12 条长路与 16 条双车切入，另有 8 条跟停和启停。所有新路形、车流均与既有抽样排重。独立意图试验另取 6 个路形，每个路形复用同一感知种子和初始条件，分为退回、并入、停顿后并入 3 个分支。同一组内的 3 个分支不应当作 3 个独立路形。每条输入分别执行 P、Q 两个版本。检查实际横移幅度、跨线及末段停留，另行报告触发率。急停组按工作台原生制动、停留和再起步条件评价。单次横移组额外要求最小净距至少 2 米。

已有完整轨迹时，只需执行两个 verify 和 quality。复核将验证控制器与清单、重新生成输入、检查轨迹文件集、按原始数据重算每条评分并核对摘要。运行和复核都会保留失败。如果 Q 未通过全部测试，二者将返回 1。使用新的 seal 会得到新场景，不能用作重现既有盲测的替代办法。

## 独立组件试验

各候选只在 P 基线上替换一个模块。使用不同的输出路径，以免覆盖原始数据。导航 v3 为窄判据。预制动 A、B 两种试验保留最低制动指令，C 限制首次弱信号出现时的踏板增量。

~~~bash
for v in v1 v2 v3 v4; do python tools/studio_q/studies/ablation_run.py "$v" qnav; done
python tools/studio_q/studies/weak_study.py run a 100003 weak-a
python tools/studio_q/studies/weak_study.py run b 100003 weak-b
python tools/studio_q/studies/weak_study.py run c 100003 weak-c
~~~

制动冲击采用 P 版定义。速度按 10 Hz 二阶差分，至少一个相邻纵向指令低于 −0.04 时记录绝对值。连续超过 5 m/s³ 的帧合并为一个高冲击区间。积分按绝对冲击乘以采样周期求和，同时保留每公里和每分钟制动时间的区间发生率。未改变原有的碰撞、间隙、终点稳定、导航或舒适性阈值。
