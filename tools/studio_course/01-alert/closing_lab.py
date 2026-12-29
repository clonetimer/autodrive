"""读取 Studio 的 drive.json，比较两个前向闭合提示阈值。只读回放，不发送控制指令。"""

import argparse
import json
import math
from pathlib import Path

# 修改这一行的 B 值，预测哪些帧会改变，再重新运行。两个数字都只是教学参数。
A_SECONDS = 2.5
B_SECONDS = 3.0
HZ = 10  # 本版 Studio 一秒记录十帧，回放倍速不改变记录间隔。


def nearest_front(frame):
    """步骤 1。先筛选自车前方的横向邻近车辆，再按纵向距离选最近的一辆。"""
    front = None
    for number, (ds, d, speed) in enumerate(frame["cars"], start=1):
        # ds 是相对纵向距离，d 与自车的 d 都是相对道路的横向位置，单位均为米。
        if ds <= 0 or abs(d - frame["d"]) >= 2.2:
            continue
        if front is None or ds < front[0]:
            front = (ds, speed, number)
    return front


def closing_time(frame):
    """步骤 2。返回 (估算闭合秒数, 周车编号, 净空米数, 速度差米/秒)，无前车返回 None。"""
    front = nearest_front(frame)
    if front is None:
        return None
    ds, front_v, number = front
    gap = ds - 5.0  # 对齐 Studio 仪表的估算规则。不是对车身形状做碰撞检测。
    closing = frame["v"] - front_v  # 两者都是 m/s，不能用界面显示的 km/h 直接代入。
    if gap <= 0:
        seconds = 0.0  # 估算余量已用完，单独标记；不能由此断言发生碰撞。
    elif closing <= 0:
        seconds = math.inf  # 以当前速度匀速继续，距离不会缩短。
    else:
        seconds = gap / closing
    return seconds, number, gap, closing


def study(frames, threshold):
    """步骤 3。统计满足条件的帧，保留首次提示的计算依据。"""
    if not finite(threshold) or threshold <= 0:
        raise ValueError("提示阈值必须为有限正数，单位为秒。")
    first = None
    count = 0
    for frame in frames:
        result = closing_time(frame)
        if result is not None and result[0] <= threshold:
            count += 1
            if first is None:
                first = (frame["i"], *result)
    return first, count


# 下面是输入校验和打印代码。初学时可先只读上面三个函数。
def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def read_frames(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.get("version") not in ("R2.3-P", "R2.3-Q", "R2.3-R"):
        raise ValueError("请使用 AutoDrive Studio R2.3 P、Q 或 R 的“下载数据”文件。")
    frames = data.get("frames")
    if not isinstance(frames, list) or not frames:
        raise ValueError("没有回放帧。请下载完整的 drive.json。")
    metrics = data.get("metrics")
    if (not isinstance(metrics, dict) or type(metrics.get("frames")) is not int
            or metrics["frames"] != len(frames)):
        raise ValueError("帧数与 metrics.frames 不一致，请重新下载完整回放。")
    for i, frame in enumerate(frames):
        if not isinstance(frame, dict) or type(frame.get("i")) is not int or frame["i"] != i:
            raise ValueError(f"帧号应从 0 连续递增，请检查第 {i} 帧。")
        if not finite(frame.get("d")) or not finite(frame.get("v")) or frame["v"] < 0:
            raise ValueError(f"第 {i} 帧的自车位置或速度无效。")
        if not isinstance(frame.get("cars"), list):
            raise ValueError(f"第 {i} 帧缺少周车数组。")
        for car in frame["cars"]:
            if (not isinstance(car, list) or len(car) != 3
                    or not all(map(finite, car)) or car[2] < 0):
                raise ValueError(f"第 {i} 帧的周车数据应为 [ds, d, 速度]，速度非负。")
        if not isinstance(frame.get("events"), list) or not all(isinstance(e, str) for e in frame["events"]):
            raise ValueError(f"第 {i} 帧的事件列表无效。")
    return frames


def describe(label, threshold, result):
    first, count = result
    print(f"{label}  阈值 {threshold:g} s，满足条件 {count} 帧。", end="")
    if first is None:
        print("未触发。")
        return
    i, seconds, number, gap, speed = first
    print(f"首次提示在第 {i} 帧（{i / HZ:.1f} s），周车 #{number}。")
    print(f"   估算净空 {gap:.3f} m，速度差 {speed:.3f} m/s，估算闭合时间 {seconds:.3f} s。")


def compare(frames, before, after):
    a, b = study(frames, before), study(frames, after)
    describe("A", before, a)
    describe("B", after, b)
    if a[0] is not None and b[0] is not None:
        delta = b[0][0] - a[0][0]
        print(f"首次提示时刻 B - A 为 {delta / HZ:+.1f} s，负数表示 B 更早。")
    else:
        print("至少有一组未触发，无法比较首次时刻。")
    brakes = [f["i"] for f in frames if "主动制动" in f["events"]]
    if brakes:
        print("原回放的“主动制动”事件（秒）", ", ".join(f"{i / HZ:.1f}" for i in brakes))
    else:
        print("回放没有名为“主动制动”的事件。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path, help="一个或多个回放 JSON 路径")
    parser.add_argument("--a", type=float, default=A_SECONDS, help="初始阈值（秒）")
    parser.add_argument("--b", type=float, default=B_SECONDS, help="修改后的阈值（秒）")
    args = parser.parse_args()
    for path in args.files:
        try:
            frames = read_frames(path)
            print(f"\n{path}  共 {len(frames)} 帧")
            compare(frames, args.a, args.b)
        except (OSError, ValueError, OverflowError, RecursionError) as error:
            parser.error(f"{path}  {error}")
    print("\n提示帧数不等于危险事件次数。脚本只读回放，车辆并未改变制动或轨迹。")


if __name__ == "__main__":
    main()
