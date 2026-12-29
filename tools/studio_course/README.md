# AutoDrive 智驾开发课

在本分支运行 Studio 后，从驾驶页顶栏打开“智驾开发课”。课程在新窗口里打开，不影响正在运行的仿真。已发布的 R2.3-R Preview 1 安装包早于课程入口，也可配合单文件版练习。

## 学习路径

| 课次 | 亲手完成的事 | 核对依据 |
|---|---|---|
| 01 | 配置第一段行程并定位主动制动 | 点击样例事件，读取第 98 帧 |
| 02 | 配对拥堵交通中的跟停与起步 | 找出三次完整的阶段转换 |
| 03 | 分辨切入意图、风险提示和车道归属 | 区分第 23、26、34 帧 |
| 04 | 区分开始和完成变道 | 追踪从 L2 到 L1 的 4.6 秒 |
| 05 | 用固定路线比较 P 与 R | 解释为何不能只归因于规划器 |
| 06 | 借一帧数据计算闭合时间 | 用米和米每秒复算约 2.92 秒 |
| 07 | [改动提示阈值](01-alert/README.md) | 对照 2.5 秒和 3.0 秒，并运行边界测试 |
| 08 | [改动巡航速度](02-cruise/README.md) | 独立运行两次 MetaDrive，保留通过项和代价 |
| 09 | 复核自己的运行结果 | 导入一至两份完整 JSON，核对变道次数与任务判定，导出笔记 |

第 1 至 6 课无需配置开发环境。第 7、8 课可在页面体验复算和查看真实对照结果。需要改 Python 时先下载并解压实验包，按对应目录的 README 操作。记录导入在浏览器内处理。页面仅保存课次和通过进度，刷新前请导出笔记。仅供仿真教学。

## 导出与验证

在仓库根目录使用 Python 3.11。导出单文件不需要安装仿真环境。

```sh
python tools/studio_course/build.py --html AutoDrive-Driving-Lab.html
python -m unittest discover -s tools/studio_course/01-alert
python -m pip install playwright
python -m playwright install chromium
python tools/studio_course/check.py AutoDrive-Driving-Lab.html
```

验证应用内入口时，把检查命令的最后一个参数换成 Studio 打印的本机网址。也可用 `--chromium` 指定浏览器路径。课程的 CSS 和 JS 位于 `studio/web/learn.*`。修改实验脚本或说明后执行 `python tools/studio_course/build.py --refresh-kit`，再导出并重跑检查。

## 数据与复现

- 六段短程样例来自 R2.3-R Preview 1 同版代码的本地 P 规划器，种子 2026，合计 3,322 帧。仿真记录未作为真实道路数据使用。车道视图沿道路里程展开，速度图使用每帧的 v 和 goal_v。
- 第 5 课的 windows.json 摘取自 [Windows 发布验收日志](https://github.com/clonetimer/autodrive/actions/runs/52478070542)，均为复合交互、5 公里、种子 2026。
- 第 8 课的 A 组与复合交互样例逐帧相同。B 组来自独立重跑，期望巡航速度为 9 m/s。固定样例仅供教学复核，不能用于独立盲测。
- learn-data.js 由 build.py 生成，包含 gzip 压缩的回放及 ZIP 实验包。更换数据时，准备以 mixed、weave、contest、panic、queue、navigate 命名的六个子目录，每个目录下保存对应的 drive.json。运行 02-cruise 实验得到 A 和 B。将 `--records` 指向六个子目录的共同父目录，`--slower` 指向 B 目录。更新后必须重新核对课程时刻和题目数值。不同平台不保证逐帧完全一致。
