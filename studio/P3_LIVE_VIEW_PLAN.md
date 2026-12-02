# AutoDrive R1 Studio P3：真实 MetaDrive 实时驾驶可视化

> 状态：实施分支；本文件是 P3 技术合同，不代表功能已完成。
> 范围：只读实时观测。仅限仿真研究、教学；禁止实车控制。

## 1. 当前基线

Studio 已有本地浏览器工作台、独立仿真 worker、环境自检、固定开发场景、模型哈希核验、真实 MetaDrive 0.4.3 运行、运行历史、P2 道路/车辆几何记录与离线回放、失败定位、四方法对比和报告导出。

现有 `SceneRecorder` 在仿真结束且原始评估完整提交后才写入 `scene_record.json`。浏览器因此只能在运行完成后回放，不能把它描述为实时可视化。

## 2. P3 用户体验目标

在「开始仿真」后立即进入运行中视图：

- 真实道路几何、路线、自车和当前活动交通车辆；
- 自车位置、朝向、速度、车道偏移、路线完成度；
- 实际转向/纵向指令、仿真时间与 step；
- 碰撞、驶离道路、到达目标等环境实际事件；
- 明确显示数据更新时间与运行状态。

任务完成后切换为已提交的完整历史回放；停止、失败或超时显示不完整状态，不将部分数据伪装成完整结果。四算法对比继续使用其独立报告，不混入单次实时视图。

## 3. 数据流与实现约束

```text
真实 MetaDrive worker
  └─ SceneRecorder.reset / step
       ├─ 原有评估 telemetry（保持不变）
       ├─ 有界 live snapshot（新增，只读）
       └─ 任务完成后原有 scene_record.json + 完整性回执
             │
             ▼
本地 Studio HTTP 服务
  └─ GET /api/live/{run_id}（只读、仅本机、运行 ID 校验）
       │
       ▼
浏览器实时视图（限频轮询）
```

实现原则：

1. 实时数据只从 `SceneRecorder` 所包装的真实 MetaDrive post-step snapshot 派生；不得合成车辆运动或道路。
2. 不改变 agent action、observation、reward、termination、evaluation runner 或冻结 engine。
3. live 文件采用原子替换或可恢复的追加协议；每个快照包含 schema、run_id、source commit/tree、backend、step/time、地图引用、最新 ego/traffic、事件与 telemetry 对齐字段。
4. 对快照频率、历史轨迹尾迹长度、车辆数、地图顶点数和文件字节数设置硬上限；浏览器只取最新状态及有限尾迹，不下载无限增长文件。
5. 读接口只接受已登记的 24 位运行 ID；拒绝路径参数、符号链接、越权文件和未授权写入。
6. 浏览器轮询不得阻塞 worker；快照不可用时显示等待/断流提示，不回退到动画。
7. 完成时仍以原有完整报告、场景文件及 SHA-256 marker 为验收依据；live snapshot 不能替代正式记录。
8. 历史 P1/P2 记录没有 live 文件时保持原有离线回放兼容。

## 4. 生命周期合同

- `queued/running`：显示 live 视图；若尚无首帧，显示「等待真实仿真帧」。
- `complete`：停止轮询，加载已验收的完整场景回放。
- `cancelled/failed/timeout`：停止轮询，标记「记录不完整」；不得生成完整回放标记。
- 切换历史记录：先清空当前 live snapshot、canvas、计时器、事件和选择状态，再加载目标记录，禁止跨运行串帧。
- 浏览器断线：worker 继续原任务；重连后仅读取最新快照，不补造中间帧。
- 工作台退出：遵循现有任务停止语义，不改变其取消回执。

## 5. 当前实施状态（2026-12-01）

