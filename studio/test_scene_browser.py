"""Test actual scene replay in Chromium using the exact completed HTTP evidence."""
import argparse,subprocess,sys,json
from pathlib import Path
from playwright.sync_api import sync_playwright
from contract import *
def main():
    p=argparse.ArgumentParser()
    for k in ("workspace","models","receipt","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True);rec=read(a.receipt)
    require(rec["schema"]=="r1_studio_p2_scene_http_v1" and rec["reserved_access"] is False,"wrong live evidence")
    proc=subprocess.Popen([sys.executable,str(ROOT/"studio.py"),"--engine",str(a.output/"unused_engine"),"--models",str(a.models),
        "--workspace",str(a.workspace),"--port","0","--no-browser"],stdout=subprocess.PIPE,text=True)
    try:
        url=proc.stdout.readline().strip();require(url.startswith("http://127.0.0.1:"),"server startup failed")
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True,args=["--no-sandbox"])
            page=b.new_page(viewport={"width":1440,"height":1100},device_scale_factor=1)
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)));page.goto(url)
            page.locator('[data-page-target="history"]').click()
            row=page.locator("#history .history-row").filter(has_text=rec["run_id"])
            row.wait_for(state="visible",timeout=30000)
            row.get_by_role("button",name="查看记录",exact=True).click()
            page.locator("#sceneView").wait_for(state="visible");page.wait_for_function("document.querySelector('#replaySeed').options.length===3")
            data=page.request.get(url+"/api/replay/"+rec["run_id"]).json()
            require(data["map_geometry_available"] and data["scene_summary"]==rec["scene_summary"],"browser scene receipt mismatch")
            ep=next(e for e in data["episodes"] if e["seed"]==57057)
            index=max(range(len(ep["frames"])),key=lambda i:len(ep["frames"][i]["traffic"]))
            frame=ep["frames"][index]
            page.locator("#replaySeed").select_option(str(ep["seed"]))
            page.locator("#replaySlider").evaluate("(e,i)=>{e.value=String(i);e.dispatchEvent(new Event('input'));}",index)
            require(page.locator("#egoCanvas").get_attribute("data-actor-count")==str(len(frame["traffic"])),"actor display mismatch")
            require(page.locator("#egoCanvas").get_attribute("data-map-features")==str(len(ep["map"]["features"])),"map display mismatch")
            canvas=page.locator("#egoCanvas")
            require(canvas.evaluate("""c => {
                const pixels=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                const color=Number.parseInt(R1Road.palette.lane.slice(1),16);
                return pixels.some((red,i) => i%4===0 && red===(color>>16)
                    && pixels[i+1]===((color>>8)&255) && pixels[i+2]===(color&255));
            }"""),"no road lane pixels")
            page.screenshot(path=str(a.output/"scene_follow_desktop.png"),full_page=True)
            follow=canvas.evaluate("(c)=>c.toDataURL()")
            page.locator("#cameraMode").select_option("overview")
            require(canvas.evaluate("(c)=>c.toDataURL()")!=follow,"overview did not redraw the archived map")
            page.screenshot(path=str(a.output/"scene_overview_desktop.png"),full_page=True)
            page.locator("#replaySlider").evaluate("(e)=>{e.value='0';e.dispatchEvent(new Event('input'));}")
            page.locator("#replayPlay").click();page.wait_for_timeout(450);page.locator("#replayPlay").click()
            require(int(page.locator("#replaySlider").input_value())>0,"playback did not advance")
            page.set_viewport_size({"width":390,"height":844});page.wait_for_timeout(300)
            require(page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),"mobile overflow")
            page.screenshot(path=str(a.output/"scene_mobile.png"),full_page=True)
            require(not errors,"browser errors: "+str(errors));b.close()
        write(a.output/"browser_acceptance.json",{"schema":"r1_studio_p2_scene_browser_v1","source_run":rec["run_id"],
            "actual_map":True,"actual_actors":True,"follow_overview":True,"playback":True,"mobile":True,
            "sample_seed":ep["seed"],"sample_step":frame["step"],"sample_actor_count":len(frame["traffic"]),
            "javascript_errors":errors,"new_simulation_steps":0,"manual_visual_review":False})
    finally:proc.terminate();proc.wait(timeout=10)
if __name__=="__main__":main()
