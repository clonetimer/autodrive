# LC-0 自主变道成对场景矩阵（初始实验设计）

> 本文件定义实验条件，不是安全标准。以下数值是用于首轮场景筛选的可调初值，必须通过 MetaDrive 实际轨迹与车辆几何校准；不能直接用于实车控制。

## 1. 坐标与观测

- 所有相对位置统一转换到自车当前航向坐标系：纵向前方为正，横向按自车左/右定义。
- 车辆净间隙：中心纵向距离减去自车与目标车辆半车长之和。
- 纵向闭合速度：仅用于恒速投影 TTC；若闭合速度不大于 0，则 TTC 记为 null，而不是无穷大或安全。
- 左/右相邻侧向带是初筛代理；必须与 MetaDrive lane polygon、polyline、lane connectivity 复核后，才能标记为候选车道。
- 目标车道前后车辆分别计算，不能只看目标车道前车。

## 2. 成对场景矩阵

| ID | 条件 | 期望战术行为 | 关键观测 |
|---|---|---|---|
| LC-BL-01 | 本车道前车显著慢于目标速度；左侧前后间隙充足 | 评估向左变道 | 前车速度差、左前/后间隙、左后 TTC、完成后收益 |
| LC-BR-01 | 与 BL-01 镜像，右侧间隙充足 | 评估向右变道 | 右前/后间隙、右后 TTC |
| LC-NB-01 | 相邻车道速度不高于本车道 | 保持当前车道 | 目标车道预期速度收益 |
| LC-NB-02 | 左右相邻车道均拥堵或前方间隙不足 | 保持当前车道 | 两侧前向净间隙 |
| LC-BLK-01 | 相邻车道后车高速接近，后向 TTC 很低 | 不应切入该侧 | 后车闭合速度、后向 TTC |
| LC-BLK-02 | 目标车道前车过近，无法形成有效收益 | 不应切入该侧 | 前向净间隙、前向 TTC |
| LC-RTN-01 | 完成超车且原车道重新出现可用间隙 | 评估安全返回原车道 | 原车道前后间隙、路线连通性 |
| LC-RTN-02 | 超车后原车道仍有快速接近车辆 | 暂不返回 | 原车道后向 TTC |

## 3. 初轮筛选阈值（待校准）

仅用于构造和筛选场景，不是安全阈值：
- 前车速度差：目标车道前车比本车道前车快至少 2.0 m/s，才标记为“潜在收益”样本。
- 目标车道前向净间隙：初筛至少 15 m。
- 目标车道后向净间隙：初筛至少 15 m。
- 目标车道后向恒速投影 TTC：初筛至少 4 s。
- 若任一关键量缺失、目标车道连通性未确认或路口/匝道拓扑不明确，样本标记为“不可判定”，不能强行标成可变道。

阈值必须进行敏感性分析，例如前/后间隙 10/15/20 m、后向 TTC 3/4/5 s；报告全部设置，不挑选有利区间。

## 4. 策略评价指标

1. 有益场景主动变道率（只在目标车道拓扑、间隙和收益条件均已验证的样本上计算）。
2. 无益场景错误变道率。
3. 高风险后车接近场景的错误切入率。
4. 变道发起率、完成率、持续时间、横向加速度峰值。
5. 最小前/后净间隙、最小前/后 TTC。
6. 变道后固定观察窗口内的速度收益和路线完成度。
7. 超车后安全回归原车道的成功率。
8. 碰撞率、驶离道路率、任务成功率。

所有指标同时给出逐 Seed 原始结果和区间估计。场景生成 seed、模型 checkpoint SHA-256、环境参数和 source commit 必须进入实验回执。

## 5. 对照组

- Frozen baseline：AutoDrive R1 v4.2（原权重、原 state-v4、原动作接口）。
- Transparent reference：显式 gap-acceptance/TTC 参考策略，仅用于验证场景与指标敏感性，明确标注为规则参考，不得称为 R1。
- Candidate：独立 lane-change policy，使用独立 observation schema、checkpoint、训练配置与 SHA-256。