### 设备图示与实时动画增量（Issue #64）
- [x] 增加「道路实时 / 设备动态」双视图，保留原道路实时画布。
- [x] 增加常驻车辆数字样机与设备目录；实时设备视图提供更完整的车辆结构 SVG、车身/转向/车轮/纵向控制/交通环境设备卡片。
- [x] 前轮转向示意绑定真实 steering action；车轮转速示意按真实 speed 与明确的假设轮半径进行运动学映射。
- [x] 纵向控制只显示真实 longitudinal action；不伪造油门、制动器或独立轮速传感器状态。
- [x] 摄像头、LiDAR、Radar、IMU、GNSS 未接入时明确标注 unavailable；整体视觉采用深色工程工作台风格。
- [x] 浏览器验收脚本检查常驻设备目录、实时设备动画、移动端设备视图和回放切换。
- [x] 修复真实浏览器验收中发现的根因：Studio 静态资源白名单遗漏 `/live.js`，导致浏览器出现 `R1Live is not defined`；现已加入资源映射，并在集成脚本中增加 `/live.js` HTTP 200 检查。
- [x] 真实 MetaDrive 0.4.3 + Chromium 浏览器验收通过（run 46644709363）：观察到 87 个不同 live step；仿真运行中切换设备动态成功；step 60 设备状态已更新；转向 action、车速映射、传感器未接入标识、移动端布局和完成后历史回放均通过；JavaScript errors = []。证据 artifact：15487166729。
- [ ] 真人桌面/移动端视觉验收待完成。



