"""Predeclare the new Walker input while retaining the exact A/B architecture/mapping."""
import sys
from base import *
sys.path.insert(0,str(P3/"model_snapshot"))
from mapping import digest

def main():
    lock=read(LOCK)["window"]
    scenario=read(P3/"configs/TD_SCENARIO.json")
    scenario.update(seed=lock["seed"],scene_id=f'walker-walk-{lock["seed"]}',steps=lock["steps"],split="test")
    captures=read(P3/"configs/BUDGET_LOCK.json")
    captures["P2"].update(scene_id=scenario["scene_id"],
        window_steps={"first":0,"past_last":lock["steps"]},passes_per_launch=3)
    captures["P2"].pop("launch_timeout_s",None)
    write(CONF/"TD_SCENARIO.json",scenario)
    write(CONF/"BUDGET_LOCK.json",captures)
    for label in lock["candidates"]:
        old=read(P3/f"configs/effective_{label}.json")
        old["effective"]["scenario"]=scenario
        old["effective_config_hash"]=digest(old["effective"])
        assert old["hardware_hash"]==digest(old["effective"]["hardware"])
        write(CONF/f"effective_{label}.json",old)
    write(CONF/"NEW_WINDOW_INPUT_SEAL.json",{"input_pins":pins([
       CONF/"TD_SCENARIO.json",CONF/"effective_A.json",CONF/"effective_B.json",CONF/"BUDGET_LOCK.json",
       RUN/"tools/capture_reference.py",RUN/"tools/launch_reference.sh"]),
       "predeclared":True,"target_timing_used":False})
    print("Sealed independent Walker seed",scenario["seed"],scenario["steps"])
if __name__=="__main__":
    main()
