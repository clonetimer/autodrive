"""One isolated, headless physics instance. Publish only complete frame chunks."""

import argparse
import json
from pathlib import Path
from simulation import drive, settings
from interaction_metrics import summarize, coverage


def publish(path, value):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as out:
        json.dump(
            value, out, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
    tmp.replace(path)


class Recorder:
    def __init__(self, folder):
        self.folder = folder
        self.frames = []
        self.offset = 0
        self.chunk = 0
        self.last = None
        self.occupants = []

    def open(self, route):
        self.meta = dict(
            geometry=route["geometry"],
            length=route["finish"],
            goal=route["goal_lane"],
            deadline=route["goal_s"],
        )
        publish(self.folder / "road.json", self.meta)

    def flush(self):
        if self.offset < len(self.frames):
            publish(self.folder / f"part-{self.chunk}.json", self.frames[self.offset :])
            self.offset = len(self.frames)
            self.chunk += 1

    def step(self, i, q, lane, signs, transitions, flag):
        events = []
        for _, action, a, b, *_ in transitions:
            label = {
                "start": "开始变道",
                "complete": "完成变道",
                "abort": "撤销变道",
                "recovered": "恢复车道保持",
            }.get(action, action)
            events.append(f"{label}  L{a + 1} → L{b + 1}")
        phase = flag or q[14]
        if phase != self.last and phase in (
            "hold",
            "launch",
            "brake",
            "cutin",
            "yield",
        ):
            events.append(
                dict(
                    hold="停车等待",
                    launch="恢复起步",
                    brake="主动制动",
                    cutin="前方切入风险",
                    **{"yield": "减速让行"},
                )[phase]
            )
        self.last = phase
        cars = [[round(x, 3) for x in car[:3]] for car in q[9]]
        occupants = [round(-car[1] / 3.5) for car in q[9]]
        for j, (a, b) in enumerate(zip(self.occupants, occupants)):
            if a != b and abs(cars[j][0]) < 80:
                events.append(f"周车 {j + 1} 进入 L{b + 1}")
        self.occupants = occupants
        nearby = sorted(
            (abs(cars[j][0]), j, b) for j, b, _ in signs if abs(cars[j][0]) < 80
        )
        alert = " · ".join(f"周车 {j + 1} 趋向 L{b + 1}" for _, j, b in nearby[:2])
        self.frames.append(
            dict(
                i=i,
                s=q[0],
                d=q[3],
                v=q[1],
                yaw=q[4],
                steer=q[5],
                pedal=q[2],
                target=q[8],
                lane=lane,
                phase=phase,
                ref=q[6],
                goal_v=q[7],
                cars=cars,
                intent=alert or "未见明显横移",
                events=events,
            )
        )
        if len(self.frames) % 20 == 0:
            self.flush()


def run(folder):
    req = json.loads((folder / "request.json").read_text(encoding="utf-8"))
    params = settings(req)
    sink = Recorder(folder)
    planner = req.get("planner", "P")
    d = drive(req["seed"], params, sink, planner=planner)
    sink.flush()
    if req["km"]:
        inter = summarize(d)
        d["metrics"]["traffic"] = dict(
            thirds=inter["thirds"],
            actors=inter["late_actors"],
            coverage=coverage(inter),
        )
    result = dict(version="R2.3-" + planner, request=req, metrics=d["metrics"], **sink.meta)
    publish(folder / "drive.json", dict(**result, frames=sink.frames))
    publish(
        folder / "finished.json",
        dict(version="R2.3-" + planner, request=req, metrics=d["metrics"], chunks=sink.chunk),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", required=True, type=Path)
    run(ap.parse_args().output)