- [x] P3-A 基础：新增 `live.json` 有界快照契约、真实 SceneRecorder step 快照发布（每 3 个仿真步及终止步）、运行 ID/源码/backend/地图/自车/交通车辆/控制动作/事件/有限轨迹尾迹。
- [x] P3-B 基础：新增本机只读 `GET /api/live/{run_id}`，只允许已登记 run 的单次仿真记录，并以 receipt 生命周期状态覆盖 live 状态。
- [x] P3-C 初版：新增实时道路/车辆 canvas、速度/控制/路线指标、视角选择；运行中自动切换实时视图，完成后切换到完整历史回放。
- [x] 新增 live snapshot schema、来源、动作、事件、轨迹顺序、符号链接和文件大小验证；新增 Windows/Linux 合同 CI。
- [x] P3-A/B/C 真实 MetaDrive + Chromium 集成验收通过（run 46644709363）；浏览器实际读取多个不同 step 并完成设备动态切换及历史回放。
- [x] 原始 P1 归档兼容性审计通过（run 46646035045）；没有重新运行历史仿真，原始归档哈希和轨迹回放完整性通过。
- [x] 修复模型物化脚本：按冻结归档 ID/SHA256 提取三条谱系 DAgger checkpoint，并执行 `check_comparison_models`；修复后的流水线已证明 9 个 R1 anchor 与 3 个 DAgger 对照权重全部通过校验。
- [x] 原始 P1 归档兼容性审计在 run 46646035045 中通过。
- [x] P3 独立产品 ZIP 构建通过（run 46647881771）：模型物化（9 个 R1 anchor + 3 个 DAgger 对照）、真实 MetaDrive + Chromium、原始 P1 归档审计、ZIP CRC 与产品入口/Windows 启动脚本清单检查全部通过。
- [x] 产品包：`AutoDrive_R1_Studio_P3.zip`，SHA-256 `3c1b569db89294b425f51287cbf02d74fbb008bb60c9b3e1aa2e493a3a783eb5`；GitHub Actions artifact ID `15489695385`。
- [x] 浏览器/历史兼容性证据 artifact ID `15489830226`；真实浏览器观察到 89 个不同 live step，设备动态运行中切换和历史回放通过。
- [ ] 原生 Windows MetaDrive 实机验收和真人试用仍未完成（Issue #65）。
- [ ] 原有 P1/P2/四方法对比/导出完整回归尚未执行。
- [x] 新增 `install_studio.ps1` / `start_studio.ps1`，提供 Windows 原生 PowerShell 安装/启动入口；安装时校验冻结源码、MetaDrive wheel/assets、R1 与 DAgger 模型哈希。
- [x] Windows 安装统一迁移到 Astral uv 管理 Python 3.11、venv 和依赖；MetaDrive wheel 不使用不存在的 `uv pip download` 子命令，改为读取 PyPI 版本元数据、核对 PyPI digest 与冻结 SHA-256 后下载，再由 `uv pip install` 安装。
- [x] uv wheel 下载流程修复：不再调用不存在的 `uv pip download`，改为通过 PyPI JSON 获取固定 wheel URL，校验 PyPI digest 和冻结 SHA-256 后下载。
- [x] MetaDrive assets 校验修复：临时 `verify_assets.py` 显式接收冻结引擎目录并加入 `sys.path`，解决 Windows `ModuleNotFoundError: No module named 'src'`。
- [x] Windows/Linux 合同 CI 通过（run 46667717180）；P1 CI 通过（run 46667717268）。
- [x] 完整 P3 集成与产品 ZIP 构建通过（run 46667717398），包含真实 MetaDrive + Chromium、P1 归档审计、ZIP CRC 与 PowerShell 安装脚本文件清单。
- [x] 最新产品 ZIP：`AutoDrive_R1_Studio_P3.zip`，SHA-256 `a5aa83ba50932835aefe58a6d52d05777ba272529d0386d1862fc73dc0360b19`，Artifact ID `15499152043`。
- [x] Windows 原生运行首轮发现实时快照写入与 HTTP 读取并发时，`os.replace(live.json.tmp, live.json)` 遇到 WinError 5 sharing violation；worker log 确认是 live snapshot 发布阶段失败，而非仿真引擎/模型错误。
- [x] 修复 JSON 原子写入：每次使用唯一临时文件名；Windows `PermissionError` / sharing violation 最多重试 40 次、每次间隔 25 ms；无论成功失败均清理临时文件。
- [x] 增加模拟 Windows sharing violation 的单元测试，验证短暂锁冲突后成功替换且不遗留临时文件。
- [x] Windows/Linux 合同 CI 通过（run 46679893143）；Windows 与 Linux 单元测试、PowerShell AST、uv 安装器合同及 JS 语法均通过。
- [x] P1 回归通过（run 46679892912）。
- [x] 真实 MetaDrive 0.4.3 + Chromium 集成、P1 归档审计、ZIP 构建通过（run 46679893042）。
- [x] 最新产品 ZIP：`AutoDrive_R1_Studio_P3.zip`，SHA-256 `764870c49348f389ab1a6e1453d8c2cb68c2e825bb9e9ec317b2b971356f86ab`，Artifact ID `15504597891`。
- [ ] Windows 原生实机复测：需要用户替换本次修复后的产品文件/包，验证实际文件共享冲突消失，并完整完成 3 个回合、生成 scene.complete.json。
- [ ] 修复后的 Windows 原生 MetaDrive 实机重跑与真人验收仍待用户机器验证（Issue #65）。
- [x] Windows runner PowerShell AST 语法检查通过（run 46647881609）；这仅证明脚本可解析，不代表原生 Windows MetaDrive 实机 PASS。
- [ ] 原生 Windows MetaDrive 实机验收和真人试用尚未完成。

上述 [x] 表示代码已提交，不代表集成验收 PASS。

## 6. P3 实施切片

### P3-A：数据契约与增量快照
- 定义版本化 live schema、验证器、最大 payload、step/time 单调性。
- 在 SceneRecorder reset 时发布真实地图；step 后按受控频率发布最新状态及有限轨迹尾迹。
- 记录源自同一 post-step snapshot 的 ego/traffic；telemetry 字段必须与现有 evaluation trajectory 一致。
- 单元测试覆盖空帧、非法数值、超限载荷、乱序 step、错误 run_id、符号链接和任务终止。

### P3-B：只读 HTTP 接口
- 增加 `GET /api/live/{run_id}`。
- 只允许本机 Host，校验 run ID、记录目录和 live schema。
- 返回当前任务状态、最新快照、更新时间；没有数据时明确返回 waiting/unavailable。
- 不增加任何浏览器动作控制 API。

### P3-C：浏览器实时视图
- 增加运行中道路视图、自车/交通车辆、有限轨迹尾迹、速度与控制量。
- 实时/历史两种视图显式区分。
- 切换记录、停止、错误、断线和恢复行为可测。
- 桌面与移动端布局验收；不使用虚构动态效果。

