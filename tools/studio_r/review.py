"""Build an offline comparison from verified road and learned-action traces."""

from pathlib import Path
import argparse
import gzip
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from tools.studio_q.compare import frame

BRANCH = {
    "withdraw": "退回",
    "enter": "并入",
    "pause": "停顿后并入",
    "stop": "并入后急停",
}


def read(p):
    return json.loads(p.read_bytes())


def load(p, expected):
    assert hashlib.sha256(p.read_bytes()).hexdigest() == expected
    with gzip.open(p) as stream:
        return json.load(stream)


def window(traces, k, subject, note, hint, arm, focus, at, lo, hi, points):
    a, b = traces
    assert a["params"] == b["params"] and a["seed"] == b["seed"] == int(k.split("-")[0])
    hi = min(hi, len(a["rows"]) - 1, len(b["rows"]) - 1)
    lo = max(0, lo)
    assert lo < at < hi
    return dict(
        name=k,
        lo=lo,
        hi=hi,
        cursor=at,
        focus=focus,
        subject=subject,
        note=note,
        hint=hint,
        arm=arm,
        marks=sorted({f for f in [*points, at] if lo <= f <= hi}),
        finish=round(a["route"]["finish"], 3),
        rows=[
            [frame(z["rows"], z["predictions"], i) for i in range(lo, hi + 1)]
            for z in traces
        ],
        events=[[e[:4] for e in z["events"] if lo <= e[0] <= hi] for z in traces],
    )


def short(r, part, arm):
    audit = read(r / (part + "-audit.json"))["pairs"]
    scores = read(r / part / "results.json")

    def delta(k):
        return audit[k][arm]["score"] - audit[k]["q"]["score"]

    keys = (
        [f"111007-{s}" for s in BRANCH]
        if part == "dev"
        else list(dict.fromkeys([max(audit, key=delta), min(audit, key=delta)]))
    )
    for k in keys:
        z = [
            load(r / part / a / (k + ".json.gz"), scores[k][a]["sha"])
            for a in ["q", arm]
        ]
        base, v = audit[k]["q"], audit[k][arm]
        votes = scores[k][arm]["votes"]
        moves = z[0]["params"]["traffic"][1]["moves"]
        f = v["first_pedal"]
        tick = f if f is not None else (votes[0][0] if votes else moves[1][0])
        tag = "首轮策略" if arm == "rl" else "补充策略"
        subject = (
            ("开发对照" if part == "dev" else tag + "盲测")
            + " · "
            + BRANCH[k.split("-")[1]]
        )
        change = f"第 {f} 帧首次改变踏板" if f is not None else "两组踏板相同"
        note = f"局部收益差 {delta(k):+.4f}　·　全程最小净距 {base['gap']:.2f} → {v['gap']:.2f} m　·　制动冲击积分 {base['integral']:.2f} → {v['integral']:.2f}"
        decision = "、".join(
            f"第 {i} 帧" + ["保留约束", "原逻辑释放", "尝试加快释放"][a]
            for i, s, a, *_ in votes
        )
        hint = f"1 号车在第 {moves[0][0]} 帧开始试探。{decision or '未触发学习动作'}。{change}，全程最大车速差为 {v['peak_speed_difference']:.4f} m/s。"
        yield window(
            z,
            k,
            subject,
            note,
            hint,
            tag,
            1,
            tick,
            0,
            128,
            [moves[0][0], moves[1][0], tick - 1, tick + 1, tick + 10, 85],
        )


