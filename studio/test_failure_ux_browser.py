"""Actual browser failure navigation and legacy-history isolation; archived records only."""
import argparse,subprocess,sys
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from contract import *
def main():
    p=argparse.ArgumentParser()
    for k in ("work","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();receipt=read(a.output/"archive_acceptance.json")
    proc=subprocess.Popen([sys.executable,str(ROOT/"studio.py"),"--engine",str(a.work/"unused_engine"),"--models",str(ROOT/"models"),
       "--workspace",str(a.work/"studio_runs"),"--port","0","--no-browser"],stdout=subprocess.PIPE,text=True)
    try:
        url=proc.stdout.readline().strip();require(url.startswith("http://127.0.0.1:"),"server failed")
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True,args=["--no-sandbox"]);page=b.new_page(viewport={"width":1440,"height":1100},device_scale_factor=1)
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)));page.goto(url)
            def pick(name):
                page.locator("#history .history-row").filter(has_text=name).get_by_role("button",name="查看").click()
            pick("R1 202");page.locator("#sceneView").wait_for(state="visible")
            expect(page.locator("#replaySeed option")).to_have_count(3)
            require("202" in page.locator("#resultContext").inner_text() and "高压力路口" in page.locator("#resultContext").inner_text(),"history context wrong")
            require("下一次仿真设置" in page.locator("aside h2").inner_text(),"next-run setup ambiguous")
            page.locator("#replaySeed").select_option("57057")
            page.locator("#failureBefore").click()
            require(page.locator("#replayTime").inner_text().startswith("17.2"),"pre-failure jump wrong")
            require("21.2 s" in page.locator("#failureSummary").inner_text(),"wrong failure time")
            page.screenshot(path=str(a.output/"studio_before_failure.png"),full_page=True)
            page.locator("#failureJump").click()
            require(page.locator("#replayTime").inner_text().startswith("21.2") and "驶离道路" in page.locator("#replayEvent").inner_text(),"failure jump wrong")
            require(page.locator("#egoCanvas").get_attribute("data-actor-count")=="3","actual actor count lost")
            page.screenshot(path=str(a.output/"studio_failure_detail.png"),full_page=True)
            page.locator("#cameraMode").select_option("overview")
            page.screenshot(path=str(a.output/"studio_failure_overview.png"),full_page=True)
            page.locator("#replaySeed").select_option("57056");require(page.locator("#failureJump").is_disabled(),"false failure event")
            pick("R1 101");expect(page.locator("#resultContext")).to_contain_text("弯道跟踪",timeout=10000)
            expect(page.locator("#sceneNote")).to_contain_text("无道路/邻车几何",timeout=10000)
            expect(page.locator("#replaySeed option")).to_have_count(3,timeout=10000)
            expect(page.locator("#sceneView")).to_be_hidden()
            require(page.locator("#egoCanvas").get_attribute("data-actor-count") is None and page.locator("#egoCanvas").get_attribute("data-map-features") is None,"stale map/actors")
            require(page.locator("#failureJump").is_disabled() and "无道路/邻车几何" in page.locator("#sceneNote").inner_text(),"legacy misleading")
            pick("R1 202");page.locator("#sceneView").wait_for(state="visible")
            expect(page.locator("#replaySeed option")).to_have_count(3,timeout=10000)
            page.locator("#replaySeed").select_option("57057");page.locator("#failureJump").click()
            page.set_viewport_size({"width":390,"height":844});page.wait_for_timeout(300)
            require(page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),"mobile overflow")
            page.screenshot(path=str(a.output/"studio_failure_mobile.png"),full_page=True)
            require(not errors,"browser errors: "+str(errors));b.close()
        write(a.output/"ux_acceptance.json",{"schema":"r1_studio_p2_failure_ux_v1","source_run":receipt["new_run"],
           "result_context":True,"failure_jump":True,"pre_failure_jump":True,"legacy_isolation":True,"mobile":True,
           "failure_seed":57057,"first_failure_s":21.2,"pre_failure_s":17.2,"javascript_errors":errors,
           "new_simulation_steps":0,"manual_visual_review":False})
    finally:proc.terminate();proc.wait(timeout=10)
if __name__=="__main__":main()