### P3-D：集成验收与发布
- Windows/Linux 合同测试、Linux/WSL2 真实 MetaDrive 0.4.3 + Chromium 集成测试。
- 验证至少两个不同 step 的实时快照在仿真完成前可被浏览器读取。
- 对齐完整轨迹与场景记录；证明只增加记录，不改变动作和评估结果。
- 回归 P1 环境自检、P2 历史回放/失败定位、四方法比较、报告与证据导出。
- 用户原生 Windows 实机测试单独登记；CI 不能替代。

## 7. 明确不在本阶段范围

- 不增加训练入口、超参数编辑或在线模型更新。
- 不增加人工遥控、动作注入、驾驶接管或实车接口。
- 不增加任意场景/任意种子运行；不扩展或重用保留评估域。
- 不改 AutoDrive R1、SOTA-R1 算法研究协议、冻结权重、冻结引擎和现有结果。
- 不宣称实车安全、法规认证或道路部署能力。

## 8. 完成判据

只有当真实 MetaDrive 运行期间浏览器能读取并显示随 step 更新的真实道路/车辆状态，生命周期和数据一致性测试通过，且 P1/P2/对比/导出回归全通过，才可标记 P3 PASS。仅有离线轨迹回放、静态截图或模拟动画均不算通过。

 
### UI-R1.6：实验身份与复现信息
- [x] 运行详情 API 返回原始冻结 request.json（只读），不复制/改写实验请求。
- [x] 结果页新增「实验身份与复现信息」面板：运行编号、任务类型/状态、模型谱系、场景、seed、后端、观测规格、冻结源码提交、组件权重 SHA-256、开始/结束时间、训练/保留域访问声明。
- [x] 四算法比较详情逐方法展示各算法 checkpoint SHA-256。
- [x] 增加复制运行编号操作，便于报告、日志与历史记录交叉追溯。
- [x] 浏览器和安装包验收增加 provenance panel 检查。
- [ ] 最新 UI-R1.6 合同、P1/P2/P3 和安装包完整回归待通过（head 1b5ac8a）；真人桌面/移动端可用性验收仍待用户完成。

### UI-R1.6 回归修正记录
- [x] P3 实时浏览器回归发现 provenance 面板检查后，测试脚本仍在结果页操作仅在历史页可见的搜索框，触发 Playwright visibility timeout；不是产品运行故障。
- [x] 修正验收流程：检查运行详情 provenance 后，显式返回「历史记录」页，再清理和操作历史筛选控件。
- [ ] 修正后的 P1/P2/P3、安装包验收全部通过后，才关闭 UI-R1.6；真人 Windows/桌面验收仍单独登记。

- [x] UI-R1.6 provenance panel normalizes single-run request and comparison envelope request; displays actual lineage/scene/seed/backend/model/source commit+tree and per-method checkpoint digest map. Observation spec is read from verified result env_config; if absent, explicitly shown as unrecorded rather than inferred.
- [x] Installed-product acceptance asserts comparison lineage, scene and actual seed are visible.


# UI-R1 综合收敛检查点（2026-12-02）

本节为当前 feature 分支的最新状态快照；早期 P3 记录中的“尚未执行”是历史记录，不覆盖以下新证据。

## 已通过的自动化验收

| 验收层 | Run | 结果 | 覆盖 |
|---|---:|---|---|
| P1 | 46845342554 | PASS | Windows/Linux 合同与 P1 回归 |
| P2 | 46845342716 | PASS | 历史归档回放 |
| P3 live contracts | 46845342811 | PASS | Windows/Linux live-view 合同 |
| P3 real MetaDrive | 46845342795 | PASS | MetaDrive 0.4.3 + Chromium 实时浏览器集成 |
| Installed product | 46845342557 | PASS | 安装、启动、环境自检、四算法真实比较、12 回合、报告/下载哈希、历史记录、桌面/移动端验收 |