def long(q, r, quality, blind=False):
    examples = (
        [("113009", "盲测 · 车程缩短"), ("113011", "盲测 · 制动冲击增加")]
        if blind
        else [
            ("103011", "排队起步与撤销"),
            ("103003", "空隙争用与加速"),
            ("103008", "新增两次撤销"),
            ("105008", "长路末段车流"),
            ("105000", "弱信号与预制动"),
            ("90001", "周车增多的代价"),
            ("100003", "预制动的取舍"),
        ]
    )
    for k, label in examples:
        b, c = [quality["pairs"][k][a] for a in ("Q", "R")]
        z = [load(d / (k + ".json.gz"), s["sha256"]) for d, s in [(q, b), (r, c)]]
        left, right = (x["rows"] for x in z)
        end = min(len(left), len(right)) - 1
        ticks = [e[0] for x in z for e in x["events"] if e[1] == "abort"]
        if k == "105008":

            def fronts(row):
                return sum(0 < v[0] < 45 for v in row[9])

            tick = max(
                range(end * 3 // 4, end - 30),
                key=lambda t: fronts(right[t]) - fronts(left[t]),
            )
            hint = f"末段 60 米内平均周车数由 {b['final_near']:.2f} 增至 {c['final_near']:.2f}。周车数量由车流模型和自车行程共同决定。两条轨迹按仿真时间对齐，同一帧的路程可能不同。"
        elif k in ("103011", "90001", "103008") and ticks:
            tick = min(ticks)
            hint = "选取最早一次撤销变道的时刻。对比两组的目标车道、邻车速度和踏板变化，留意等待时长。"
        else:
            tick = next(
                (i for i in range(2, end - 2) if abs(left[i][2] - right[i][2]) > 0.003),
                end // 2,
            )
            hint = "选取首次踏板差值超过 0.003 的时刻，若全程没有超过则展示中点。观察目标车道和两组的加速、制动变化。"
        candidates = [
            (abs(v[0]), j) for j, v in enumerate(right[tick][9]) if -35 < v[0] < 50
        ]
        focus = min(candidates, default=(0, 1))[1]
        note = f"用时 {b['time_s']:.1f} → {c['time_s']:.1f} s　·　撤销 {b['aborted']} → {c['aborted']} 次　·　净距 {b['gap_m']:.2f} → {c['gap_m']:.2f} m　·　制动冲击积分 {b['integral']:.2f} → {c['integral']:.2f}"
        yield window(
            z,
            k,
            label,
            note,
            hint,
            "R 工程版",
            focus,
            tick,
            tick - 90,
            tick + 310,
            [tick - 40, tick - 1, tick + 1, tick + 40, tick + 120, *ticks],
        )


def stop_window(rl, stop):
    k = "112029-stop"
    report = read(stop / "probe.json")
    assert (
        report["input"] == hashlib.sha256((rl / "blind.json").read_bytes()).hexdigest()
    )
    item = report["pairs"][k]["q"]
    before, after = item["before"], item["after"]
    traces = [
        load(d / "q" / (k + ".json.gz"), item[tag])
        for d, tag in [(rl / "blind", "base"), (stop, "sha")]
    ]
    hint = "四种原始策略均低于 2 米。第 55 帧控制器已要求减速，但自车仍在加速。右侧是看到失败后单独试验的收油修正，未并入盲测成绩。"
    note = f"全程净距 {before['gap']:.3f} → {after['gap']:.3f} m　·　制动冲击峰值 {before['jerk_peak']:.2f} → {after['jerk_peak']:.2f} m/s³　·　最大踏板降幅 {before['max_step']:.3f} → {after['max_step']:.3f}"
    return window(
        traces,
        k,
        "前车急停时的剩余油门",
        note,
        hint,
        "提前收油试验",
        1,
        item["first"],
        28,
        123,
        [30, 52, 55, 59, 60, 66, 76, 97],
    )


def stress_window(stress, ramp):
    k = "118005-stop"
    item = read(ramp / "summary.json")["pairs"][k]["q"]
    before, after = item["before"], item["after"]
    traces = [
        load(d / "q" / (k + ".json.gz"), item[tag])
        for d, tag in [(stress / "reference", "base"), (ramp, "sha")]
    ]
    tick = item["first"] or 60
    return window(
        traces,
        k,
        "制动力的建立时间",
        f"全程净距 {before['gap']:.3f} → {after['gap']:.3f} m　·　制动冲击峰值 {before['jerk_peak']:.2f} → {after['jerk_peak']:.2f} m/s³　·　最大踏板降幅 {before['max_step']:.3f} → {after['max_step']:.3f}",
        "压力测试中的失败案例。首次修正没有改变轨迹。右侧是后来加入制动力建立过程的回归试验，不能作为新的盲测。",
        "制动预测试验",
        1,
        tick,
        30,
        125,
        [56, 58, 59, 60, 61, 65, 80, 101],
    )


def transition_windows(rl, stress, transition, hold=False):
    report = read(transition / "summary.json")
    for k, folder in [
        ("118005-stop", stress / "reference"),
        ("112029-stop", rl / "blind"),
    ]:
        item = report["pairs"][k]["q"]
        before, after = item["before"], item["after"]
        traces = [
            load(d / "q" / (k + ".json.gz"), item[tag])
            for d, tag in [(folder, "base"), (transition, "sha")]
        ]
        note = f"全程净距 {before['gap']:.3f} → {after['gap']:.3f} m　·　制动冲击峰值 {before['jerk_peak']:.2f} → {after['jerk_peak']:.2f} m/s³　·　最大踏板降幅 {before['max_step']:.3f} → {after['max_step']:.3f}"
        yield window(
            traces,
            k,
            "接近停稳时的制动" if hold else "从收油到制动",
            note,
            "左侧为原始失败。右侧为复查后追加的低速制动试验，未进入 Studio，也不计入原盲测成绩。观察第 70 至 87 帧的踏板和车距。"
            if hold
            else "左侧为原始失败，右侧为披露后的回归试验。观察踏板从正变负时的斜率、车速和周车位置。此项改动未进入 Studio。",
            "低速制动试验" if hold else "连续制动试验",
            1,
            75 if hold else item["first"] or 60,
            30,
            125,
            [58, 60, 70, 73, 76, 80, 85, 87, 101]
            if hold
            else [52, 55, 58, 60, 62, 65, 76, 80, 101],
        )


def build(q, r, rl, stop, stress, ramp, transition, standstill):
    reg = read(r / "regression.json")["results"]
    pairs = read(r / "paired.json")["R"]
    summary = [
        (
            f"工程回归 {sum(v['ok'] for v in reg.values())}/{len(reg)}",
            f"独立输入通过 {sum(v['ok'] for v in pairs.values())}/{len(pairs)}，包含长路、切入与跟停。",
        )
    ]
    for title, part, a in [
        ("首轮学习", "blind", "rl"),
        ("补充学习", "credit-blind", "credit"),
    ]:
        score = read(rl / (part + "-audit.json"))
        arm = score["totals"][a]
        summary.append(
            (
                f"{title} {arm['passed']}/{arm['n']}",
                f"与 Q 相比，{len(arm['changed_roads'])}/{score['families']} 条道路出现车速变化。",
            )
        )
    data = [
        *transition_windows(rl, stress, standstill, True),
        *transition_windows(rl, stress, transition),
        stop_window(rl, stop),
        stress_window(stress, ramp),
        *short(rl, "dev", "rl"),
        *long(q, r, read(r / "quality.json")["fixed"]),
        *long(r / "reference", r, read(r / "quality.json")["blind"], True),
        *short(rl, "blind", "rl"),
        *short(rl, "credit-blind", "credit"),
    ]
    payload = json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", "\\u003c")
    cards = "".join(f"<div><b>{t}</b><small>{v}</small></div>" for t, v in summary)
    return (
        (HERE / "review.html")
        .read_text(encoding="utf8")
        .replace("__SUMMARY__", cards)
        .replace("/*PAYLOAD*/", payload)
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    ap = argparse.ArgumentParser()
    for name in ["q", "r", "rl", "output"]:
        ap.add_argument(name, type=Path)
    ap.add_argument("--stop", type=Path, default=Path("stop_recheck"))
    ap.add_argument("--stress", type=Path, default=Path("stop_stress"))
    ap.add_argument("--ramp", type=Path, default=Path("stop_ramp"))
    ap.add_argument("--transition", type=Path, default=Path("stop_transition"))
    ap.add_argument("--standstill", type=Path, default=Path("stop_standstill"))
    args = ap.parse_args()
    html = build(
        args.q,
        args.r,
        args.rl,
        args.stop,
        args.stress,
        args.ramp,
        args.transition,
        args.standstill,
    )
    with args.output.open("x", encoding="utf8") as f:
        f.write(html)