基准组与候选组使用相同场景参数和相同 Seed。策略若使用 state-v5，必须明确记录输入合同差异；不能声称它与 v4.2 是完全相同输入条件下的纯策略消融。

## 6. 进入训练前的退出条件

- 真实 MetaDrive 地图几何已验证候选车道连通性；
- 前后车 gap/TTC 计算通过已知几何的单元测试和真实回放抽查；
- 至少覆盖左/右变道、无收益、后车逼近、双侧拥堵、返回原车道；
- 不可判定场景明确保留，不强制贴标签；
- 冻结 baseline 的结果能稳定复现。

在上述条件未满足前，不启动新策略训练，不向工作台宣称已具备自主变道。


## 7. MetaDrive 参考实现调研（外部参考，待 0.4.3 精确核验）

MetaDrive 的 IDMPolicy 源码展示了一个可借鉴的透明战术基线结构：基于 `navigation.current_ref_lanes` 识别当前可参考车道，借助前/后车辆对象查询相邻车道交通；当相邻车道前方速度收益明显且前后间隙满足规则条件时选择目标车道，否则保持当前车道。该实现还区分车道数量变化引起的路线强制换道与普通超车换道。

这说明 LC 候选策略不应只把所有车辆压成无车道语义的“最近六个邻车”，而应先恢复 MetaDrive lane graph / reference-lane 的拓扑关系，再在目标车道上分别评估前车和后车。

参考源码：
- MetaDrive IDMPolicy：https://github.com/metadriverse/metadrive/blob/main/metadrive/policy/idm_policy.py
- MetaDrive 文档中的 LaneChangePolicy：https://metadrive-simulator.readthedocs.io/en/latest/action.html

版本注意：上述 GitHub main 和历史文档不是本项目锁定的 MetaDrive 0.4.3 运行时合同。实施前必须对本项目实际安装的 0.4.3 wheel 做 API/对象语义核验，特别是 current_ref_lanes 的排序、lane.index、road connectivity、前后车距离坐标和交通对象归属。不能直接复制 main 分支实现。

建议把 IDMPolicy 作为透明参考基线，不把它的规则动作归入 AutoDrive 学习策略，也不改变现有连续动作空间和 R1 标准四算法比较。

## 8. MetaDrive 0.4.3 原生车道拓扑证据（LC-0 增补）

已核对锁定版本 MetaDrive-0.4.3 的 IDMPolicy、NodeNetworkNavigation 与 AbstractLane 源码，不再把固定横向带当作唯一车道依据。

逐帧新增 r1_native_lane_topology_v1：
- 从 ego.navigation.current_ref_lanes 读取当前路段的有序参考车道；
- 按锁定版本 IDMPolicy 的约定，current_ref_lanes[index-1] 为左侧候选，index+1 为右侧候选；边界位置不存在的一侧必须记录为 null；
- 记录 ego.lane.index、候选车道 lane.index、候选车道上的活动车辆归属；
- 当 next_ref_lanes 存在时，使用 lane.is_previous_lane_of(next_lane) 或 road_network.has_connection(lane.index, next_lane.index) 检查到下一路线段的连接；
- 当下一路段不存在时，记录路线终点；API 不可用或数据不完整时保留 unknown/unavailable，不得推断连接。

边界：
- 这证明的是 MetaDrive 当前导航路线图中的车道拓扑，不是交通法规意义的合法性证明，也不是安全认证；
- 车道连通只解决“目标车道是否存在且路线可接续”，仍需独立验证前后车净间隙、闭合速度、TTC、横向轨迹和变道过程风险；
- 原 adjacent_lateral_band_proxy 保留作为几何交叉核验，不得升级为真实车道归属；
- 历史 scene archive 没有该字段时仍可回放；新采集记录应同时保存原生拓扑和邻车几何。

