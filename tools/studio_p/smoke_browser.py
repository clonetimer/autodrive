"""Optional browser acceptance test for a local Studio build and JSON export."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def check(python, chromium, exe=None):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    studio = Path(__file__).resolve().parents[2] / "studio/studio.py"
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as api:
        command = [python, str(studio), "--port", "0", "--no-browser", "--workspace", tmp]
        if exe:
            if sys.platform != "win32":
                raise SystemExit("--exe requires Windows")
            exe = Path(exe).resolve(strict=True)
            command = [str(exe), "--smoke-ui", tmp]
        process = subprocess.Popen(
            command,
            cwd=exe.parent if exe else None,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf8",
        )
        try:
            url = process.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:")
            browser = api.chromium.launch(executable_path=chromium, headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            assert page.locator(".brand").inner_text().find("R2.3-P") >= 0
            page.locator("#run").click()
            page.locator("#download").wait_for(state="visible", timeout=240000)
            with page.expect_download() as receipt:
                page.locator("#download").click()
            result = json.loads(receipt.value.path().read_bytes())
            assert result["metrics"]["ok"] and result["version"] == "R2.3-P"
            samples = result["frames"]
            assert len(samples) == result["metrics"]["frames"]
            expected = [row["i"] for row in samples for _ in row["events"]]
            assert expected and page.locator("#events button").count() == len(expected)
            for width in (1280, 360):
                page.set_viewport_size({"width": width, "height": 900})
                page.locator("#home").click()
                page.locator("#events button").last.click()
                assert int(page.locator("#slider").input_value()) == expected[-1]
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                print(width, "px, frame", expected[-1], "of", len(samples))
            page.reload()
            page.locator("#history button").first.click()
            page.locator("#download").wait_for(state="visible")
            assert int(page.locator("#slider").get_attribute("max")) == len(samples) - 1
            assert not errors, errors
            print("PASS", len(expected), "events, replay, history, export")
            browser.close()
        finally:
            if exe and process.poll() is None:
                # Stop this launcher and its bundled Python server, even on UI failure.
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    check=True,
                    timeout=20,
                )
            else:
                process.terminate()
            process.wait(timeout=20)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    source = ap.add_mutually_exclusive_group()
    source.add_argument(
        "--python", default=sys.executable, help="Interpreter with MetaDrive installed"
    )
    source.add_argument("--exe", help="Extracted Windows preview executable")
    ap.add_argument("--chromium", default=None)
    args = ap.parse_args()
    check(args.python, args.chromium, args.exe)
