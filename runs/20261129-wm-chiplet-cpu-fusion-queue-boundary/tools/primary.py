from prep import *
if __name__=="__main__":
    assert (OUT/"cal_wall.json").is_file()
    for label,script,args in [("anchors","compare_anchor.py",[]),("cold","cold.py",[]),("build_memory","layout.py",["build"]),("reuse","sweep.py",["reuse"]),("seal","prediction.py",[]),("entry_control","entry_control.py",[]),("direct","batch.py",["direct"])]:
        stage("P4",label,R/"tools"/script,*args)

