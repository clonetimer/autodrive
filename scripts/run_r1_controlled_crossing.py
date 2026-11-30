"""Exercise real MetaDrive ScenarioEnv on synthetic crossing fixtures; diagnostic only."""
from __future__ import annotations
import argparse,json,os,pickle,subprocess,sys,time
from dataclasses import replace
from pathlib import Path
import _bootstrap
import numpy as np
import torch
from r1_controlled_crossing_contract import *
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS
from evaluate_r1_gpl_v43_dev import load_agent,_terminate
from r1_progress_conflict_label_contract import capture_geometry
from r1_progress_intervention_contract import actual_clearance
from src.agents.trainer import load_checkpoint
from src.multi_agent.marl_env import make_parallel_env
from src.utils.logger import save_json,sha256
from src.datasets.scenarionet_inspect import describe_scenario,scenario_index_count

def read(p):return json.loads(Path(p).read_text())

def worker(a):
    from metadrive.scenario.scenario_description import ScenarioDescription
    torch.set_num_threads(1)
    paths=tuple(a.inputs/"models"/n for n in ("base.pt","curve.pt","longitudinal.pt"))
    require(tuple(sha256(p) for p in paths)==FROZEN_ANCHORS[a.lineage],"frozen anchor mismatch")
    dataset=a.output/"fixture";dataset.mkdir(parents=True)
    data=fixture(a.profile)
    ScenarioDescription.sanity_check(data,check_self_type=True,valid_check=True)
    description=describe_scenario(data)
    path=dataset/"sd_r1_fixture.pkl";path.write_bytes(pickle.dumps(data,protocol=4))
    require(scenario_index_count(dataset)==1,"fixture index mismatch")
    agent,_=load_agent(a.lineage,"v42",*paths)
    _,cfg,_=load_checkpoint(paths[0])
    ec=replace(cfg.env,dataset=str(dataset.resolve()),backend="metadrive",observation="state",
               num_agents=1,max_steps=HORIZON,target_speed=8.5,safety_supervisor=False,route_assist=False)
    require(ec.state_schema_version==4 and ec.neighbors==6 and ec.dt==DT,"wrong original policy schema")
    env=make_parallel_env(ec);frames=[]
    try:
        obs,_=env.reset(seed=0);agent.reset()
        require(env.env.config["reactive_traffic"] is False,"background must be replay")
        initial=capture_geometry(env._last_snapshots["agent0"],0,1)
        metadata=env.env.engine.data_manager.current_scenario["metadata"]
        print(json.dumps({"initial_ego":initial["ego"],"traffic":initial["traffic"],
                          "source_origin_in_runtime_xy":np.asarray(metadata.get("old_origin_in_current_coordinate")).tolist()}),flush=True)
        coordinates=coordinate_receipt(metadata)
        receipt=initial_check(initial,a.profile)
        state=np.asarray(obs["agent0"],np.float32).tolist()
        require(len(state)==62,"wrong observation")
        for _ in range(3):agent.predict(obs["agent0"])
        agent.reset()
        for k in range(HORIZON):
            if not env.agents:break
            frozen=agent.predict(obs["agent0"])
            applied=action_for(frozen,a.arm,k)
            obs,_,term,trunc,infos=env.step({"agent0":applied.copy()});info=infos["agent0"]
            require(np.array_equal(info["applied_action"],applied) and not info["safety_intervention"]
                    and not info["route_assist_intervention"],"unexpected runtime action modification")
            g=capture_geometry(env._last_snapshots["agent0"],0,k+2)
            try:
                traffic_receipt=scene_receipt(g,a.profile,k+1)
            except ValueError:
                print(json.dumps({"offset":k+1,"actual_geometry":g}),flush=True)
                raise
            frames.append(dict(offset=k,frozen_action=np.asarray(frozen).tolist(),applied_action=applied.tolist(),
                collision=bool(info["collision"]),offroad=bool(info["out_of_road"]),success=bool(info["success"]),
                terminated=bool(term["agent0"]),truncated=bool(trunc["agent0"]),progress_m=float(info["progress_m"]),
                speed=float(info["speed"]),geometry=g,clearance_m=actual_clearance(g),traffic_receipt=traffic_receipt))
            if info["collision"] or info["out_of_road"] or term["agent0"] or trunc["agent0"]:break
        result=dict(schema="r1_controlled_crossing_branch_v1",lineage=a.lineage,profile=a.profile,arm=a.arm,
                    fixture_sha256=sha256(path),fixture_description=description,
                    input_sha256=sha256(a.inputs/"input_receipt.json"),frozen_hashes=list(FROZEN_ANCHORS[a.lineage]),
                    initial_geometry=initial,initial_state=state,initial_receipt=receipt,coordinate_receipt=coordinates,frames=frames,
                    metrics=metrics(frames,initial),synthetic_training_only=True,real_metadrive=True,
                    background_reactive=False,teacher_queries=0,training_performed=False,
                    labels_approved=False,development_states_used=False,validation_accessed=False,
                    release_accessed=False,final_accessed=False)
        save_json(result,a.output/"branch.json")
        save_json(dict(status="complete",sha256=sha256(a.output/"branch.json")),a.output/"complete.json")
    finally:env.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage",type=int,choices=LINEAGES,required=True)
    p.add_argument("--inputs",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--profile",choices=PROFILES);p.add_argument("--arm",choices=ARMS)
    a=p.parse_args()
    if a.arm:
        require(a.profile is not None,"profile required")
        worker(a);sys.stdout.flush();sys.stderr.flush();os._exit(0)
    require(not a.output.exists() or not any(a.output.iterdir()),"choose empty output")
    a.output.mkdir(parents=True,exist_ok=True)
    for profile in PROFILES:
        for arm in ARMS:
            folder=a.output/profile/arm;folder.mkdir(parents=True)
            cmd=[sys.executable,str(Path(__file__).resolve()),"--lineage",str(a.lineage),"--inputs",str(a.inputs.resolve()),
                 "--output",str(folder.resolve()),"--profile",profile,"--arm",arm]
            with (folder/"worker.log").open("w") as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                deadline=time.monotonic()+240
                try:
                    while time.monotonic()<deadline and proc.poll() is None and not (folder/"complete.json").is_file():time.sleep(.25)
                finally:
                    if proc.poll() is None:_terminate(proc,grace=.5)
            require((folder/"complete.json").is_file(),f"fixture branch incomplete: {profile}/{arm}")
            r=read(folder/"complete.json")
            require(r["status"]=="complete" and r["sha256"]==sha256(folder/"branch.json"),"wrong branch commit")

if __name__=="__main__":main()
