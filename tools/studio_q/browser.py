"""Exercise the controller selections, exports and restored history in Studio."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def check(python, chromium, versions=("P", "Q")):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    studio = Path(__file__).resolve().parents[2] / "studio/studio.py"
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as api:
        proc = subprocess.Popen(
            [python, str(studio), "--port", "0", "--no-browser", "--workspace", tmp],
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf8",
        )
        try:
            base = proc.stdout.readline().strip()
            assert base.startswith("http://127.0.0.1:")
            browser = api.chromium.launch(executable_path=chromium, headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base)
            assert page.locator("#planner").input_value() == "P"
            for version in versions:
                page.locator("#planner").select_option(version)
                if version == "R":
                    assert "短程与 Q 相同" in page.locator("#hint").inner_text()
                    page.locator('.lengths label').nth(1).click()
                    assert "周车行为" in page.locator("#hint").inner_text()
                    page.locator('.lengths label').first.click()
                page.locator("#run").click()
                page.wait_for_function(
                    "v => document.querySelector('#context').innerText.includes('R2.3-'+v) && document.querySelector('#download').offsetWidth>0",
                    arg=version,
                    timeout=240000,
                )
                with page.expect_download() as receipt:
                    page.locator("#download").click()
                record = json.loads(receipt.value.path().read_bytes())
                assert (
                    record["request"]["planner"] == version
                    and record["version"] == "R2.3-" + version
                )
                assert record["metrics"]["ok"] and not record["metrics"]["bad"]
                samples = record["frames"]
                assert len(samples) == record["metrics"]["frames"]
                expected = [r["i"] for r in samples for _ in r["events"]]
                assert expected and page.locator("#events button").count() == len(
                    expected
                )
                for width in (1280, 768, 360):
                    page.set_viewport_size({"width": width, "height": 900})
                    page.locator("#home").click()
                    page.locator("#events button").last.click()
                    assert int(page.locator("#slider").input_value()) == expected[-1]
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    )
                print(
                    version, len(samples), "frames", len(expected), "events", flush=True
                )
            page.reload()
            for version in versions:
                page.locator("#history button").filter(
                    has_text="R2.3-" + version
                ).first.click()
                page.wait_for_function(
                    "v => document.querySelector('#context').innerText.includes('R2.3-'+v) && document.querySelector('#download').offsetWidth>0",
                    arg=version,
                )
                with page.expect_download() as receipt:
                    page.locator("#download").click()
                assert (
                    json.loads(receipt.value.path().read_bytes())["version"]
                    == "R2.3-" + version
                )
            assert not errors, errors
            print("PASS", versions, "history, event seeking and JSON export")
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=20)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--chromium")
    ap.add_argument("--with-r", action="store_true")
    args = ap.parse_args()
    check(args.python, args.chromium, ("P", "Q", "R") if args.with_r else ("P", "Q"))
