"""Actual installed package, real browser start, four-policy simulation, export acceptance."""
import argparse,hashlib,shutil,subprocess,sys,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from comparison import *
from replay_export_acceptance import check_replay_exports
def main():
    p=argparse.ArgumentParser()
    for k in ("application","history","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();a.application=a.application.resolve();a.output.mkdir(parents=True,exist_ok=True)
    workspace=a.application.parent/"studio_runs"
    shutil.copytree(a.history,workspace)
    proc=subprocess.Popen(["bash",str(a.application/"start_studio.sh"),"--port","0"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    try:
        url=proc.stdout.readline().strip();require(url.startswith("http://127.0.0.1:"),"实际启动脚本失败："+url)
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True,args=["--no-sandbox"]);page=b.new_page(viewport={"width":1440,"height":1050},device_scale_factor=1)
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)));page.goto(url)
            state=page.request.get(url+"/api/state").json();token=state["token"]
            expect(page.locator("#compare")).to_be_disabled();expect(page.locator("#run")).to_be_disabled()
            def post(path,obj,auth=token):
                return page.request.post(url+path,data=obj,headers={"X-Studio-Token":auth})
            require(post("/api/compare",{"lineage":"202","scene":"intersection_stress"}).status==400,"compare bypassed doctor")
            require(post("/api/doctor",{},"wrong").status==400,"unauthorized write")
            page.locator("#doctor").click()
            expect(page.locator("#ready")).to_contain_text("环境自检通过",timeout=180000)
            require(post("/api/compare",{"lineage":"202","scene":"sota_final"}).status==400,"reserved access")
            page.locator("#lineage").select_option("202");page.locator("#scene").select_option("intersection_stress")
            page.locator("#compare").click()
            expect(page.locator("#resultContext")).to_contain_text("四种算法对比",timeout=30000)
            expect(page.locator("#comparison")).to_be_visible(timeout=1200000)
            expect(page.locator("#compareTable tbody tr")).to_have_count(4)
            expect(page.locator("#compareSeeds tbody tr")).to_have_count(3)
            expect(page.locator("#compareScope")).to_contain_text("不是独立验证")
            expect(page.locator("#trajectorySeed option")).to_have_count(3)
            expect(page.locator("#trajectoryNote")).to_contain_text("来源：已归档 MetaDrive 轨迹",timeout=30000)
            seeds=page.locator("#trajectorySeed option").evaluate_all("(items)=>items.map(x=>x.value)")
            require(len(seeds)==3,"trajectory seed selector does not expose the three recorded seeds")
            for seed in seeds:
                page.locator("#trajectorySeed").select_option(seed)
                expect(page.locator("#trajectoryNote")).to_contain_text("Seed "+seed,timeout=30000)
            expect(page.locator(".trajectory-telemetry-item")).to_have_count(4)
            step_control=page.locator("#trajectoryStep")
            require(int(step_control.get_attribute("max"))>1,"trajectory step control has no recorded timeline")
            step_control.evaluate("(e)=>{e.value='2';e.dispatchEvent(new Event('input',{bubbles:true}));}")
            expect(page.locator("#trajectoryStepLabel")).to_have_text("Step 2")
            expect(page.locator(".trajectory-telemetry-item")).to_have_count(4)
            require(page.locator("#comparisonTrajectory").evaluate("(c)=>c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===2&&v<220)"),"same-seed trajectory overlay canvas is blank")
            state=page.request.get(url+"/api/state").json()
            r=next(r for r in state["history"] if r["kind"]=="compare")
            require(r["status"]=="complete","comparison not committed");i=r["id"];folder=workspace/i
            data=load_comparison(folder,request("202","intersection_stress"))
            require(data["total_episodes"]==12 and data["world_steps"]>0 and data["reserved_access"] is False,"comparison incomplete")
            report_html=(folder/"comparison.html").read_text(encoding="utf-8")
            require("世界坐标轨迹" in report_html and "失败事件位置" in report_html and "<svg" in report_html,
                    "downloadable HTML report is missing archived trajectory or failure-location analysis")
            require("可复现性与来源" in report_html and SOURCE_COMMIT in report_html and "组件权重 SHA-256" in report_html,
                    "downloadable HTML report is missing source commit or per-method checkpoint provenance")
            for method in METHODS:
                digest=next(iter(weights("202",method).values()))
                require(digest in report_html,"downloadable HTML report is missing method weight hash: "+method)
            for n in EXPORTS:
                link=page.locator(f'#downloads a[download="{n}"]');expect(link).to_have_count(1)
                response=page.request.get(url+"/download/"+i+"/"+n);require(response.ok and hashlib.sha256(response.body()).hexdigest()==sha(folder/n),"download mismatch: "+n)
            page.screenshot(path=str(a.output/"comparison_desktop.png"),full_page=True)
            page.set_viewport_size({"width":390,"height":844});page.wait_for_timeout(300)
            require(page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),"mobile overflow")
            page.screenshot(path=str(a.output/"comparison_mobile.png"),full_page=True)
            page.set_viewport_size({"width":1440,"height":1050})
            # Verify accepted historical geometry and failure navigation still works.
            page.locator('[data-page-target="history"]').click()
            page.locator("#history .history-row").filter(has_text="R1 202 · 高压力路口").get_by_role("button",name="查看记录").click()
            expect(page.locator("#sceneView")).to_be_visible(timeout=15000)
            expect(page.locator("#replaySeed option")).to_have_count(3)
            page.locator("#replaySeed").select_option("57057");page.locator("#failureJump").click()
            expect(page.locator("#replayEvent")).to_contain_text("驶离道路")
            historical_runs=[r for r in state["history"] if r["kind"]=="run" and r["status"]=="complete"]
            scene_run=next(r for r in historical_runs if r["scene"]=="intersection_stress" and r["lineage"]=="202")
            failed_export=check_replay_exports(page,workspace/scene_run["id"],57057)
            require(failed_export["failure_step"] and failed_export["scene_geometry"],"archived failure export coverage")
            page.locator('[data-page-target="history"]').click()
            page.locator("#history .history-row").filter(has_text="R1 101 · 弯道跟踪").get_by_role("button",name="查看记录").click()
            expect(page.locator("#sceneNote")).to_contain_text("无道路/邻车几何",timeout=15000)
            expect(page.locator("#comparison")).to_be_hidden()
            legacy_run=next(r for r in historical_runs if r["scene"]=="curve_tracking" and r["lineage"]=="101")
            successful_export=check_replay_exports(page,workspace/legacy_run["id"],57002)
            require(successful_export["success"] and not successful_export["scene_geometry"],"legacy successful export coverage")
            page.locator('[data-page-target="history"]').click()
            page.locator("#history .history-row").filter(has_text="算法对比 202").get_by_role("button",name="查看记录").click()
            expect(page.locator("#comparison")).to_be_visible()
            expect(page.locator("#experimentProvenance")).to_be_visible()
            provenance=page.locator("#provenanceFields").inner_text()
            require("冻结源码提交" in provenance and "冻结源码树" in provenance and "模型组件 SHA-256" in provenance,"comparison detail provenance panel incomplete")
            require("202" in provenance and "intersection_stress" in provenance and "57056" in provenance,"comparison detail is missing lineage, scene, or actual seed provenance")
            for method in METHODS:
                require(METHODS[method] in provenance,"comparison detail missing method provenance: "+method)
            require(not errors,"JavaScript errors: "+str(errors));b.close()
        for n in EXPORTS:shutil.copyfile(folder/n,a.output/n)
        write(a.output/"P3_ACCEPTANCE.json",{"schema":"r1_studio_product_r1_acceptance_v1","source_commit":SOURCE_COMMIT,
             "comparison_id":i,"comparison":data,"installed_package_entrypoint":True,"linux_install_and_launch":True,
             "real_doctor":True,"four_actual_methods":True,"all_download_hashes_verified":True,"old_and_new_history":True,
             "failure_jump":True,"desktop_mobile_browser":True,"javascript_errors":errors,
             "episode_jsonl_exports":[successful_export,failed_export],
             "training":False,"reserved_access":False,"native_windows_real_simulation":False,"human_user_trial":False,
             "scope":"Automated Ubuntu installed-package integration, not user-machine validation"})
        print(json.dumps({"episodes":data["total_episodes"],"world_steps":data["world_steps"],"arms":rows_for_table(data)},ensure_ascii=False,indent=2))
    finally:
        proc.terminate()
        try:proc.wait(timeout=10)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=="__main__":main()
