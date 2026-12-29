"""Run all course exercises against a Studio server or the single-file handout."""

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
RULE = "gap <= 0 or (closing > 0 and gap / closing <= threshold)"


def check_bridge(page):
    """Opt-in test for a fresh, local Studio test workspace."""
    page.locator("#run").click()
    page.locator("#download").wait_for(timeout=240000)
    with page.expect_download() as original:
        page.click("#download")
    page.click("#summaryView")
    with page.context.expect_page() as opened:
        page.get_by_text("在开发课中复盘").click()
    review = opened.value
    expect(review.locator("#lesson>select")).to_have_value("user0")
    assert "来自 Studio" in review.inner_text("#experiment")
    with review.expect_download() as replay:
        review.click("#save")
    assert json.loads(replay.value.path().read_bytes()) == json.loads(
        original.value.path().read_bytes()
    )
    review.close()
    print("PASS selected Studio run matches lesson 09 export")


def check_help_icons(page):
    for name in ("taskHelp", "help", "startGuide", "hint", "solve", "note"):
        button = page.locator("#" + name)
        expect(button).to_be_visible()
        expect(button).to_have_accessible_name(re.compile(r"\S{2,}"))

    # Use a separate touch context so desktop tests retain pointer and hover support.
    phone = page.context.browser.new_page(
        viewport={"width": 320, "height": 700}, has_touch=True
    )
    try:
        phone.set_default_timeout(5000)
        phone.goto(page.url)
        phone.locator("main").wait_for()
        for name in ("taskHelp", "hint"):
            phone.locator("#" + name).tap()
            expect(phone.locator("#dialog")).to_be_visible()
            assert phone.inner_text("#modal-body").strip()
            assert phone.locator("#dialog").evaluate("e=>e.scrollWidth<=e.clientWidth")
            phone.locator("#close").tap()
            expect(phone.locator("#dialog")).to_be_hidden()
        assert phone.inner_text("#amount") == "0 / 9"
    finally:
        phone.close()


def check_task_help(page):
    # Opening the help dialog must not recreate the current exercise or mark it done.
    answer = page.locator("#lesson input[type=number]")
    answer.fill("0.3")
    button = page.locator("#taskHelp")
    button.press("Enter")
    expect(page.locator("#dialog")).to_be_visible()
    expect(page.locator("#modal-title")).to_contain_text("本课说明")
    assert page.inner_text("#modal-body").strip()
    page.keyboard.press("Escape")
    expect(button).to_be_focused()
    assert page.input_value("#seek") == "109"
    assert page.input_value("#threshold") == "3"
    assert answer.input_value() == "0.3"
    assert page.inner_text("#amount") == "6 / 9"


def check_practice(page):
    page.click("#startGuide")
    page.click("#practice button")
    assert "复合交互" in page.inner_text("#adjust")
    page.select_option("#practice select[name=scene]", "mixed")
    page.fill("#practice input", "2025")
    page.click("#practice button")
    assert "2026" in page.inner_text("#adjust")
    page.fill("#practice input", "2026")
    page.click("#practice button")
    page.click("#stopRun")
    assert "终止" in page.inner_text("#meaning")
    page.click("#holdPlayback")
    assert "跟随最新" in page.inner_text("#meaning")
    page.locator(".guide-steps button").last.click()
    assert "下载数据" in page.inner_text("dialog") and "drive.json" in page.inner_text(
        "dialog"
    )
    page.keyboard.press("Escape")
    page.click("#hint")
    page.locator("#modal-body button").click()
    assert "第 98 帧" in page.inner_text("dialog")
    page.click("#close")
    assert page.inner_text("#amount") == "0 / 9"


