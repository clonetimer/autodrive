"""Build a standalone, frame-synchronized P/Q inspection page from native traces."""

import argparse
import gzip
import hashlib
import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
WINDOWS = (
    (
        "103003",
        9550,
        9655,
        10250,
        "后车争用空隙",
        "P 两次启动后撤销。Q 等候后完成连续并线。比较启动前后同车道后车的位置、制动与等待时长。",
        [9650, 9655, 9665, 9796, 9810, 10050, 10191],
    ),
    (
        "100003",
        1400,
        1439,
        1490,
        "首次出现弱信号",
        "第 1439 帧，2 号车并入意图得分为 0.2012。P 的踏板从 0.071 降至 −0.034，Q 收至 0.058。下一帧该信号消失。",
        [1438, 1439, 1440, 1445],
    ),
    (
        "100003",
        6240,
        6345,
        6435,
        "多次弱信号与制动冲击",
        "选取制动变化明显的局部片段。观察两版踏板和纵向加加速度，全路的制动峰值仍接近 13 m/s³。",
        [6299, 6335, 6342, 6345],
    ),
    (
        "408-withdraw",
        380,
        430,
        494,
        "邻车试探后退回",
        "9 号车在第 408 帧开始试探。两版都从 417 帧制动，Q 在横移减弱后更早释放。",
        [408, 417, 430, 443, 454],
    ),
    (
        "408-merge",
        380,
        426,
        497,
        "真正并入",
        "同车在相同位置发起并入。两版均在跨线前 0.9 秒持续制动，两份轨迹逐字节一致。",
        [408, 417, 426, 439],
    ),
    (
        "360-stop",
        340,
        407,
        497,
        "试探后并入急停",
        "观察前车继续并线并制动至停下。Q 组制动冲击峰值较小，最小净距减少约 0.22 米。",
        [360, 369, 383, 402, 433, 444, 465],
    ),
    (
        "454-pass",
        432,
        477,
        530,
        "终点前的超车机会",
        "改变前车减速时刻。Q 在剩余约 45 米时发起变道，提前 0.9 秒到达，横向加速度峰值上升。",
        [454, 466, 477, 495, 507, 516],
    ),
    (
        "103011",
        11000,
        11085,
        11450,
        "仍有两次撤销",
        "两版都没有消除重复撤销。观察 1 号与 11 号车分别在自车启动后进入中间车道。",
        [11081, 11085, 11095, 11340, 11345, 11355],
    ),
)


def frame(rows, predictions, i):
    r = rows[i]
    jerk = (
        100 * (rows[i + 1][1] - 2 * r[1] + rows[i - 1][1])
        if 0 < i < len(rows) - 1
        else None
    )
    cars = [
        [j, round(x, 3), round(y, 3), round(u, 3)]
        for j, (x, y, u, *_) in enumerate(r[9])
        if -35 < x < 50
    ]
    return [
        round(r[0], 3),
        round(r[3], 3),
        round(r[1], 4),
        round(r[2], 5),
        r[8],
        round(jerk, 3) if jerk is not None else None,
        cars,
        predictions[i],
    ]


def comparison(base, root, probes):
    def jsonfile(path):
        return json.loads(path.read_bytes())

    old = (
        jsonfile(base / "regression.json")["results"]
        | jsonfile(base / "paired.json")["P"]
    )
    new = jsonfile(root / "regression.json")["results"]
    local = jsonfile(probes / "probes.json")
    products = []

    @lru_cache(maxsize=2)
    def load_trace(path, expected):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected
        with gzip.open(path) as stream:
            return json.load(stream)

    for key, lo, cursor, hi, subject, hint, marks in WINDOWS:
        traces = []
        for arm, folder, summary in (("P", base, old), ("Q", root, new)):
            if "-" in key:
                path = probes / (key + "-" + arm) / "cutins/101007.json.gz"
                expected = local[key][arm]["sha256"]
            else:
                path = folder / (key + ".json.gz")
                expected = summary[key]["trace_sha256"]
            traces.append(load_trace(path, expected))
        a, b = traces
        assert a["params"] == b["params"] and a["seed"] == b["seed"]
        hi = min(hi, len(a["rows"]) - 1, len(b["rows"]) - 1)
        assert lo <= cursor <= hi and all(lo <= i <= hi for i in marks)
        products.append(
            dict(
                name=key,
                lo=lo,
                cursor=cursor,
                hi=hi,
                subject=subject,
                hint=hint,
                marks=marks,
                finish=round(a["route"]["finish"], 3),
                rows=[
                    [frame(d["rows"], d["predictions"], i) for i in range(lo, hi + 1)]
                    for d in traces
                ],
                events=[
                    [e[:4] for e in d["events"] if lo <= e[0] <= hi] for d in traces
                ],
            )
        )
    return products


def main():
    if not __debug__:
        raise RuntimeError("Enable integrity checks")
    parser = argparse.ArgumentParser()
    for field in ("base", "root", "probes", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    data = comparison(args.base, args.root, args.probes)
    template = (HERE / "view" / "compare.html").read_text(encoding="utf8")
    payload = json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", "\\u003c")
    with args.output.open("x", encoding="utf8") as out:
        out.write(template.replace("/*PAYLOAD*/", payload))


if __name__ == "__main__":
    main()
