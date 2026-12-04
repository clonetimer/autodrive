"""Real MetaDrive + Chromium acceptance for the live Studio view."""
import argparse,json,subprocess,sys,time
from pathlib import Path
from playwright.sync_api import sync_playwright
from contract import require

def wait_text(locator,needle,timeout):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if needle in locator.inner_text():return
        time.sleep(.1)
    raise TimeoutError("browser text not observed: "+needle)

def main():
    p=argparse.ArgumentParser()
    for k in ("engine","models","workspace","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    proc=subprocess.Popen([sys.executable,str(Path(__file__).with_name("studio.py")),"--engine",str(a.engine.resolve()),
        "--models",str(a.models.resolve()),"--workspace",str(a.workspace.resolve()),"--port","0","--no-browser"],
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    try:
        url=proc.stdout.readline().strip();require(url.startswith("http://127.0.0.1:"),"Studio server failed: "+url)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,args=["--no-sandbox"])
            page=browser.new_page(viewport={"width":1440,"height":1000})
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(url,wait_until="domcontentloaded")
            live_asset=page.request.get(url+"/live.js")
            require(live_asset.status==200 and "R1Live" in live_asset.text(),"live browser module is not served")
            require(page.locator("#vehicleOverview").is_visible(),"persistent vehicle equipment overview missing")
            require(page.locator(".catalog-device").count()>=5,"equipment catalog illustrations missing")
            for width in (1440,1280,390):
                page.set_viewport_size({"width":width,"height":900})
                for target in ("workspace","live","results","history"):
                    page.locator('[data-page-target="'+target+'"]').click()
                    require(page.locator("body").get_attribute("data-page")==target,"navigation failed: "+target)
                    overflow=page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
                    require(not overflow,"horizontal overflow at viewport "+str(width)+" page "+target)
            page.set_viewport_size({"width":1440,"height":1000})
            page.locator('[data-page-target="workspace"]').click()
            require(page.locator("#vehicleOverview").is_visible(),"workspace overview hidden after navigation")
            require(page.locator("#liveStepKpi").count()==1,"cockpit live KPI strip missing")
            require(page.locator("#compareVisual").count()==1,"experiment analysis visualization missing")
            require(page.locator("#comparisonTrajectory").count()==1,"same-seed trajectory overlay canvas missing")
            require(page.locator("#trajectorySeed").count()==1,"same-seed selector missing")
            page.evaluate("""() => drawTrajectoryOverlay(document.querySelector('#comparisonTrajectory'),{
              seed:57001,scene:'curve_tracking',arms:[
                {method:'r1',name:'AutoDrive R1',points:[{step:1,x:0,y:0},{step:2,x:1,y:1}]},
                {method:'base',name:'Base',points:[{step:1,x:0,y:0},{step:2,x:1,y:.5}]},
                {method:'curve',name:'Curve',points:[{step:1,x:0,y:0},{step:2,x:.5,y:1}]},
                {method:'dagger',name:'DAgger',points:[{step:1,x:0,y:0},{step:2,x:1,y:-.5}]}
              ]});
            """)
            require(page.locator("#comparisonTrajectory").evaluate("(c)=>c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===2&&v<220)"),"trajectory overlay canvas was not drawn")
            page.locator("#doctor").click()
            wait_text(page.locator("#ready"),"环境自检通过",180)
            page.locator('[data-page-target="history"]').click()
            page.locator("#historyKind").select_option("doctor")
            require(page.locator(".history-row").count()>=1,"history kind filter did not show doctor record")
            page.locator("#historySearch").fill("环境自检")
            require(page.locator(".history-row").count()>=1,"history keyword search did not find doctor record")
            page.locator("#historyStatus").select_option("complete")
            require(page.locator(".history-row").count()>=1,"history status filter did not show completed doctor record")
            page.locator(".history-row").first.get_by_role("button",name="查看记录").click()
            require(page.locator("#experimentProvenance").is_visible(),"experiment provenance panel missing")
            require("运行编号" in page.locator("#provenanceFields").inner_text(),"run identity metadata missing")
            require(page.locator("#copyRunId").is_visible(),"copy run ID action missing")
            page.locator('[data-page-target="history"]').click()
            page.locator("#historySearch").fill("")
            page.locator("#historyStatus").select_option("all")
            page.locator("#historyKind").select_option("all")
            page.locator('[data-page-target="workspace"]').click()
            page.locator("#lineage").select_option("202")
            page.locator("#scene").select_option("intersection_stress")
            page.locator("#run").click()
            start_deadline=time.monotonic()+60
            while time.monotonic()<start_deadline and page.locator("#live").is_hidden():
                context=page.locator("#resultContext").inner_text()
                if "当前记录：R1 v4.2" in context and page.locator("#status").inner_text() in ("已完成","失败","已停止"):break
                time.sleep(.1)
            if page.locator("#live").is_hidden():
                diagnostic={"status":page.locator("#status").inner_text(),"notice":page.locator("#notice").inner_text(),
                    "ready":page.locator("#ready").inner_text(),"context":page.locator("#resultContext").inner_text(),
                    "log":page.locator("#log").inner_text(),"history":page.locator("#history").inner_text()}
                (a.output/"LIVE_START_DIAGNOSTIC.json").write_text(json.dumps(diagnostic,ensure_ascii=False,indent=2)+"\\n",encoding="utf-8")
                raise AssertionError("live view did not start: "+json.dumps(diagnostic,ensure_ascii=False))
            seen=[];last=None;deadline=time.monotonic()+900;live_screenshot=False
            equipment_step=None;equipment_switch_step=None;equipment_switched=False;mobile_checked=False
            while time.monotonic()<deadline:
                status=page.locator("#status").inner_text()
                raw=page.locator("#liveCanvas").get_attribute("data-step")
                if raw:
                    step=int(raw)
                    if step!=last:seen.append(step);last=step
                    if not live_screenshot and len(seen)>=2 and not page.locator("#live").is_hidden():
                        page.screenshot(path=str(a.output/"live_running.png"),full_page=True);live_screenshot=True
                        # Switch to equipment mode while the MetaDrive worker is still running.
                        if status=="运行中":
                            page.locator("#liveEquipmentTab").click()
                            equipment_switch_step=step;equipment_switched=True
                if equipment_switch_step is not None:
                    raw_equipment=page.locator("#vehicleEquipmentSvg").get_attribute("data-step")
                    if raw_equipment and int(raw_equipment)>equipment_switch_step:
                        equipment_step=int(raw_equipment)
                        if page.locator("#deviceSteeringValue").inner_text()!="等待遥测":
                            page.screenshot(path=str(a.output/"live_equipment_running.png"),full_page=True)
                            page.set_viewport_size({"width":390,"height":844})
                            mobile_checked=page.locator("#liveEquipmentPanel").is_visible()
                            if mobile_checked:page.screenshot(path=str(a.output/"live_equipment_mobile.png"),full_page=True)
                            page.set_viewport_size({"width":1440,"height":1000})
                            equipment_switch_step=None
                if status in ("已完成","失败","已停止"):break
                time.sleep(.1)
            require(status=="已完成","MetaDrive run did not complete: "+status)
            require(len(set(seen))>=2,"browser did not observe multiple live MetaDrive steps: "+str(seen))
            require(live_screenshot,"no screenshot captured during active simulation")
            require(equipment_switched,"equipment mode was not selected during active simulation")
            require(equipment_step is not None,"equipment view did not receive a later real simulation step")
            require(page.locator("#deviceSteeringValue").inner_text()!="等待遥测","steering command not bound to device animation")
            require(page.locator("#deviceWheelValue").inner_text()!="等待遥测","wheel kinematic animation not bound to speed")
            require("未接入" in page.locator(".live-device-card.unavailable").inner_text(),"unavailable sensors not disclosed")
            require(mobile_checked,"mobile equipment view hidden")
            page.locator("#replay").wait_for(state="visible",timeout=30000)
            require(page.locator("#live").is_hidden(),"live view was not cleared on completion")
            require(page.locator("#sceneView").is_visible(),"completed run did not switch to archived scene replay")
            page.locator('[data-page-target="results"]').click()
            replay_buttons=page.locator(".episode-replay-button")
            require(replay_buttons.count()==3,"episode-level replay actions missing")
            replay_buttons.first.click()
            require(page.locator("#replay").is_visible(),"episode replay action did not open replay")
            page.wait_for_function("document.querySelector('#replaySlider').max !== '0'",timeout=30000)
            require(page.locator("#replaySeed").input_value()!="","episode replay action did not select a seed")
            slider=page.locator("#replaySlider")
            before=int(slider.input_value())
            chart=page.locator("#speedCanvas")
            box=chart.bounding_box()
            page.evaluate("""() => {
              const canvas=document.querySelector('#speedCanvas');
              const rect=canvas.getBoundingClientRect();
              canvas.dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:rect.left+rect.width*.8,clientY:rect.top+rect.height*.5}));
            }""")
            page.wait_for_function("(old)=>Number(document.querySelector('#replaySlider').value)!==old",arg=before,timeout=5000)
            after=int(slider.input_value())
            require(after!=before,"speed chart click did not seek the synchronized replay timeline")
            require(chart.get_attribute("aria-valuenow")==str(after),"speed chart accessible position did not track replay")
            require(page.locator("#replayEventTimeline").is_visible(),"archived event timeline container missing")
            event_chips=page.locator("#replayEventTimeline .replay-event-chip:visible:enabled")
            require(event_chips.count()>0,"no available outcome in the archived event timeline")
            state=page.request.get(url+"/api/state").json()
            run=next(record for record in state["history"] if record["kind"]=="run" and record["status"]=="complete")
            archive=page.request.get(url+"/api/replay/"+run["id"]).json()
            seed=int(page.locator("#replaySeed").input_value())
            frames=next(episode["frames"] for episode in archive["episodes"] if episode["seed"]==seed)
            event_at=next(index for index,frame in enumerate(frames)
                          if any(frame.get(key) for key in ("collision","out_of_road","success","truncated")))
            event_chips.first.click()
            require(int(slider.input_value())==event_at,"event timeline did not seek to the archived outcome frame")
            before_key=int(slider.input_value())
            page.locator("#controlCanvas").focus()
            page.keyboard.press("ArrowLeft")
            require(int(slider.input_value())==max(0,before_key-1),"keyboard chart navigation did not seek replay")
            require(not errors,"browser JavaScript errors: "+str(errors))
            page.screenshot(path=str(a.output/"completed_replay.png"),full_page=True)
            browser.close()
        result={"schema":"r1_studio_live_browser_acceptance_v1","backend":"metadrive",
            "live_steps_observed":seen,"distinct_live_steps":len(set(seen)),
            "live_view_seen_before_completion":True,"equipment_view_seen_before_completion":True,
            "equipment_switched_during_run":equipment_switched,"equipment_step_observed":equipment_step,"steering_command_bound":True,"wheel_speed_mapping_bound":True,
            "unavailable_sensors_disclosed":True,"persistent_equipment_overview":True,
            "mobile_equipment_view_visible":True,"completed_history_replay":True,
            "javascript_errors":errors,"native_windows_simulation":False,"reserved_access":False,"training":False}
        (a.output/"LIVE_BROWSER_ACCEPTANCE.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(result,ensure_ascii=False,indent=2))
    finally:
        proc.terminate()
        try:proc.wait(timeout=10)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()

if __name__=="__main__":main()
