"""Run the default Studio route via HTTP, including from the extracted Windows ZIP."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def main(long=False, planner="P"):
    root = Path(__file__).resolve().parent
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.Popen(
            [
                sys.executable,
                str(root / "studio.py"),
                "--port",
                "0",
                "--no-browser",
                "--workspace",
                tmp,
            ],
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        try:
            url = proc.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:")

            def get(path):
                with opener.open(url + path, timeout=10) as response:
                    return response.read()

            def post(path, obj):
                req = urllib.request.Request(
                    url + path,
                    data=json.dumps(obj).encode(),
                    headers={
                        "Content-Type": "application/json",
                        "X-Studio-Token": token,
                        "Origin": url,
                    },
                )
                with opener.open(req, timeout=10) as response:
                    return json.load(response)

            assert b"R2.3-P" in get("/") and b"drive.js" in get("/")
            assert b"app.js" in get("/classic")
            assert get("/drive.js") and get("/drive.css")
            token = json.loads(get("/api/state"))["token"]
            req = {"scene": "mixed", "km": 5 if long else 0, "seed": 2026}
            if planner != "P":
                req["planner"] = planner
            job = post("/api/drive", req)["id"]
            try:
                post("/api/drive", req)
                raise AssertionError("Duplicate launch")
            except urllib.error.HTTPError as e:
                assert e.code == 400
            samples = []
            until = time.monotonic() + (480 if long else 210)
            while True:
                r = json.loads(get(f"/api/drive/{job}?after={len(samples) - 1}"))
                samples.extend(r["frames"])
                if r["status"] != "running":
                    break
                if time.monotonic() > until:
                    post("/api/stop", {})
                    raise TimeoutError(job)
                time.sleep(0.25)
            if r["status"] != "complete":
                raise RuntimeError(json.loads(get("/api/run/" + job))["log_tail"])
            result = json.loads(get("/download/" + job + "/drive.json"))
            m = r["metrics"]
            assert result["frames"] == samples and result["request"] == req
            assert [s["i"] for s in samples] == list(range(m["frames"]))
            assert result["version"] == r["version"] == "R2.3-" + planner
            assert result["metrics"] == m and m["ok"], m
            assert not m["bad"] and not m["npc"]
            if long:
                assert samples[-1]["s"] >= 4999
                assert len(m["traffic"]["thirds"]) == 3 and all(
                    m["traffic"]["coverage"].values()
                ), m
            else:
                assert len(m["cutins"]) >= 2
                assert len(m["retention"]) == 1 and m["changes"] >= 1
                assert m["margin_m"] >= 0
            assert any(t["intent"] != "未见明显横移" for t in samples)
            print(f"Studio R2.3-{planner} drive passed", m, flush=True)
        finally:
            proc.terminate()
            proc.wait(timeout=15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--long",
        action="store_true",
        help="Exercise long-road planning via a 5 km request",
    )
    parser.add_argument("--planner", choices=("P", "Q", "R"), default="P")
    args = parser.parse_args()
    main(args.long, args.planner)
