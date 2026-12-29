# R2.3-R 本地复核

本轮使用 Python 3.11.18、MetaDrive Simulator 0.4.3、NumPy 1.26.4、Panda3D 1.10.13 和 MetaDrive 0.4.3 资产。沿用 [P 的环境依赖](../../../tools/studio_p/windows.txt)。保持 LF 换行，启用 Python 断言。以下示例在检出的仓库根目录执行，工作目录位于本地。可调整进程数。

## Studio 与单元测试

~~~bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest discover -s studio
python -m unittest discover -s studio/driving
for name in h j k l m n o p q r; do python -m unittest discover -s "tools/studio_$name"; done
python studio/smoke_drive.py --planner R
python studio/smoke_drive.py --planner R --long
python tools/studio_q/browser.py --with-r
python studio/studio.py
~~~

浏览器检查需要 Playwright 和 Chromium。用 --python 和 --chromium 可分别指定仿真解释器和浏览器。工作台未指定版本时为 P。选 R 并选择 5、7.5 或 10 公里后，持续车流与新的长路规划一起生效。短路 R 沿用 Q 的控制器。学习策略仅在下列专用试验中运行。记录编号索引的是完整输入，不能直接当作 Studio 的生成种子。

## 核查已经保存的物理轨迹

将本轮学习与工程归档解压到同一目录，形成 rl_r、round_r23 两个子目录。固定回归的两个分卷分别含部分完整轨迹，需同时解压。各压缩包中的 SHA256SUMS 可在该目录用 sha256sum -c 核验。需要生成前方车流统计与交互回放时，还需解压上一阶段固定与盲测归档，得到 round_q23。它们仅用于对照，不参与本次拟合。

~~~bash
D=tools/studio_r
for split in train dev blind; do python "$D/inspect_rl.py" rl_r "$split" --workers 4; done
for stage in check dev-check verify; do python "$D/credit.py" rl_r "$stage" --workers 4; done
python "$D/paired_rl.py" rl_r
python "$D/check_splits.py" rl_r round_r23
python "$D/campaign.py" verify round_r23 --workers 6 --rl rl_r/blind.json
python "$D/front.py" fixed --out fixed-rechecked.json
python "$D/front.py" blind --out blind-rechecked.json
python "$D/review.py" round_q23 round_r23 rl_r review-local.html
~~~

策略复核从保存的各帧位置、速度、航向重新生成观测和动作，逐帧比对指令，重建决策记录，按原始物理结果复算指标。训练复核重新拟合并检查模型内容一致。工程复核逐条读取原生轨迹并重算评分。若独立测试有失败，相关脚本保留记录并返回非零。检查日志和记录后继续核查其他部分，不能替换输入。复核与从头启动物理引擎是不同的操作。

## 从头开展一次新的试验

以下示例使用新目录，并生成新的留出样本。复现已披露的盲测应使用原归档或已封存的输入文件。已披露的样本后续作为回归样本。后续新专项须将本轮各输入从候选集中排除。

~~~bash
D=tools/studio_r
L=local_learning
E=local_engineering
python "$D/episodes.py" "$L" collect --workers 4
python "$D/learn.py" "$L"
python "$D/episodes.py" "$L" dev --workers 4
python "$D/inspect_rl.py" "$L" train --workers 4
python "$D/inspect_rl.py" "$L" dev --workers 4
python "$D/inspect_rl.py" "$L" seal
python "$D/episodes.py" "$L" blind --workers 4
python "$D/inspect_rl.py" "$L" blind --workers 4
python "$D/sequence.py" "$L" --workers 4
python "$D/credit.py" "$L" train --workers 4
python "$D/credit.py" "$L" dev --workers 4
python "$D/credit.py" "$L" check --workers 4
python "$D/credit.py" "$L" seal
python "$D/credit.py" "$L" run --workers 4
python "$D/paired_rl.py" "$L"
python "$D/campaign.py" regress "$E" --workers 6
python "$D/campaign.py" seal "$E" --rl "$L/blind.json"
python "$D/check_splits.py" "$L" "$E"
python "$D/campaign.py" run "$E" --workers 6 --rl "$L/blind.json"
python "$D/campaign.py" verify "$E" --workers 6 --rl "$L/blind.json"
~~~

