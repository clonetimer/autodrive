"""Seal controller + draw once; no open-loop shortcut or resampling on failure."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import gzip
import json
import secrets
import time
from cases_g23 import build
from simulation import drive, evaluate
from runner import publish


def policy():
    return {
        f.name: sha256(f.read_bytes()).hexdigest()
        for f in sorted(Path(__file__).parent.glob("*.py"))
        if not f.name.startswith("test_")
    }


def sealed(manifest):
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    assert doc["sources"] == policy()
    actual = build(doc["input"]["token"])
    assert doc["input"] == actual
    cases = actual["cases"]
    assert len(cases) == len({p["family"] for p in cases.values()}) == 6
    assert all(
        5000 <= p["expected_m"] <= 10000 and len(p["traffic"]) >= 16
        for p in cases.values()
    )
    for key in ("traffic", "arcs"):
        assert len({json.dumps(p[key], sort_keys=True) for p in cases.values()}) == 6
    return cases


def rollup(data):
    m = evaluate(data)
    assert m == data["metrics"]
    rows = data["rows"]
    assert len(rows) == m["frames"] == len(data["predictions"])
    assert all(len(row[9]) == len(data["params"]["traffic"]) for row in rows)
    m["family"] = data["params"]["family"]
    m["lagged"] = data["params"]["lagged"]
    m["actors"] = len(data["params"]["traffic"])
    m["length"] = data["route"]["finish"]
    m["bends"] = sum(bool(k) for a, b, k in data["route"]["geometry"])
    m["seeds"] = data["seed"]
    m["checks"]["within_pavement"] = all(
        -8.75 <= d <= 1.75 for r in rows for d in [r[3], *[a[1] for a in r[9]]]
    )
    m["checks"]["density"] = min(m["near_thirds"]) >= 3
    # Count settled changes near the ego after the first third. Exclude the scripted opener.
    moves = [
        (i, k, j, w)
        for i, k, j, w in m["warnings"]
        if i >= 850
        and rows[i][0] > m["length"] / 3
        and abs(rows[i][9][k][0]) <= 60
        and any(abs(row[9][k][1] + 3.5 * j) < 0.35 for row in rows[i : i + 40])
    ]
    m["near_moves"] = len(moves)
    m["warned_moves"] = sum(t[-1] is not None for t in moves)
    m["checks"]["interaction"] = bool(moves)
    m["ok"] = all(m["checks"].values())
    return m


def job(args):
    folder, seed, params, mode = args
    file = folder / f"{seed}.json.gz"
    if mode == "run":
        if file.exists():
            raise FileExistsError(file)
        before = time.monotonic()
        d = drive(int(seed), params)
        with file.open("xb") as out:
            out.write(
                gzip.compress(
                    json.dumps(d, separators=(",", ":"), allow_nan=False).encode(),
                    compresslevel=1,
                    mtime=0,
                )
            )
        del d
        print(seed, round(time.monotonic() - before, 1), "seconds", flush=True)
    with gzip.open(file) as src:
        d = json.load(src)
    assert d["seed"] == int(seed) and d["params"] == params
    m = rollup(d)
    m["trace_sha256"] = sha256(file.read_bytes()).hexdigest()
    print(
        seed,
        m["family"],
        m["ok"],
        [k for k, v in m["checks"].items() if not v],
        m["bad"],
        m["npc"],
        round(m["distance_m"], 1),
        [round(x, 2) for x in m["near_thirds"]],
        m["near_moves"],
        m["warned_moves"],
        flush=True,
    )
    return seed, m


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["seal", "run", "verify"])
    ap.add_argument("out", type=Path)
    ap.add_argument("--workers", type=int, default=3)
    opt = ap.parse_args()
    folder = opt.out.resolve()
    manifest = folder / "manifest.json"
    if opt.mode == "seal":
        folder.mkdir(parents=True, exist_ok=False)
        publish(manifest, dict(sources=policy(), input=build(secrets.token_hex(32))))
        print("Manifest SHA256", sha256(manifest.read_bytes()).hexdigest(), flush=True)
        return
    cases = sealed(manifest)
    with ProcessPoolExecutor(max_workers=opt.workers, max_tasks_per_child=1) as pool:
        result = dict(
            pool.map(job, [(folder, s, p, opt.mode) for s, p in cases.items()])
        )
    assert cases == sealed(manifest)
    if opt.mode == "run":
        publish(folder / "summary.json", result)
    else:
        assert result == json.loads(
            (folder / "summary.json").read_text(encoding="utf-8")
        )
    print("Routes passed", sum(m["ok"] for m in result.values()), "/", len(result))
    return int(any(not m["ok"] for m in result.values()))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Leave assertions enabled")
    raise SystemExit(main())
