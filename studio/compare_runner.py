"""Fresh child per comparison arm, bounded and no automatic retry."""
import argparse,subprocess,sys,time
from pathlib import Path
from comparison import *
def main():
    p=argparse.ArgumentParser();p.add_argument("--kind",choices=("compare",),required=True)
    for k in ("engine","models","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();check_source(a.engine);check_models(a.models);check_comparison_models(a.models)
    req=read(a.output/"request.json");require(req==request(req["lineage"],req["scene"]),"无效请求")
    for method in METHODS:
        folder=a.output/method;folder.mkdir();write(folder/"request.json",req)
        print("开始算法："+METHODS[method],flush=True)
        cmd=[sys.executable,str(ROOT/"worker.py"),"--kind","compare-arm","--method",method,"--engine",str(a.engine.resolve()),
             "--models",str(a.models.resolve()),"--output",str(folder.resolve())]
        with (folder/"worker.log").open("wb") as log:
            proc=subprocess.Popen(cmd,cwd=a.engine,stdout=log,stderr=subprocess.STDOUT)
            try:
                deadline=time.monotonic()+260
                while not (folder/"evaluation.complete.json").exists():
                    if proc.poll() is not None:raise Blocked(method+" 仿真进程失败；见 "+str(folder/"worker.log"))
                    if time.monotonic()>=deadline:raise Blocked(method+" 仿真超时")
                    time.sleep(.2)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)
        item=arm(folder,req,method);print(METHODS[method]+" 完成："+str(item["summary"]),flush=True)
    d=result(a.output,req);exports(a.output,d)
    write(a.output/MARKER,{"status":"complete","request_sha256":sha(a.output/"request.json"),
                          "exports":{n:sha(a.output/n) for n in EXPORTS}})
    print("四种算法完整比较已提交。",flush=True)
if __name__=="__main__":main()
