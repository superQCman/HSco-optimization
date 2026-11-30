import gzip,re
from ctx import *

def sym(file):
    return {x[2]:int(x[0],16) for l in file.read_text().splitlines() if len(x:=l.split())==3}
def align16(z): return (z+15)//16*16
def rsp(path):
    # x86-64 gem5 argsInit: 17 ELF AT_* plus SYSINFO_EHDR and AT_NULL.
    # Empty envp; argv = [canonical,"gem5"]. 16 random bytes and x86_64\0.
    return 0x7ffffffff000-align16(8+2*(len(path.encode())+1)+5)-align16(19*16+8+24+8+23)
def stack(path,suite):
    sp=rsp(path)
    # Offsets from _start, warm prepare/evaluate, run_roi push r12 and run_guest call.
    if suite: warm=[-8,-16,-24,-40,-48,-56,-64,-72]; w1,w2=-56,-72
    else: warm=[-8,-24,-16];w1,w2=-24,-40
    initial={(sp+x)//64 for x in warm}
    first,second=sp+w1,sp+w2
    return {"rsp":sp,"first":first,"second":second,"shared_line":first//64==second//64,
            "second_miss":second//64 not in (initial|{first//64})}

def make_pattern():
    p=OLD/"raw/P4/cal_ln"
    s=sym(p/"guests/cal_ln.symbols")
    with gzip.open(OLD/"derived/cal_ln/cal_ln_functional.json.gz","rt") as f:t=json.load(f)["instructions"]
    start=next(i for i,v in enumerate(t) if v["pc"]==s["layernorm_row"])
    last=next(i for i,v in enumerate(t[start:],start) if s["layernorm_row"]<=v["pc"]<s["native_main"] and v["opcode"].startswith("RET"))
    x,g,b,y=[s[k] for k in ("input_rows","gamma","beta","region_output")]
    stack0=t[start+1]["mem"]["address"]
    guard=next(v for k,v in s.items() if k.startswith("_ZGV"))
    found=[]
    for z in t[start:last+1]:
        m=z["mem"]
        if not m:continue
        addr=m["address"]
        if addr>=1<<36:k,off=6,addr-stack0
        elif x<=addr<x+2048:k,off=0,addr-x
        elif g<=addr<g+2048:k,off=1,addr-g
        elif b<=addr<b+2048:k,off=2,addr-b
        elif y<=addr<y+2048:k,off=3,addr-y
        elif addr==y+4096:k,off=4,0
        elif addr==y+4104:k,off=5,0
        elif guard<=addr<guard+520:k,off=7,addr-guard
        else:k,off=8,addr%4096
        store=int(m["access"]=="store")
        found.append((1,k,off,store))
        if m.get("writes_back"):found.append((1,k,off,1))
    assert {k for _,k,_,_ in found}==set(range(9))
    for col in range(101):
        found.extend(((0,1,col*4,0),(0,0,col*4,0),(0,3,col*4,1)))
    with (TMP/"row.pattern").open("x") as f:
        for item in found:f.write("%d %d %d %d\n"%item)
    save(OUT/"pattern.json",{"layernorm_row_macros":last-start+1,"operand_accesses":len(found),
         "snapshot_source":str(p.relative_to(ROOT)),"data_geometry":"Ordered source row data accesses. Wrapper stack handled separately; low-page lower-cache coloring and static literal page are modeled layout."})

def layout(seed,mode,cases=None):
    # input and output symbols are from the actual target ELF, layout not reference timestamps.
    s=sym(RAW/f"suite{seed}/symbols")
    cases=read(P2/str(seed)/"cases.json") if cases is None else cases
    guard=next(v for k,v in s.items() if k.startswith("_ZGV"))
    canon="/walker/cpu/walker"; info=stack(canon,True)
    layout=TMP/f"layout_{mode}_{seed}.txt"
    with layout.open("w") as f:
        for c in cases:
            n=c["rows"];ln=c["family"].startswith("ln");x,w=[s[f"v_{c['id']}_{i}"] for i in (0,1)]
            b=s[f"v_{c['id']}_2"] if ln else 0;y=s["region_output"]
            # evaluate saves four regs and calls layernorm_row. First push below that return address.
            bases=[x,w,b,y,y+4*512*n,y+4*(512+1)*n,info["rsp"]-136,guard,0x400000]
            f.write(" ".join(map(str,[c["id"],int(ln),n,*bases]))+"\n")
    t=time.perf_counter(); z=cmd([TMP/"memory",TMP/"row.pattern",layout],text=True,capture_output=True)
    counts={row[0]:list(map(int,row[1:])) for row in map(str.split,z.stdout.splitlines())}
    assert len(counts)==len(cases) and all(len(v)==8 for v in counts.values())
    return {"cases":counts,"stack":info,"replay_s":time.perf_counter()-t}
if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="build":
        cmd(["g++","-std=c++17","-O3",R/"tools/memory.cpp","-o",TMP/"memory"]);make_pattern()
    else:
        reps=1 if mode=="reuse" else len(LOCK["sq"])
        for seed in (LOCK["development_seed"],LOCK["holdout_seed"]):
            prev=None
            for n in range(reps):
                res=layout(seed,mode)
                if prev is not None:assert prev["cases"]==res["cases"]
                prev=res
            save(OUT/f"layout_{mode}_{seed}.json",{**prev,"replays":reps})
