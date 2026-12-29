"""Local-only browser workbench. One bounded job at a time."""
import argparse
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json,os,re,secrets,signal,subprocess,sys,threading,time,urllib.parse,webbrowser
from pathlib import Path
from contract import *
from replay import build_replay
from scene_record import load_scene,SCENE_MARKER
from comparison import EXPORTS,MARKER as COMPARE_MARKER,load_comparison,check_comparison_models,trajectory_overlay
from live import read_live
import drive_api
def now():return datetime.now(timezone.utc).isoformat()
ID=re.compile(r"^[0-9a-f]{24}$")
TERMINAL={"complete","failed","cancelled"}
class Studio:
    def __init__(self,engine,models,workspace):
        self.engine=Path(engine).resolve();self.models=Path(models).resolve();self.workspace=Path(workspace).resolve()
        require(self.workspace not in (self.engine,self.models) and self.engine not in self.workspace.parents
                and self.models not in self.workspace.parents,"结果目录必须独立于源码和模型。")
        self.workspace.mkdir(parents=True,exist_ok=True);self.lock=threading.RLock()
        self.active=None;self.proc=None;self.doctor=None;self.token=secrets.token_urlsafe(32)
        for f in self.workspace.glob("*/receipt.json"):
            if not ID.fullmatch(f.parent.name) or f.parent.is_symlink():continue
            try:
                r=read(f)
                if r["status"] not in TERMINAL:
                    r.update(status="failed",error="工作台上次退出，任务未验收。",ended=now());write(f,r)
            except (OSError,ValueError,KeyError):pass
    def precheck(self):return {"source":check_source(self.engine),"models":check_models(self.models)}
    def folder(self,i):
        require(isinstance(i,str) and ID.fullmatch(i),"无效运行编号")
        p=self.workspace/i;require(p.is_dir() and not p.is_symlink(),"运行记录不存在");return p
    def records(self):
        out=[]
        for p in sorted(self.workspace.glob("*/receipt.json"),key=lambda p:p.stat().st_mtime,reverse=True):
            if ID.fullmatch(p.parent.name) and not p.parent.is_symlink():
                try:out.append({k:read(p).get(k) for k in ("id","kind","status","lineage","scene","started","ended","error")})
                except (OSError,ValueError):continue
        return out[:100]
    def start(self,kind,lineage=None,scene=None,custom_parameters=None):
        with self.lock:
            require(kind in ("doctor","run","compare","custom-run","drive"),"无效任务。");require(self.active is None,"已有任务正在运行。")
            req=None
            if kind=="drive":
                req=drive_api.validate(custom_parameters)
                lineage,scene="R2.3-"+req.get("planner","P"),req["scene"]
            else:self.precheck()
            if kind in ("run","compare","custom-run"):
                require(self.doctor is not None,"请先完成本次环境自检。")
                req=custom_request(lineage,scene,**custom_parameters) if kind=="custom-run" else request(lineage,scene)
                if kind=="compare":check_comparison_models(self.models)
            elif kind=="doctor":self.doctor=None
            i=secrets.token_hex(12);folder=self.workspace/i;folder.mkdir()
            if req:write(folder/"request.json",req)
            r={"id":i,"kind":kind,"status":"running","started":now(),"lineage":lineage,"scene":scene,"scene_capture":kind in ("run","custom-run")}
            write(folder/"receipt.json",r)
            cmd=[sys.executable,str(ROOT/("compare_runner.py" if kind=="compare" else "worker.py")),"--kind",kind,"--engine",str(self.engine),"--models",str(self.models),"--output",str(folder)]
            if kind=="drive":
                cmd=[sys.executable, str(ROOT/"driving"/"runner.py"),"--output",str(folder)]
            try:
                with (folder/"worker.log").open("wb") as log:
                    self.proc=subprocess.Popen(cmd,cwd=ROOT if kind=="drive" else self.engine,stdout=log,stderr=subprocess.STDOUT,
                         env={**os.environ,"PYTHONUNBUFFERED":"1","PYTHONUTF8":"1","OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"},
                         start_new_session=(os.name=="posix"),creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=="nt" else 0)
            except Exception as e:
                r.update(status="failed",error=str(e),ended=now());write(folder/"receipt.json",r);raise
            self.active=i;threading.Thread(target=self.monitor,args=(i,req,self.proc),daemon=True).start()
            return {"id":i,"status":"running"}
    def terminate(self,p):
        if p.poll() is not None:return
        try:
            if os.name=="posix":os.killpg(p.pid,signal.SIGTERM)
            else:subprocess.run(["taskkill","/PID",str(p.pid),"/T","/F"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False,timeout=10)
            p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            if os.name=="posix":os.killpg(p.pid,signal.SIGKILL)
            else:p.kill()
            p.wait(timeout=3)
        except ProcessLookupError:pass
    def monitor(self,i,req,p):
        f=self.folder(i);kind=read(f/"receipt.json")["kind"];deadline=time.monotonic()+(180 if req is None else 3600 if kind=="drive" else 1200 if kind=="compare" else 900)
        marker=f/("doctor.json" if req is None else "finished.json" if kind=="drive" else COMPARE_MARKER if kind=="compare" else SCENE_MARKER)
        while True:
            with self.lock:
                if self.active!=i:return
                r=read(f/"receipt.json")
                try:
                    if marker.exists() and (kind!="drive" or p.poll()==0):
                        if req is None:
                            d=read(marker)
                            require(d["status"]=="passed" and d["real_steps"]==1 and d["backend"]=="metadrive"
                                    and d["model_hashes"]==ANCHORS and d["source"]=={"commit":SOURCE_COMMIT,"tree":SOURCE_TREE}
                                    and d["reserved_access"] is False,"环境自检回执无效。")
                            result=d
                        elif kind=="drive":result=drive_api.finish(f,req)
                        elif kind=="compare":result=load_comparison(f,req)
                        else:
                            result=verify_any_report(f,req)
                            _,r["scene_summary"]=load_scene(f,req)
                        self.terminate(p);r.update(status="complete",result=result,ended=now())
                        if req is None:self.doctor=i
                    elif p.poll() is not None:raise Blocked(f"进程退出（{p.returncode}），请查看日志。")
                    elif time.monotonic()>=deadline:raise Blocked("仿真超时，请查看日志。")
                    else:r=None
                except Exception as e:
                    self.terminate(p);r=read(f/"receipt.json");r.update(status="failed",error=str(e),ended=now())
                if r is not None:
                    write(f/"receipt.json",r);self.active=None;self.proc=None;return
            time.sleep(.25)
    def stop(self):
        with self.lock:
            require(self.active is not None,"没有正在运行的任务。")
            f=self.folder(self.active);self.terminate(self.proc)
            r=read(f/"receipt.json");r.update(status="cancelled",ended=now(),error="用户停止；不作为完整结果。")
            write(f/"receipt.json",r);self.active=None;self.proc=None;return {"status":"cancelled"}
    def detail(self,i):
        with self.lock:
            f=self.folder(i);r=read(f/"receipt.json");p=f/"worker.log";tail=""
            if p.is_file():
                with p.open("rb") as log:
                    log.seek(max(0,p.stat().st_size-8000));tail=log.read().decode("utf-8","replace")
            r["log_tail"]=tail
            if (f/"request.json").is_file():
                r["request"]=read(f/"request.json")
            r["downloads"]=[n for n in (*FILES,*EXPORTS,COMPARE_MARKER,"drive.json") if (f/n).is_file() and (r["status"]=="complete" or n in ("receipt.json","worker.log","request.json"))]
            return r

def serve(app,port,open_browser):
    class Handler(BaseHTTPRequestHandler):
        def send_bytes(self,body,ctype,status=200,filename=None):
            self.send_response(status);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer");self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            if filename:self.send_header("Content-Disposition",f'attachment; filename="{filename}"')
            self.end_headers();self.wfile.write(body)
        def json(self,obj,status=200):self.send_bytes(json.dumps(obj,ensure_ascii=False,allow_nan=False).encode(),"application/json; charset=utf-8",status)
        def host_ok(self):return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}")
        def do_GET(self):
            try:
                require(self.host_ok(),"仅允许本地访问。");p=urllib.parse.urlsplit(self.path).path
                assets={"/":("drive.html","text/html"),"/drive.js":("drive.js","text/javascript"),"/drive.css":("drive.css","text/css"),"/classic":("index.html","text/html"),"/index.html":("index.html","text/html"),"/app.js":("app.js","text/javascript"),"/style.css":("style.css","text/css"),"/road.js":("road.js","text/javascript"),"/replay.js":("replay.js","text/javascript"),"/live.js":("live.js","text/javascript")}
                assets.update({
                    "/learn": ("learn.html", "text/html"),
                    "/learn.css": ("learn.css", "text/css"),
                    "/learn.js": ("learn.js", "text/javascript"),
                    "/learn-data.js": ("learn-data.js", "text/javascript"),
                    "/learn-inquiry.js": ("learn-inquiry.js", "text/javascript"),
                    "/learn-inquiry.css": ("learn-inquiry.css", "text/css"),
                    "/learn-code.js": ("learn-code.js", "text/javascript"),
                    "/learn-code.css": ("learn-code.css", "text/css"),
                    "/learn-guide.js": ("learn-guide.js", "text/javascript"),
                })
                if p in assets:
                    n,t=assets[p];self.send_bytes((ROOT/"web"/n).read_bytes(),t+"; charset=utf-8");return
                if p=="/api/state":
                    with app.lock:self.json({"token":app.token,"active":app.active,"doctor":app.doctor,"profiles":PROFILES,
                         "lineages":list(ANCHORS),"history":app.records(),"engine":str(app.engine),"models":str(app.models)})
                    return
                m=re.fullmatch(r"/api/drive/([0-9a-f]{24})",p)
                if m:
                    after=int(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("after",["-1"])[0])
                    self.json(drive_api.snapshot(app.folder(m[1]),after));return
                m=re.fullmatch(r"/api/live/([0-9a-f]{24})",p)
                if m:
                    with app.lock:
                        folder=app.folder(m[1]);receipt=read(folder/"receipt.json")
                        require(receipt.get("kind") in ("run","custom-run"),"仅支持单次仿真实时状态。")
                        include_map=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("map",["0"])[0]=="1"
                        self.json(read_live(folder,m[1],receipt.get("status"),include_map=include_map))
                    return
                m=re.fullmatch(r"/api/compare/([0-9a-f]{24})/trajectory",p)
                if m:
                    with app.lock:
                        folder=app.folder(m[1]);receipt=read(folder/"receipt.json")
                        require(receipt.get("kind")=="compare" and receipt.get("status")=="complete","算法比较尚未完成。")
                        query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                        require(set(query)=={"seed"} and len(query["seed"])==1 and query["seed"][0].isdigit(),"需要有效 seed。")
                        self.json(trajectory_overlay(folder,int(query["seed"][0])))
                    return
                m=re.fullmatch(r"/api/replay/([0-9a-f]{24})",p)
                if m:
                    with app.lock:
                        self.json(build_replay(app.folder(m[1])))
                    return
                m=re.fullmatch(r"/api/run/([0-9a-f]{24})",p)
                if m:self.json(app.detail(m[1]));return
                m=re.fullmatch(r"/download/([0-9a-f]{24})/([a-z_.]+)",p)
                if m:
                    i,n=m.groups();require(n in app.detail(i)["downloads"],"文件未授权或未完成。")
                    path=app.folder(i)/n;require(path.is_file() and not path.is_symlink(),"结果文件无效。")
                    self.send_bytes(path.read_bytes(),"application/octet-stream",filename=n);return
                self.json({"error":"路径不存在"},404)
            except (ValueError,OSError,KeyError) as e:self.json({"error":str(e)},400)
        def do_POST(self):
            try:
                require(self.host_ok() and secrets.compare_digest(self.headers.get("X-Studio-Token",""),app.token),"请求未授权。")
                origin=self.headers.get("Origin")
                require(origin is None or origin==f"http://{self.headers['Host']}","跨站请求被拒绝。")
                n=int(self.headers.get("Content-Length","0"));require(0<=n<=4096,"请求过大。")
                require(self.headers.get("Content-Type","").split(";")[0]=="application/json","需要 JSON 请求。")
                d=json.loads(self.rfile.read(n) or b"{}");require(isinstance(d,dict),"需要对象。")
                if self.path=="/api/drive":self.json(app.start("drive",custom_parameters=d));return
                if self.path=="/api/doctor" and not d:self.json(app.start("doctor"));return
                if self.path=="/api/run" and set(d)=={"lineage","scene"}:self.json(app.start("run",d["lineage"],d["scene"]));return
                if self.path=="/api/run-custom" and set(d)=={"lineage","scene","traffic_density","target_speed","max_steps","seed_start","episode_count"}:
                    params={k:d[k] for k in ("traffic_density","target_speed","max_steps","seed_start","episode_count")}
                    self.json(app.start("custom-run",d["lineage"],d["scene"],custom_parameters=params));return
                if self.path=="/api/compare" and set(d)=={"lineage","scene"}:self.json(app.start("compare",d["lineage"],d["scene"]));return
                if self.path=="/api/stop" and not d:self.json(app.stop());return
                self.json({"error":"无效请求"},400)
            except (OSError,ValueError,KeyError,TypeError) as e:self.json({"error":str(e)},400)
        def log_message(self,*args):pass
    httpd=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    url=f"http://127.0.0.1:{httpd.server_port}";print(url,flush=True)
    if open_browser:webbrowser.open(url)
    try:httpd.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        if app.active is not None:app.stop()
        httpd.server_close()
def main():
    p=argparse.ArgumentParser(description="AutoDrive Studio R2.3-P / Q / R 仿真工作台")
    p.add_argument("--engine",type=Path,default=ROOT.parent/"r1_engine");p.add_argument("--models",type=Path,default=ROOT/"models")
    p.add_argument("--workspace",type=Path,default=ROOT.parent/"studio_runs")
    p.add_argument("--port",type=int,default=8765);p.add_argument("--no-browser",action="store_true")
    a=p.parse_args();serve(Studio(a.engine,a.models,a.workspace),a.port,not a.no_browser)
if __name__=="__main__":main()