初次采集遇到进程池停滞。本次通过 recover.py 从已落盘的前 192 条完整轨迹重新核验指令和事件，仅补采未完成的输入。最终全部 640 条通过逐帧核验。正式脚本使用 spawn 进程池。正常采集无需恢复步骤。

首轮与补充学习分别见 [首轮方案](PROTOCOL.md) 和 [连续动作方案](CREDIT.md)。统计时保留没有投票和没有行为差异的道路。按道路汇总四分支收益差，使用固定随机种子和 10,000 次道路级有放回重采样计算描述性区间，双侧符号检验只计绝对差异超过 1e-7 的道路。真实变化集中时区间受少数道路支配，不能外推到实际道路。

## 收油修正的专项复跑

解压独立道路归档中的 stop_recheck 和 stop_extra 目录，保留原学习归档中的全部基准轨迹。执行以下两条命令。新采集时使用尚未创建的输出目录，将 verify 改为 run。

~~~bash
python tools/studio_r/stop_probe.py rl_r stop_recheck verify --workers 4
python tools/studio_r/stop_probe.py rl_r stop_extra verify --extra --workers 4
~~~

该附加逻辑不进入主控制器和任何学习策略。设计和时序见 [急停复查](STOP.md)。生成交互回放需要 stop_recheck 目录，可以通过 --stop 指定位置。

## 近距离切入急停压力测试

使用独立道路归档内的 stop_stress 目录。若需要新抽取一组压力输入，在新的输出目录名上依次使用 seal 和 run。已封存输入只用于复核。

~~~bash
python tools/studio_r/stress.py rl_r round_r23 stop_stress verify --workers 4
~~~

## 披露后的制动响应回归

将独立道路归档中的 stop_ramp、stop_stress、stop_extra 和 stop_recheck 解压到同一目录。运行回放生成器时，默认在当前目录查找这些归档。需要时用 --ramp、--stress、--stop 指定其他位置。

~~~bash
python tools/studio_r/ramp.py rl_r stop_stress stop_ramp verify --workers 6
~~~

验证时使用原生传感器观测重算控制序列。需要重新启动仿真时，将输出目录换为新目录并把 verify 改为 run。全部 80 条急停输入在改动前已经披露，本轮重跑只计算回归效果。

## 踏板过零后的附加复查

最后一批收油与制动连续性复查数据位于独立道路归档的 stop_transition 目录。生成回放时使用默认目录，或用 --transition 指定位置。stop_ramp 与 stop_transition 的校验均读取已披露输入。每次处理 80 条道路、184 条轨迹。原始失败会导致对应脚本返回非零。

~~~bash
python tools/studio_r/transition.py rl_r stop_stress stop_ramp stop_transition verify --workers 6
~~~

## 低速制动附加验证

将低速制动归档的 stop_standstill 与上述目录并列放置。生成逐帧回放需要全套对照轨迹，目录名可用 --standstill 覆盖。运行以下命令核对最后一个候选。

~~~bash
python tools/studio_r/standstill.py rl_r stop_stress stop_transition stop_standstill verify --workers 6
~~~

## 归档清单

[完整文件校验值](SHA256SUMS.txt) 可用来核对离线交付物。归档保持原始目录，解压到同一目录。浏览器回放已在 1280 和 360 像素宽度下逐一检查 23 个窗口、关键帧定位、前后帧、首尾和曲线点击。无需启动服务器。

| 文件 | 内容 |
|---|---|
| AutoDrive-R23R.html | 可直接打开的离线对照回放 |
| R23R-Studies.zip | 14 份车流、弱信号和导航组件对照轨迹 |
| R23R-Fixed-A.zip 与 R23R-Fixed-B.zip | 共 204 条固定轨迹及输入、评分和前车覆盖 |
| R23R-Learning.zip | 2,176 份物理轨迹及两轮学习、验证和独立测试记录 |
| R23R-Blind.zip | 72 条独立工程轨迹，收油、压力和制动衔接试验及复核日志 |
| R23R-Standstill.zip | 低速制动候选的 184 条轨迹、汇总及最终检查日志 |