def check_code(page):
    page.click("#coding")
    for control, panel in (("info", "key"), ("solve", "solution")):
        assert page.is_hidden("#rule-" + panel)
        page.click("#rule-" + control)
        assert page.is_visible("#rule-" + panel)
        page.click("#rule-" + control)
        assert page.is_hidden("#rule-" + panel)
    page.click("#rule-run")
    assert "刚好到达阈值" in page.inner_text("#rule-result")
    assert page.is_disabled("#rule-download")
    page.click("#rule-hint")
    assert "临界值" in page.inner_text("#rule-hints")
    for invalid in ("print(1)", "gap / closing <= threshold", "gap", "9 * " * 48):
        page.fill("#rule-draft", invalid)
        page.click("#rule-run")
        assert page.is_disabled("#rule-download") and page.inner_text("#rule-result")
    page.fill("#rule-draft", RULE)
    page.locator("#rule-draft").press("Control+Enter")
    assert "2739 项检查全部通过" in page.inner_text("#rule-result")
    with page.expect_download() as script:
        page.click("#rule-download")
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "warn_lab.py"
        script.value.save_as(path)
        # Only run the reviewed, deterministic script built from the bundled fixtures.
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != "10312fd0053c21065ca20c1070fcc2cdfd26837bd62101a940bd3c051688d4e4":
            raise ValueError(
                "Review exported script before executing changed content: " + digest
            )
        result = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", str(path)],
            text=True,
            capture_output=True,
            check=True,
            timeout=10,
            encoding="utf-8",
        )
        assert "首次提示帧 109 提示帧数 11" in result.stdout
        assert "首次提示帧 112 提示帧数 3" in result.stdout
    page.fill("#rule-draft", RULE + " ")
    assert page.is_disabled("#rule-download")
    page.fill("#rule-draft", RULE)
    page.keyboard.press("Escape")
    assert page.inner_text("#amount") == "6 / 9"


def check_inquiry(page, i):
    page.click("#inquiry")
    assert page.is_hidden(".iq-lab")
    page.locator(".iq-predict button").nth([1, 0, 1, 0, 1, 0, 0, 1, 0][i]).click()
    assert "答对了" in page.inner_text(".iq-predict p")
    assert page.is_visible(".iq-lab")
    assert page.is_hidden(".iq-detail")
    page.click(".iq-info")
    assert page.is_visible(".iq-formula")
    page.click(".iq-info")
    assert page.is_hidden(".iq-detail")
    page.click(".iq-pin")
    assert not any(c in "123456789" for c in page.inner_text(".iq-delta"))
    page.locator(".iq-control input").press("End")
    assert "NaN" not in page.inner_text(".iq-formula")
    page.locator(".iq-transfer button").nth([1, 0, 1, 0, 1, 1, 0, 1, 0][i]).click()
    assert "答对了" in page.inner_text(".iq-transfer p")
    assert page.locator("dialog").evaluate("e=>e.scrollWidth<=e.clientWidth")
    page.keyboard.press("Escape")
    if i in (2, 5, 8):
        page.click("#project")
        page.fill("#task-0", "0")
        page.fill("#task-1", "0")
        page.click(".project button")
        assert page.is_visible(".project .retry")
        x, y = {2: (1, 3.9), 5: (8.242, -1.556), 8: (1, 24)}[i]
        page.fill("#task-0", str(x))
        page.fill("#task-1", str(y))
        page.click(".project button")
        assert "两项都对" in page.inner_text(".project [role=status]")
        assert page.locator("dialog").evaluate("e=>e.scrollWidth<=e.clientWidth")
        page.keyboard.press("Escape")


def check_records(page):
    page.click("#records")
    page.fill("#journal", "查证据 <b>只作为文本</b>")
    with page.expect_download() as notes:
        page.click("#notes")
    assert "没有完成变道" in notes.value.path().read_text(encoding="utf8")
    with page.expect_download() as backup:
        page.click("#backup")
    payload = backup.value.path().read_bytes()
    record = json.loads(payload)
    assert (
        record["draft"] == RULE
        and len(record["done"]) == 9
        and b'"frames"' not in payload
    )
    assert "只作为文本" in record["notes"][8]
    page.evaluate("localStorage.clear()")  # isolated test browser
    page.reload()
    page.locator("main").wait_for()
    assert page.inner_text("#amount") == "0 / 9"
    page.click("#records")
    page.fill("#journal", "保留现有笔记")
    for buf, expected in [(b'{"done":[0]}', "请选择"), (payload, "合并完成")]:
        page.set_input_files(
            "#restoreFile",
            {"name": "b.json", "mimeType": "application/json", "buffer": buf},
        )
        expect(page.locator("#restoreStatus")).to_contain_text(expected)
    assert page.input_value("#journal") == "保留现有笔记"
    page.select_option("#noteLesson", "8")
    assert "只作为文本" in page.input_value("#journal")
    page.click("#close")
    page.locator("nav button").nth(6).click()
    page.click("#coding")
    assert page.input_value("#rule-draft") == RULE
    page.click("#close")
    page.locator("nav button").last.click()