锁定源码：
- https://github.com/metadriverse/metadrive/blob/MetaDrive-0.4.3/metadrive/policy/idm_policy.py
- https://github.com/metadriverse/metadrive/blob/MetaDrive-0.4.3/metadrive/component/navigation_module/node_network_navigation.py
- https://github.com/metadriverse/metadrive/blob/MetaDrive-0.4.3/metadrive/component/lane/abs_lane.py

## 9. LC-1：State v5 候选车道观测合同（研发中）

新增逐帧 schema：r1_lane_change_observation_v5。

字段分层：
- ego：当前速度、目标速度、当前车道身份；
- current_lane：本车道前车净间隙、TTC、车速、同车道观测车辆数；
- left/right：目标车道身份、下一路段连通状态、前后车净间隙、TTC、沿目标车道切向投影的速度、相对本车道前车的速度收益；
- field_validity：前车、后车、路线连通信息是否有实际观测；
- units：速度 m/s、间隙 m、TTC s。

计算方法：
1. 使用 MetaDrive 原生 lane.local_coordinates 将自车和同一目标车道上的活动车辆投影到车道纵向坐标。
2. 使用 lane.heading_theta_at(s) 得到目标车道局部切向方向。
3. 将车辆速度和航向投影到目标车道切向方向，分别计算前向/后向闭合速度。
4. 按车身长度扣除半车长之和，计算净间隙；只有闭合速度为正时才计算 TTC。
5. 速度收益仅在目标车道前车和当前车道前车均有实际观测时计算；否则为 null，不把“无观测”当作无限通行能力。

重要限制：
- 当前实现只统计 vehicle.lane 与候选 lane 对象完全相同的活动车辆；前后路段的连接车道车辆仍需后续纳入，不能把当前观测覆盖范围当作完整交通态势。
- 速度收益只是当前时刻的局部前车速度差，不等同于完整变道后的预期收益。
- State v5 是原始、带单位的观测合同；模型归一化由独立输入适配器负责。
- 本合同不产生 keep/change-left/change-right/return 动作，也不构成安全判断。

进入 LC-2 的门槛：
- 在真实 MetaDrive 0.4.3 场景中抽查 lane-local 投影与车辆归属；
- 验证曲线车道上的速度投影和间隙计算；
- 明确相邻路段/路口连接车辆的覆盖策略；
- 冻结字段 schema、单位、缺失值语义和 checkpoint 输入适配；
- 之后才实现战术策略，不把观测合同直接当成驾驶控制器。

## 10. LC-2：透明 Gap Acceptance 参考决策（初版，不执行）

新增 studio/lane_change_policy.py，输入为 r1_lane_change_observation_v5，输出 r1_lane_change_decision_lc2_v1：
- keep：没有观察到慢速前车、观测不可用、没有候选通过筛选或左右收益相同；
- change_left / change_right：目标车道路线兼容、估计速度收益达到筛选阈值，且前/后间隙与 TTC 未触发筛选拒绝条件；
- 输出候选级 reason_codes、筛选阈值、收益依据和 execution=not_executed。

初始筛选值：
- 最小估计速度收益 2.0 m/s；
- 最小前向净间隙 15 m；
- 最小后向净间隙 15 m；
- 最小前向 TTC 2.5 s；
- 最小后向 TTC 4.0 s。

这些数值只用于 LC-2 场景筛选和策略原型，不是安全阈值。尤其当目标车道前方没有观测车辆时，速度收益基于目标速度的 free-flow 假设，必须在输出中保留 basis 字段，不能当作实测收益。

当前决策仅覆盖 keep / change-left / change-right；return-to-origin 需要显式的原始车道身份与已完成超车状态，留待下一步增加状态记忆后实现。当前结果仅对已归档观测做离线参考决策，不发送控制动作，不改变 AutoDrive R1 v4.2。
