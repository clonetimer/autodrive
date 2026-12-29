"""Run all course exercises against a Studio server or the single-file handout."""
import argparse
import io
import json
import zipfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent


def verify(page):
    page.set_default_timeout(5000)
    page.locator("main").wait_for()
    page.locator("#startGuide").click()
    assert "AutoDrive.exe" in page.locator("dialog").inner_text()
    page.keyboard.press("Escape")
    page.locator("#help").click()
    assert "车道" in page.locator("dialog").inner_text()
    page.click("#close")
    page.click("#play")
    expect(page.locator("#seek")).not_to_have_value("0")
    page.click("#play")

    def passed(n):
        assert page.locator("#amount").inner_text() == f"{n} / 9"
        assert page.locator("#response.ok").is_visible()
        if n < 9:
            page.click("#next")

    def answer(n):
        page.locator(".choice").nth(n).click()

    def number(value):
        page.fill("#lesson input[type=number]", str(value))
        page.click("#lesson form button")

    page.locator("#events button").first.click()
    assert "再试" in page.inner_text("#response")
    page.locator("#events button").filter(has_text="主动制动").click()
    assert page.input_value("#seek") == "98"
    assert page.inner_text("#v") == "30.0"
    page.click("#nextFrame")
    assert page.input_value("#seek") == "99"
    page.click("#prevFrame")
    with page.expect_download() as download:
        page.click("#save")
    drive = download.value.path().read_bytes()
    assert len(json.loads(drive)["frames"]) == 541
    passed(1)
    answer(0)
    assert "再试" in page.inner_text("#response")
    answer(1)
    passed(2)
    number(0.8)
    passed(3)
    answer(1)
    passed(4)
    answer(2)
    passed(5)
    number(2.92)
    passed(6)
    number(0.3)
    assert "先把" in page.inner_text("#response")
    page.locator("#threshold").fill("3")
    assert "0:10.9" in page.inner_text("#experiment")
    page.get_by_text("定位 B", exact=True).click()
    assert page.input_value("#seek") == "109"
    number(0.3)
    passed(7)
    page.get_by_text("回看 B 组", exact=True).click()
    assert page.inner_text("#target") == "32.4"
    with page.expect_download() as download:
        page.click("#save")
    other = download.value.path().read_bytes()
    assert len(json.loads(other)["frames"]) == 573
    answer(1)
    passed(8)
    for name in ("panic", "mixed", "weave", "queue", "navigate", "contest"):
        page.locator("#lesson>select").select_option(name)
        assert "通过" in page.inner_text("#experiment")
    page.locator("#lesson form select").select_option("pass")
    page.fill("textarea", "该样例的自车没有完成变道，需要增加种子再试。")
    number(0)
    passed(9)

    def load(*files):
        page.set_input_files("#files", [
            {"name": f"{i}.json", "mimeType": "application/json", "buffer": buf}
            for i, buf in enumerate(files)
        ])

    load(b"bad")
    page.locator("#notice").wait_for()
    load(drive, other)
    page.get_by_text("两份导入记录", exact=True).wait_for()
    assert "57.2" in page.inner_text("#experiment")
    page.locator("#lesson>select").select_option("user1")
    assert page.inner_text("#target") == "32.4"
    broken = json.loads(drive)
    broken["frames"][0]["i"] = 4
    load(json.dumps(broken).encode())
    page.locator("#notice").wait_for()
    assert "第 0 帧" in page.inner_text("#notice")
    with page.expect_download() as notes:
        page.click("#notes")
    assert "没有完成变道" in notes.value.path().read_text(encoding="utf8")
    with page.expect_download() as kit:
        page.click("#kit")
    with zipfile.ZipFile(io.BytesIO(kit.value.path().read_bytes())) as z:
        assert z.testzip() is None
        assert json.loads(z.read("01-alert/drive.json")) == json.loads(drive)
        for name in z.namelist():
            if name.endswith((".py", ".md")):
                assert z.read(name) == (HERE / name).read_bytes()
    page.reload()
    page.locator("main").wait_for()
    assert page.inner_text("#amount") == "9 / 9"
    assert page.locator("#lesson>select").input_value() == "contest"
    for w in (1366, 1024, 768, 390, 360, 320):
        page.set_viewport_size({"width": w, "height": 768})
        for i in range(9):
            if not page.locator("#directory").evaluate("e=>e.open"):
                page.click("#directory summary")
            page.locator("nav button").nth(i).click()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (w, i)
            if i not in (4, 7):
                assert page.locator("#road").bounding_box()["height"] > 170
    print("PASS 9 lessons, grading, progress, 6 widths, playback, import, downloads")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("location", help="Standalone HTML file or Studio root URL")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run without -O")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        context = browser.new_context(viewport={"width": 1366, "height": 768})
        errors = []

        def listen(page):
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda e: errors.append(e.text[:200]) if e.type == "error" else None)

        context.on("page", listen)
        page = context.new_page()
        if args.location.startswith("http"):
            page.goto(args.location)
            for w in (1366, 768, 360, 320):
                page.set_viewport_size({"width": w, "height": 768})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
            with context.expect_page() as opened:
                page.locator("a.course").click()
            page = opened.value
        else:
            page.goto(Path(args.location).resolve().as_uri())
        verify(page)
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    main()
