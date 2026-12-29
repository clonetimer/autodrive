"""只改仿真中的期望巡航速度，用两次独立的短程闭环实验检验影响。"""

import argparse
import csv
import json
import os
import subprocess
import sys
from pathlib import Path

# 动手区：只修改下一行。单位 m/s，9.0 m/s 相当于 32.4 km/h。
B_DESIRED = 9.0

REQUEST = dict(scene="mixed", km=0, seed=2026, planner="P")
A_DESIRED = 10.0  # R2.3-R 便携包中 P 版短程的原始默认值


def run_once(driving, folder, arm):
    # 在本次子进程中载入便携包已有的规划器和仿真环境。
    sys.path.insert(0, str(driving))
    import simulation
    import runner

    if arm == "B":
        class Trial(simulation.ShortPlanner):
            @classmethod
            def from_map(cls, route):
                # 调用原有构造过程，保留跟车、变道、停车等所有控制逻辑。
                return super().from_map(route, desired=B_DESIRED)

        simulation.ShortPlanner = Trial

    # runner.run 创建 Recorder，调用 simulation.drive，并写出完整回放。
    runner.publish(folder / "request.json", REQUEST)
    runner.run(folder)
    record = read(folder)
    record["experiment"] = {
        "arm": arm,
        "desired_mps": B_DESIRED if arm == "B" else A_DESIRED,
    }
    runner.publish(folder / "drive.json", record)


def read(folder):
    return json.loads((folder / "drive.json").read_text(encoding="utf-8"))


def summarize(record):
    m, rows, experiment = record["metrics"], record["frames"], record["experiment"]
    if record["request"] != REQUEST or len(rows) != m["frames"] or not rows:
        raise ValueError("请求或帧数不匹配，请勿使用不完整的结果。")
    failures = [name for name, passed in m["checks"].items() if not passed]
    return {
        "组别": experiment["arm"],
        "期望巡航_mps": experiment["desired_mps"],
        "首帧目标_mps": round(rows[0]["goal_v"], 3),
        "帧数": len(rows),
        "末帧时间_s": rows[-1]["i"] / 10,
        "行驶距离_m": round(m["distance_m"], 3),
        "最小净空_m": round(m["gap_m"], 3) if m["gap_m"] is not None else "",
        "变道次数": m["changes"],
        "横向加速度峰值_mps2": round(m["peak_lateral"], 3),
        "结论": "通过" if m["ok"] else "未通过",
        "未通过项": "、".join(failures),
    }


def main():
    ap = argparse.ArgumentParser(description="AutoDrive R2.3-R 期望巡航速度对照实验")
    ap.add_argument("--studio", type=Path, required=True, help="解压后的 studio 目录")
    ap.add_argument("--out", type=Path, default=Path("cruise-results"), help="新的结果目录")
    ap.add_argument("--worker", choices=("A", "B"), help=argparse.SUPPRESS)
    args = ap.parse_args()
    driving = args.studio.resolve() / "driving"
    out = args.out.resolve()
    if not all((driving / name).is_file() for name in ("simulation.py", "runner.py", "planner_p23.py")):
        ap.error("未找到 R2.3-R 的仿真文件，请将 --studio 指向解压目录中的 studio 文件夹。")
    if not 8.0 <= B_DESIRED <= A_DESIRED:
        ap.error("请将 B_DESIRED 设为 8.0 到 10.0 之间的数值。")
    if out.is_relative_to(driving.parent):
        ap.error("请将结果写入独立的实验目录。")
    if args.worker:
        folder = out / args.worker
        folder.mkdir(exist_ok=False)
        run_once(driving, folder, args.worker)
        return

    if out.exists():
        ap.error("结果目录已存在，请更换 --out 的名称，保留上一轮记录。")
    out.mkdir(parents=True)
    results = []
    for arm in ("A", "B"):
        print(f"正在仿真 {arm} 组，请等待…", flush=True)
        subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()),
             "--studio", str(driving.parent), "--out", str(out), "--worker", arm],
            check=True, cwd=out, env={**os.environ, "MPLBACKEND": "Agg", "PYTHONUTF8": "1"},
        )
        results.append(summarize(read(out / arm)))

    with (out / "compare.csv").open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    print(*results[0].keys(), sep="\t")
    for row in results:
        print(*row.values(), sep="\t")
    print("结果目录", out)
    if any(row["结论"] != "通过" for row in results):
        raise SystemExit("存在未通过的仿真，请检查 compare.csv 的未通过项。")


if __name__ == "__main__":
    main()
