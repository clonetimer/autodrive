"""Run the default Studio route via HTTP, including from the extracted Windows ZIP."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error


def main():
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

            assert b"R2.3-G" in get("/") and b"drive.js" in get("/")
            assert b"app.js" in get("/classic")
            assert get("/drive.js") and get("/drive.css")
            token = json.loads(get("/api/state"))["token"]
            req = dict(scene="mixed", km=0, seed=2026)
            job = post("/api/drive", req)["id"]
            try:
                post("/api/drive", req)
                raise AssertionError("Duplicate launch")
            except urllib.error.HTTPError as e:
                assert e.code == 400
            samples = []
            until = time.monotonic() + 210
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
            assert result["metrics"] == m and m["ok"] and len(m["cutins"]) >= 2
            assert len(m["retention"]) == 1 and m["changes"] >= 1
            assert m["margin_m"] >= 0 and not m["bad"] and not m["npc"]
            assert any(t["intent"] != "未见明显横移" for t in samples)
            print("Studio R2.3-G default drive passed", m, flush=True)
        finally:
            proc.terminate()
            proc.wait(timeout=15)


if __name__ == "__main__":
    main()
