"""Real Chromium review of the recorded P1 evidence, not a simulated screenshot."""
import argparse,json,subprocess,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from contract import *
def main():
    p=argparse.ArgumentParser()
    for k in ("work","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    runs=a.work/"studio_runs";folder=next(x for x in runs.iterdir() if (x/"request.json").is_file())
    proc=subprocess.Popen([sys.executable,str(ROOT/"studio.py"),"--engine",str(a.work/"unused_engine"),"--models",str(a.work/"package/AutoDrive_R1_Studio/models"),"--workspace",str(runs),"--port","0","--no-browser"],stdout=subprocess.PIPE,text=True)
    try:
        url=proc.stdout.readline().strip();require(url.startswith("http://127.0.0.1:"),"server failed")
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,args=["--no-sandbox"])
            page=browser.new_page(viewport={"width":1440,"height":1050},device_scale_factor=1)
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(url);page.locator('[data-page-target="history"]').click();page.locator("#history .history-row").filter(has_text="R1 101").wait_for(state="visible",timeout=30000);page.locator("#history .history-row").filter(has_text="R1 101").get_by_role("button",name="查看记录").click()
            page.locator("#replay").wait_for(state="visible",timeout=30000)
            page.wait_for_function("document.querySelector('#replaySeed').options.length===3")
            page.locator("#replaySeed").select_option("57002")
            page.locator("#replaySlider").evaluate("(e)=>{e.value='200';e.dispatchEvent(new Event('input'));}")
            require("20.1" in page.locator("#replayTime").inner_text(),"timeline selection failed")
            page.locator("#replayPlay").click();page.wait_for_timeout(350);page.locator("#replayPlay").click()
            require(int(page.locator("#replaySlider").input_value())>200,"playback did not advance")
            page.locator("#replaySlider").evaluate("(e)=>{e.value='200';e.dispatchEvent(new Event('input'));}")
            require(page.locator("#success").inner_text()=="100.0%" and page.locator("#replayTelemetry div").count()==6,"actual metrics missing")
            require(page.locator("#egoCanvas").evaluate("(c)=>c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===2&&v<150)"),"canvas blank")
            page.screenshot(path=str(a.output/"studio_replay_desktop.png"),full_page=True)
            page.set_viewport_size({"width":390,"height":844});page.wait_for_timeout(300)
            require(page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),"mobile horizontal overflow")
            page.screenshot(path=str(a.output/"studio_replay_mobile.png"),full_page=True)
            require(not errors,"browser JavaScript errors: "+str(errors))
            browser.close()
        write(a.output/"browser_acceptance.json",{"schema":"r1_studio_p2_browser_v1","source_run":folder.name,
            "desktop":True,"mobile":True,"select_seed":True,"scrub":True,"play_pause":True,"canvas_pixels_checked":True,
            "javascript_errors":errors,"new_simulation_steps":0,"manual_visual_review":False})
    finally:
        proc.terminate();proc.wait(timeout=10)
if __name__=="__main__":main()
