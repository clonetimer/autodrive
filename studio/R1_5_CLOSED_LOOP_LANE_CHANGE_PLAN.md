# AutoDrive Studio R1.5：自主变道闭环执行与实证评估

## R1.4 收口基线
- R1.4 PR #73 已 squash merge 至 main，merge commit：05aa51bd55e73f3b153e3936a781d1488c2630d1。
- R1.4 自定义实验参数、MetaDrive 场景采集/归档/回放、LC-2 参考决策、LC-3 离线状态机和事件统计已通过六组 CI。
- R1.4 LC-3 的执行状态仍是 offline candidate；不得把状态机事件解释为真实车辆已执行的变道。

## 目标
在独立 MetaDrive 探索 worker 中显式启用 LC-3 action adapter，验证从观测、决策、候选、动作适配到实际仿真反馈的闭环。只针对仿真环境，不接真实车辆。

## 冻结边界
- 不修改 R1 v4.2 模型权重、哈希或输入合同。
- 不修改 Issue #13 的正式 SOTA seeds、预算、场景、保留数据或评估协议。
- 使用独立探索 seed namespace、输出目录和实验请求 schema。
- 默认 LC-3 disabled；所有现有 R1.4 路径保持原动作不变。
- LC-3 enabled 必须显式 opt-in；方向未校准、观测缺失、候选无效时回退原模型动作并记录原因。
- 每帧分开保存 model_action、LC3 receipt、final_action、adapter provenance，禁止把 candidate receipt 当成已执行证据。

## P0：动作适配合同（本 PR）
- 新增纯函数 MetaDrive action adapter。
- 输入动作合同：[steering, longitudinal]，每项有限且位于 [-1, 1]。
- 只允许替换 steering；纵向控制保持原模型输出。
- 方向符号必须显式提供经校准配置；未提供时回退原模型动作。
- 无效 LC-3 receipt 或非 active maneuver 状态时回退原模型动作。
- 增加 disabled/enabled、纵向透传、方向符号、缺失校准、非法候选及非法模型动作测试。

## P1：MetaDrive 版本/动作方向校准
- 核实仓库锁定的 MetaDrive 0.4.3 连续动作定义和范围。
- 使用低速空旷的左右对称路线场景做正负 steering 校准。
- 校准报告记录环境版本、动作配置、路线方向、实际横向位移及符号。
- 校准未通过前不允许 enabled 模式进入 worker。

## P2：隔离闭环 smoke
- 增加独立 lane-change-run request schema 和 worker 分支。
- LC-3 enabled 与 disabled 成对运行同 seed、同初始场景。
- 每帧保存原模型动作、LC-3 候选、最终动作、应用/回退原因和实际车辆反馈。
- 先运行单回合低预算 smoke；失败完整保留，不扩大实验预算。

## P3：场景矩阵和评价
- 有益左/右变道、无收益保持、前车阻塞、后车快速接近、间隙/TTC 不足、目标车道消失、路线终止、超时和返回。
- 事件级报告：意图、动作应用、目标车道进入、稳定完成、abort/return、持续时间、横向/航向误差、最小 gap/TTC、碰撞、出界、路线完成率及速度收益。
- 所有失败回合保留；探索性结果不得冒充正式 SOTA 或安全认证。

## P4：Studio 和 Windows EXE
- 明确展示 LC-3 disabled/enabled、方向校准状态和回退原因。
- 回放叠加 model action、LC-3 candidate 和 final action。
- Windows EXE 解压安装、启动、参数设置、仿真、回放、导出全流程实机验收。
- 只有实机验收和闭环实验达到门槛后才考虑 R1.5 Release。

## 当前实施边界
当前分支只增加纯动作适配器和单元测试；尚未将其接入 worker，也尚未确认 MetaDrive steering 符号。该限制是刻意的，避免未经校准的控制量进入仿真执行器。
