"""Studio API for model-free driving. Legacy checkpoints are not needed here."""

from contract import read, require

SCENES = ("mixed", "weave", "contest", "panic", "queue", "navigate")


def validate(req):
    require(
        isinstance(req, dict)
        and set(req) in ({"scene", "km", "seed"}, {"scene", "km", "seed", "planner"}),
        "请提供场景、距离和种子。",
    )
    require(req["scene"] in SCENES, "未知场景。")
    require(
        type(req["km"]) in (float, int) and req["km"] in (0, 5, 7.5, 10),
        "距离选择无效。",
    )
    require(
        type(req["seed"]) is int and 1 <= req["seed"] <= 999999,
        "种子应为 1 至 999999 的整数。",
    )
    require(req.get("planner", "P") in ("P", "Q", "R"), "未知规划版本。")
    return req


def finish(folder, req):
    marker = read(folder / "finished.json")
    require(
        marker["request"] == req
        and marker["version"] == "R2.3-" + req.get("planner", "P"),
        "本次驾驶记录不匹配。",
    )
    m = marker["metrics"]
    require(
        type(m["ok"]) is bool
        and m["frames"] > 0
        and m["ok"] == all(m["checks"].values()),
        "评价结果不完整。",
    )
    require(
        marker["chunks"] == (m["frames"] + 19) // 20
        and (folder / "drive.json").is_file(),
        "缺少回放记录。",
    )
    return m


def snapshot(folder, after):
    require(-1 <= after <= 25000, "回放位置无效。")
    r = read(folder / "receipt.json")
    require(r["kind"] == "drive", "请选择自主驾驶记录。")
    data = dict(
        version=r.get("lineage"),
        request=read(folder / "request.json"),
        status=r["status"],
        error=r.get("error"),
        metrics=r.get("result"),
        frames=[],
        geometry=[],
        length=0,
        goal=None,
        deadline=None,
    )
    if (folder / "road.json").is_file():
        data.update(read(folder / "road.json"))
        chunk = (after + 1) // 20
        while (file := folder / f"part-{chunk}.json").is_file():
            data["frames"].extend(row for row in read(file) if row["i"] > after)
            chunk += 1
    return data
