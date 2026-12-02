# AutoDrive R1 Studio · 产品化 R1 / P1
仅限仿真、科研、教学；禁止实车控制。冻结 mixed300 v4.2 未通过正式性能晋升门槛。本工作台不重新训练模型。

## Windows 原生 PowerShell（新增，待实机验收）
1. 安装 Git for Windows 和 Microsoft Visual C++ 运行库；不再要求预装 Python、py.exe 或手动创建 venv。需要可访问 GitHub、Astral uv 安装源、PyPI 和 PyTorch CPU wheel 源的网络。
2. 在解压后的 `studio` 目录运行 `powershell -ExecutionPolicy Bypass -File .\\install_studio.ps1`。脚本会自动安装/调用 Astral `uv`，由 `uv python install 3.11` 管理 Python 3.11，再用 `uv venv` 创建 `.venv`，通过 `uv pip` 安装 MetaDrive 0.4.3 / CPU PyTorch / 依赖；同时校验 wheel 与 assets SHA-256，以及 R1 和 DAgger 权重。
3. 运行 `powershell -ExecutionPolicy Bypass -File .\\start_studio.ps1`，在浏览器打开终端显示的 127.0.0.1 地址，点击环境自检。
4. Windows PowerShell 启动脚本和安装脚本已加入语法 CI；这不等同于原生 Windows MetaDrive 实机通过。原生安装、Panda3D/VC++ 运行库、仿真、实时视图和导出仍需在真实 Windows 10/11 机器完成 Issue #65 验收。

## Linux / WSL2
1. 准备 Git、Python 3.11、网络，解压 Studio 包（或将 Research Kit 的 models/ 复制到 studio/）。
2. 执行 `bash install_studio.sh`。单独克隆并 checkout 冻结引擎、安装依赖和 MetaDrive assets。需要联网，不含 wheelhouse/assets。
3. 执行 `bash start_studio.sh`，打开终端显示的本地 URL（通常 http://127.0.0.1:8765）。WSL2 可从 Windows 浏览器访问 localhost。点击环境自检；必须实际加载三谱系并通过真实 reset/step，不会退回 native。
4. 选择模型与场景，开始仿真。每次固定 3 个已消费开发回合，不提供任意种子、训练、保留域、实车接口。支持停止；未完整提交任务不记为完成。
5. 结果显示实际统计、各回合、CSV/JSON、驾驶轨迹、失败记录和日志。历史保存在独立 studio_runs/ 目录。P1 不提供实时画面，P2 再实施回放与深入分析。

已有环境可执行 `python studio.py --engine /path/to/frozen-checkout --models /path/to/models --workspace /path/to/runs`。本地服务器只监听 127.0.0.1，拒绝非本地主机和无令牌写请求；不要暴露到互联网。关闭前停止任务。只支持一个并行任务，使用独占结果目录。
## 验收边界
Windows/Linux stdlib 合同测试不是 Windows 原生真实 MetaDrive 验收。Linux 真实 HTTP 集成计划执行一仿真步自检及 101 谱系弯道 3 回合，验证完整记录而非驾驶成功率达标。产品分支与冻结引擎分开 checkout。#56、封存 main 和所有保留域不动；不新增算法实验。

## P2 第一增量：自车轨迹与遥测回放

已完成运行记录支持回合切换、播放/暂停、时间滑块、实际 x/y 轨迹、车速、转向和纵向指令、GPL 权限、车道偏移及事件标记。回放 API 只读取已验收记录，核对报告、完整轨迹、动作及种子；不执行仿真、不推断未记录的道路或车辆。历史记录 P1 兼容，未完成任务不得回放。先使用固定 #57 真实产物完成浏览器验收；地图/邻车/实时画面后续须在新运行中采集实际几何。无新模型或保留域访问。

## P2 第二增量：真实道路与交通车辆回放

新运行在独立 Studio 子进程中包装原始评估器的环境工厂，不修改冻结引擎、动作、观察或终止条件。每个回合通过 MetaDrive 的 get_map_features(interval=2m) 记录车道区域、标线、边界及可用人行区域；每个仿真步同步保存真实自车、活动 BaseVehicle 的位置、朝向、长宽和速度，以及当前局部路线采样。地图不是测绘地图；不记录未进入活动车辆快照的非车辆物体。新运行必须完整提交场景文件及哈希回执并通过原遥测逐帧校验；失败/取消不作为完成结果。旧 P1 记录仍显示自车轨迹，不生成虚构地图或车辆。工作台支持跟随/全局俯视回放，真实物理车辆尺寸，和控制曲线同步。仍非实时视频。固定 202 谱系高压力路口三个已消费开发回合做产品集成验收，不为算法训练或晋升。通过真实仿真、Chromium 桌面/移动交互与 P1 兼容审计后生成 P2 应用 ZIP。Linux CI 不代表用户原生 Windows 实机验收。

## P3：真实 MetaDrive 实时驾驶视图（开发中）

首页常驻车辆数字样机和设备目录，展示车身、转向、纵向控制、车轮及道路环境的结构示意。设备目录是产品导航与结构说明，不代表 CAD 或实车装配。单次 R1 仿真运行期间，Studio 从真实 MetaDrive post-step snapshot 增量读取道路几何、自车和活动交通车辆状态，并显示俯视道路视图、车辆姿态、轨迹尾迹、速度、车道偏移、路线完成度、实际转向/纵向指令和环境事件。道路几何按 episode 单独缓存，动态帧通过本机只读 API 限频轮询。实时视图只观察，不提供人工驾驶接管、动作注入或远程控制。