def verify(page):
    page.set_default_timeout(5000)
    page.locator("main").wait_for()
    check_help_icons(page)
    check_practice(page)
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
    check_code(page)
    number(0.3)
    assert "先把" in page.inner_text("#response")
    page.locator("#threshold").fill("3")
    assert "0:10.9" in page.inner_text("#experiment")
    page.get_by_text("定位 B", exact=True).click()
    assert page.input_value("#seek") == "109"
    check_task_help(page)
    number(0.3)
    passed(7)
    page.get_by_text("回看 A 组", exact=True).click()
    assert page.is_visible("#timeline") and page.inner_text("#target") == "36.0"
    page.get_by_text("对照结果", exact=True).click()
    assert page.is_hidden("#timeline") and page.is_visible("#experiment")
    page.get_by_text("回看 B 组", exact=True).click()
    assert page.inner_text("#target") == "32.4"
    with page.expect_download() as download:
        page.click("#save")
    other = download.value.path().read_bytes()
    assert len(json.loads(other)["frames"]) == 573
    answer(1)
    passed(8)
    page.locator("#events button").first.click()
    frame = page.input_value("#seek")
    page.click("#chartTab")
    assert page.is_visible("#chart") and page.is_hidden("#experiment")
    page.click("#summaryTab")
    assert page.is_visible("#experiment") and page.input_value("#seek") == frame
    for name in ("panic", "mixed", "weave", "queue", "navigate", "contest"):
        page.locator("#lesson>select").select_option(name)
        assert "通过" in page.inner_text("#experiment")
    page.locator("#lesson form select").select_option("pass")
    page.fill("textarea", "该样例的自车没有完成变道，需要增加种子再试。")
    number(0)
    passed(9)

    def load(*files):
        page.set_input_files(
            "#files",
            [
                {"name": f"{i}.json", "mimeType": "application/json", "buffer": buf}
                for i, buf in enumerate(files)
            ],
        )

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
    check_records(page)
    with page.expect_download() as kit:
        page.click("#kit")
    with zipfile.ZipFile(io.BytesIO(kit.value.path().read_bytes())) as z:
        assert z.testzip() is None
        assert json.loads(z.read("01-alert/drive.json")) == json.loads(drive)
        for name in z.namelist():
            if name.endswith((".py", ".md")):
                # Windows checkout may use CRLF while the embedded kit uses LF.
                assert z.read(name).replace(b"\r\n", b"\n") == (HERE / name).read_text(
                    encoding="utf-8"
                ).encode("utf-8")
    page.reload()
    page.locator("main").wait_for()
    assert page.inner_text("#amount") == "9 / 9"
    assert page.locator("#lesson>select").input_value() == "contest"
    for w in (1366, 1024, 768, 390, 360, 320):
        page.set_viewport_size({"width": w, "height": 768})
        page.wait_for_function(
            "() => document.querySelector('#directory').open === (innerWidth > 1050)"
        )
        for i in range(9):
            if not page.locator("#directory").evaluate("e=>e.open"):
                page.click("#directory summary")
            page.locator("nav button").nth(i).click()
            assert not page.locator("#extras details:visible").count(), (w, i)
            assert page.is_visible("#taskHelp"), (w, i)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                w,
                i,
            )
            if w in (1366, 320):
                check_inquiry(page, i)
            if i not in (4, 7):
                assert page.locator("#road").bounding_box()["height"] > 170
    print(
        "PASS 9 lessons and inquiries, 3 projects, code and Python export, 6 widths, "
        "keyboard and touch help, backup, playback, imports"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("location", help="Standalone HTML file or Studio root URL")
    parser.add_argument("--chromium")
    parser.add_argument(
        "--run",
        action="store_true",
        help="Also run a short drive in an empty local Studio",
    )
    args = parser.parse_args()
    if args.run and not args.location.startswith(
        ("http://127.0.0.1:", "http://localhost:")
    ):
        parser.error("--run needs a local Studio URL")
    if not __debug__:
        raise RuntimeError("Run without -O")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        context = browser.new_context(viewport={"width": 1366, "height": 768})
        errors = []

        def listen(page):
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "console",
                lambda e: errors.append(e.text[:200]) if e.type == "error" else None,
            )

        context.on("page", listen)
        page = context.new_page()
        driver = page
        if args.location.startswith("http"):
            page.goto(args.location)
            for w in (1366, 768, 360, 320):
                page.set_viewport_size({"width": w, "height": 768})
                assert page.evaluate(
                    "document.documentElement.scrollWidth<=innerWidth"
                ), w
            with context.expect_page() as opened:
                page.locator("a.course").click()
            page = opened.value
        else:
            page.goto(Path(args.location).resolve().as_uri())
        verify(page)
        if args.run:
            driver.set_viewport_size({"width": 1366, "height": 768})
            driver.bring_to_front()
            check_bridge(driver)
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    main()