Installed product artifacts:
- Product: `AutoDrive-R1-Studio-R1`, artifact ID `15587486499`, SHA-256 `45b43682d576b10fbaac96ac1b20d7343557c1c64b90febbc6abfe41ec14da14`.
- Evidence: `r1-studio-product-acceptance-evidence`, artifact ID `15586876406`, SHA-256 `01e52f94fb99f5caeff1557b8add84df55fa154e7f7e38912732ef029a5ab550`.

## 当前产品范围已实现
- 四区域导航：工作台、实时监控、实验结果、历史记录。
- 真实 MetaDrive 实时道路视图和设备动态示意；未接入传感器明确标注 unavailable。
- 历史记录搜索、状态/类型筛选和单回合回放。
- 曲线、回放游标、轨迹和事件时间线联动。
- 四算法同场景同 seed 世界坐标轨迹叠加和同步仿真步遥测。
- HTML/Markdown/CSV/JSON/证据 ZIP 导出。
- 实验身份与复现信息面板，显示真实请求、模型身份、源码 commit/tree 和逐方法权重哈希。

## 收敛阶段剩余项（不得由 CI 代替）
- [ ] 用户 Windows 原生环境用最新产品包完成一次完整验收：安装/升级、环境自检、至少一轮真实 MetaDrive 单次仿真、四算法比较、HTML/ZIP 导出、历史回放；确认 Windows live snapshot 文件锁修复在本机有效。
- [ ] 用户真人桌面操作评估：首次使用者是否能独立完成配置、自检、运行、结果查看和导出。
- [ ] 用户视觉验收：1440px/1280px 桌面布局、设备动态视图、轨迹报告可读性。
- [ ] 汇总 Windows 实机回执、真人反馈和本节自动化证据后，再决定 PR #67 是否转 Ready for review；当前保持 Draft，不合并 main。

## 收敛边界
不新增训练/遥控/实车控制功能；不改冻结算法、权重、评估口径、保留域限制和现有结果。收敛期间只允许修复阻断性缺陷、可用性问题和证据/文档不一致。


## 综合收敛阶段最新验收快照（2026-12-02 09:03 UTC，commit 3e001c9）

本快照以同一 head SHA 的 Actions 结果为准，替代此前相同验收项的旧状态记录。

| 验收 | Run | 结论 |
|---|---:|---|
| P1 + Windows/Linux 合同 | 46846580174 | PASS |
| P2 历史归档回放 | 46846580202 | PASS |
| P3 live-view Windows/Linux 合同 | 46846580176 | PASS |
| P3 真实 MetaDrive 0.4.3 + Chromium | 46846580342 | PASS |
| 安装产品完整验收 | 46846580331 | PASS |

安装产品验收覆盖：原始 P1/P2 证据与 12 个模型权重校验、产品安装与启动、环境自检、四算法真实比较及 12 回合、HTML/Markdown/CSV/JSON/证据 ZIP 下载哈希、历史回放、桌面/移动端浏览器检查。各 job 全部 success。

当前产品 artifact：
- `AutoDrive-R1-Studio-R1` ID `15585818759`，SHA-256 `bbb117f14a4f95353d68b5f74b7590eb74ee4cc01f8f1dee94804d6b6bedd386`。
- `r1-studio-product-acceptance-evidence` ID `15587286574`，SHA-256 `93651d361bbf68e6b69608d13d717eecbf8366b2f5c3bf643a1e30c2a227c65a`。

### 尚未关闭的人工验收
Issue #65 仍为 OPEN。尚缺用户 Windows 原生 MetaDrive 实机完整流程和真人可用性/视觉评估。Windows 合同测试 PASS 不得替代原生 Windows MetaDrive PASS。未收到用户机器的运行回执、日志和截图前，不得关闭 Issue #65，不得将 PR #67 转为 Ready，不得合并 main。

### 收敛执行边界
- 不再增加功能范围。
- 只处理阻断性缺陷、用户反馈、可用性问题和证据/文档不一致。
- 用户完成 Windows 原生验收后，复核 Issue #65 证据，再决定 PR #67 是否转 Ready for review。
