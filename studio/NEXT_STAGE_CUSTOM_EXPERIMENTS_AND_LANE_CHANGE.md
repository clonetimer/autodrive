# AutoDrive 下一阶段：可配置探索实验与自主变道能力 R1

## 目标

在不破坏已发布 AutoDrive R1 Studio 1.1 和冻结 R1 v4.2 基准的前提下：
1. 为非开发者提供受约束的实验参数设置。
2. 诊断“变道更优但车辆不主动变道”的原因。
3. 研发独立的自主变道候选策略，并与冻结 R1 做同场景、同 seed 对照。

## 当前实现审计（来自 main）

### 工作台配置现状
- UI 原来仅暴露模型谱系和九个预设场景。
- `studio/contract.py:PROFILES` 固定每个场景的地图、交通密度、目标速度、最大步数和三个 seed。
- `request()`、`verify_report()` 和 `worker.py` 会校验上述固定值，避免更改已冻结基准。
- `EnvConfig` 已支持 MetaDrive map、traffic density、target speed、max steps 等参数；但 Studio 的 R1 checkpoint 输入合同固定为 MetaDrive + state v4 + 单车 + 6 邻车。
- 因此新设置不能直接覆写标准基准请求，否则会破坏历史结果可比性。

### 当前策略为何不主动变道（代码结构判断）
- Studio 加载的 `GatedFactorizedDrivingAgent` 由已冻结的基础策略、学习式横向 Route Adapter 和 v4.2 纵向残差组成。
- v4.2 的纵向模块明确保持横向转向输入的结构性透传；横向行为来自原有 lateral stack。
- 当前 observation state v4 由自车状态、当前路线预览和按距离排序的最近 6 个邻车组成；没有显式的左/右候选车道可行性、目标车道前后车间隙、目标车道 TTC 和变道收益特征。
- MetaDrive snapshot 的 route 是当前 reference lane 的路线采样；当前策略没有独立的“保持车道/左变道/右变道”战术决策接口。
- 因此，仅提高目标速度或增加交通密度，不会可靠地产生自主变道能力；不应通过调大 steering、打开 route_assist 或 safety supervisor 来伪装变道能力。

以上为源码结构审计结论；“在哪些场景中没有变道”仍需基于逐帧数据完成定量验证。

## 本 PR 已实施

### A. 自定义探索实验（不改变基准）
- 标准基准按钮保持原有 request/schema/seed/profile，不变。
- 新增独立 `custom-run` 请求 schema：`r1_studio_custom_request_v1`，结果标记 `exploratory_noncanonical`。
- 可配置参数：
  - 目标速度：3–20 m/s
  - 交通密度：0–0.45
  - 最大仿真步数：100–1500
  - 回合数：1–5
  - 探索 seed 起点：58000–99995（与冻结标准 seed 区间隔离）
- 每条探索记录保存完整参数；仍固定 MetaDrive、state v4、原始模型权重、单车；不启用训练、route assist、安全监督或保留域。
- 自定义探索结果不参与四算法基准统计，不得称为 benchmark/SOTA 结果。

### B. 车道位置诊断
- 真实 MetaDrive scene frame 新增 lane_index、lane_count、lane_offset_m、road_offset_m。
- 报告统计 lane-index transitions，并明确标注“仅为 lane-index 变化，不等于已验证的变道动作”。
- 该数据用于初步筛查，不把道路连接处 lane index 重置误判为真实横向变道。

## 自主变道候选研发路线（下一子阶段）

### LC-0：诊断与场景冻结
建立一组专门的“变道有益/无益”成对场景：
- 前车明显低于目标速度、左/右邻道有安全空隙；
- 前车较慢但相邻车道后车高速接近；
- 相邻车道无收益或交通更慢；
- 两侧均拥堵；
- 匝道/车道终止导致路线约束；
- 完成超车后安全回归原车道。

每类使用独立探索 seed；记录 ego 和全部交通车辆的世界坐标、速度、航向、lane geometry、控制量和事件。

### LC-1：补充可决策的观测
在不改变 state v4 的前提下，定义独立 state v5 / lane-change observation：
- 左/右候选车道是否存在、是否与路线连通；
- 候选车道前车/后车相对距离和相对速度；
- 前后向 TTC / 可用间隙；
- 目标车道与当前车道的速度收益；
- 变道过程中的横向位置、航向误差和目标车道进度。

必须有明确单位、坐标系、缺失值编码和版本合同。

### LC-2：独立策略候选
- 保留 AutoDrive R1 v4.2 作为冻结 baseline。
- 建立独立 maneuver decision（keep / change-left / change-right / return）与连续车辆控制的候选策略。
- 先建立透明、可审计的 gap-acceptance / TTC 参考基线，再训练或蒸馏学习式决策；不得将规则参考基线冒称为原始 R1。
- 新策略使用独立 checkpoint、独立 SHA-256、独立训练数据与配置；不覆盖已发布模型。

### LC-3：量化验收
至少报告：
- 有益场景主动变道率；
- 不应变道场景的错误变道率；
- 变道完成率、持续时间、横向加速度；
- 最小前/后向 TTC、最小间隙；
- 碰撞率、驶离道路率、路线完成度、平均速度；
- 变道后收益及超车后回归原车道成功率；
- 每个 seed 的逐帧轨迹与事件证据。

### LC-4：进入工作台
只有候选策略完成训练、独立验证和风险对照后，才将其作为可选模型谱系接入工作台；UI 显示策略版本、权重 hash、观测 schema 和训练来源。基准比较必须在同一场景、同一 seed、同一环境参数下执行。

## 禁止事项
- 不改写已发布 R1 v4.2 checkpoint、冻结源码或标准 seed。
- 不把 route_assist / safety_supervisor 当作自主变道能力。
- 不用仅有 lane_index 变化来宣称成功变道。
- 不把自定义探索结果混入标准 benchmark。
- 不在没有独立权重与验证证据时把候选策略命名为 AutoDrive R1 新版本。