实时画面是由真实 MetaDrive 状态绘制的二维俯视视图，不是三维视频流，也不播放合成动画。设备动态视图提供车辆结构示意：前轮转向跟随真实 steering action；车轮运动学动画由真实车速映射（假设轮半径 0.32 m，仅作可视化，不是独立轮速测量）；纵向控制只展示真实 longitudinal action。摄像头、LiDAR、Radar、IMU、GNSS 当前未接入独立传感器流，明确显示 unavailable，不生成模拟传感器读数。车辆图为示意，不是 CAD 或实车装配图。

仿真完成后自动切换至已验收的完整历史回放；旧 P1/P2 记录继续按原方式回放，不补造实时帧。取消、失败或超时任务不作为完整记录。

P3 独立产品包已构建并通过 ZIP CRC、入口文件和启动脚本清单检查：`AutoDrive_R1_Studio_P3.zip`，SHA-256 为 `3c1b569db89294b425f51287cbf02d74fbb008bb60c9b3e1aa2e493a3a783eb5`。GitHub Actions artifact ID：`15489695385`（从对应 Actions run 下载）。真实 MetaDrive 0.4.3 + Chromium 浏览器集成已通过，最近一次观察到 89 个不同 live step，运行中切换设备动态、设备状态更新、移动端设备视图和完成后历史回放通过，JavaScript errors = []。Windows/Linux 合同测试和 PowerShell 脚本语法检查通过。原生 Windows MetaDrive 实机和真人试用仍需另行验收（Issue #65）。

## P2 失败回放与历史上下文修正

将「下一次仿真设置」与「当前记录」明确分开，显示实际运行谱系、场景、种子。回放支持定位首次真实碰撞/驶离道路事件，以及跳转失败前 4 秒；无此事件的回合禁用跳转。调整曲线图文字及图例空间；新旧记录切换时清除道路/车辆元数据，避免旧记录混淆。只读使用 #59 的实际归档与 #57 旧记录测试，不重新启动模拟器。仅展示已记录事件，不作原因诊断或真实道路安全承诺。

## 产品化 R1：算法对比、科研报告与综合验收

选择同一个谱系和场景，点击「四种算法对比」。固定执行完整 R1、其 BC/DAgger 基础策略、基础＋原横向适配、独立的历史 DAgger 200k 学生。三谱系的九个 R1 组件及三个 DAgger 权重全部按原训练产物 SHA-256 校验。每种方法独立进程运行同一三个已消费开发种子、相同环境参数，无运行时规则辅助；不保证不同进程的隐藏交通状态严格相同。四种方法历史训练成本不同，不是新独立 SOTA 实验。每个回合保留成功、碰撞、出界、超时、完成度及速度，汇总报告以实际原始数据计算，导出 HTML（浏览器打开或打印）、Markdown、CSV、JSON 及每种算法原始评估/轨迹/失败记录的证据 ZIP。对比尚不提供各算法道路画面回放；单独 R1 仿真仍提供完整道路及车辆回放。失败或取消的任务不发布完整报告。

安装脚本使用冻结引擎、MetaDrive 0.4.3 wheel/assets 哈希及 CPU PyTorch 2.5.1；联网安装，非离线包。CI 从生成的 ZIP 解压，执行产品安装和启动脚本，通过真实浏览器点击环境自检及四种算法对比，验证全部 12 回合、六种导出文件字节、旧记录与新回放、失败定位及桌面/移动页面。最终包附实际报告示例与验收回执。Windows 合同测试与 Linux 实装 CI 不代表原生 Windows MetaDrive 或用户 WSL2 机器真人验收；尚需用户实机试用。仅科研教学仿真，禁止实车控制。主干、最终保留域、算法权重不改。


## 下一阶段 R1：可配置探索实验与自主变道研究（PR #69，独立开发）

工作台保留两个明确分离的入口：
- **标准基准仿真**：仍使用冻结场景参数和已消费标准 seed，保持历史结果可比。
- **自定义探索实验**：可调整目标速度（3–20 m/s）、交通密度（0–0.45）、最大步数（100–1500）、回合数（1–5）和探索 seed 起点（58000–99995）。探索结果单独标记 `exploratory_noncanonical`，不混入标准基准或四算法比较。

自定义探索参数、真实运行配置、模型身份及 lane-position diagnostics 会随历史记录保存。lane-index transitions 仅为位置诊断，不直接等于真实变道动作。

### 自主变道限制与后续研发
当前 R1 v4.2 的纵向残差不控制横向变道战术；横向仍由冻结 lateral stack 产生。state v4 缺少显式左右候选车道可用性、目标车道前后车间隙/TTC 和变道收益特征。因此，单纯提高目标速度或交通密度不能可靠地让车辆自主变道。不得通过打开 route_assist 或 safety_supervisor 冒充策略能力。

后续以 Issue #70 为主线：定义 state-v5 lane-change observation，建立变道有益/无益的成对场景，研发独立 keep/change-left/change-right/return 策略候选，并与冻结 v4.2 baseline 对照。新候选使用独立 checkpoint 和 SHA-256；不覆盖已发布权重，不改标准评估协议。
