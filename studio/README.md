# AutoDrive R1 Studio · 产品化 R1 / P1
仅限仿真、科研、教学；禁止实车控制。冻结 mixed300 v4.2 未通过正式性能晋升门槛。本工作台不重新训练模型。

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
