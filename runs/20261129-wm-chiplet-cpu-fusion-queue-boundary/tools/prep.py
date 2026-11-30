from ctx import *
def stage(phase,label,*args):
    cmd(["taskset","-c","27,28","/usr/bin/python3","-B",R/"record.py",phase,label,"/usr/bin/python3","-B",*args],cwd=R)
if __name__=="__main__":
    cap=read(P2/"139/identity.json")
    assert cap["pass"]["bitwise_rollout_match"] and len(read(P2/"139/cases.json"))==44
    for label,script,args in [("dev_lineage","dev_inputs.py",[]),("build_common","build_guest.py",["common"]),("build_dev","build_guest.py",[106]),("build_test","build_guest.py",[139]),("calibration","batch.py",["cal"])]:
        stage("P4",label,R/"tools"/script,*args)

