"""Single new real multiply; vary only the startup stack placement and the two SQ capacities."""
import gzip
import re
import struct
from concurrent.futures import ThreadPoolExecutor
from ctx import *
from layout import sym

def make():
    d=RAW/"entry";d.mkdir()
    case=next(c for c in read(P2/"137/cases.json") if c["family"]=="mul_small")
    assert case["rows"]==12
    parent=OLD/"raw/P4/test_mul_a"
    template=parent/"guests/test_mul_a";image=bytearray(template.read_bytes())
    symbols=sym(template.with_suffix(".symbols"))
    off=struct.unpack_from("<Q",image,32)[0];width,count=struct.unpack_from("<HH",image,54)
    loads=[struct.unpack_from("<II6Q",image,off+i*width) for i in range(count)]
    ranges=[]
    for label,z in zip(("left_operand","right_operand"),case["files"][:2]):
        data=(P2/"137"/z["name"]).read_bytes();va=symbols[label]
        assert hashlib.sha256(data).hexdigest()==z["sha256"]
        seg,= [h for h in loads if h[0]==1 and h[1]==4 and h[3]<=va and va+len(data)<=h[3]+h[5]]
        pos=seg[2]+va-seg[3];image[pos:pos+len(data)]=data;ranges.append([pos,len(data)])
    exe=d/"walker_entry";exe.write_bytes(image);exe.chmod(0o755)
    expected=(P2/"137"/case["files"][2]["name"]).read_bytes()
    data=cmd([exe],capture_output=True).stdout;assert data==expected and len(data)==12*101*4
    (d/"oracle.bin").write_bytes(data)
    save(d/"parity.json",{"case":case["id"],"new_seed":137,"rows":12,"elf":sha(exe),
        "old_elf":sha(template),"modified_readonly_operand_byte_ranges":ranges,"target_output":sha(d/"oracle.bin"),
        "text_unchanged":all(image[t[2]:t[2]+t[5]]==template.read_bytes()[t[2]:t[2]+t[5]] for t in loads if t[0]==1 and t[1]&1)})
    return d,parent
def extract(d,pcs):
    m=next(json.loads(s) for s in (d/"stdout.log").read_text().splitlines() if s.startswith('{"profile"'))
    lo,hi,period=m["start_ps"],m["end_ps"],m["clock_period_ps"]
    logs=list(struct.iter_unpack("<QQQQIHBB",gzip.decompress((d/"stores.gz").read_bytes())))
    committed={r[1]:r[2] for r in logs if r[-1]==ord("C")}
    accepted={r[3]:r for r in logs if r[-1] in (ord("H"),ord("M")) and lo<=r[0]<hi}
    entries=[]
    for tick,seq,addr,key,sz,occ,aux,k in logs:
        if k!=ord("A") or key not in accepted or committed.get(seq) not in pcs:continue
        st,_,va,_,width,_,_,op=accepted[key]
        assert va==addr and width==sz==8
        entries.append({"pc":hex(committed[seq]),"line":addr//64,"offset":addr%4096,"access":chr(op),
            "accept_cycle":(st-lo)//period,"service_cycles":(tick-st)//period})
    assert [int(e["pc"],16) for e in entries]==pcs
    return {"cycles":m["cycles"],"entries":entries,"share_line":entries[0]["line"]==entries[1]["line"]}
def main():
    seal=read(OUT/"FORECAST_SEAL.json");verify(seal["pins"]); d,parent=make()
    plan=seal["diagnostics"];stage=RAW/"diagnostic_launches.jsonl"
    assert not stage.exists() and len(plan)*2<=LOCK["budget"]["extra_diagnostic_o3_starts_max"]
    exe=d/"walker_entry";oracle=d/"oracle.bin";pcs=[0x40105d,0x401108]
    dis=(parent/"disassembly.txt").read_text()
    assert all(re.search(r"^\s*"+format(pc,"x")+r":.*\bcall\b",dis,re.M) for pc in pcs)
    def run(i):
        name=list(plan)[i];rows={}
        for q in (4,32):
            f=d/f"{name}_sq{q}";f.mkdir()
            args=["taskset","-c",LOCK["budget"]["host_cpus"][i],GEM,"-d",f,R/"tools/entry_o3.py",CONF/"ARCH.json",
                f"sq{q}",exe,oracle,RUNS/"20261128-wm-chiplet-p4-concorde-figure11/tools/commit_timing.so",JOINT/"runtime/work/sq_probe.so",1500000,plan[name]["argv"]]
            with stage.open("a") as s:s.write(json.dumps({"placement":name,"q":q,"argv":list(map(str,args))})+"\n")
            with (f/"stdout.log").open("xb") as out:cmd(args,stdout=out,stderr=subprocess.STDOUT)
            rows[str(q)]=extract(f,pcs)
        return name,rows
    with ThreadPoolExecutor(2) as ex:ref=dict(ex.map(run,range(2)))
    for n,rows in ref.items():
        for q,v in rows.items():
            s=plan[n]["stack"]
            v["layout_matches"]=v["share_line"]==s["shared_line"] and all(
                x["offset"]==s[k]%4096 for x,k in zip(v["entries"],("first","second")))
            v["miss_matches"]=(v["entries"][1]["access"]=="M")==s["second_miss"]
            v["sealed_predictions"]=plan[n]["forecast"][q]
    save(OUT/"ENTRY_REFERENCE.json",ref)
    print(json.dumps(ref))
if __name__=="__main__":
    main()
    # This is a separate, post-score root-cause branch on the unchanged first ROI.
    # Preserve the primary ablation evidence even if the supplemental probe cannot run.
    try:
        cmd([sys.executable,"-B",R/"record.py","P4","capacity_diagnosis",sys.executable,"-B",R/"tools/capacity_diagnosis.py"])
    except subprocess.CalledProcessError as exc:
        save(OUT/"SHORT_LN_DIAGNOSIS_BLOCKED.json",{"exit":exc.returncode,"log":"raw/P4/capacity_diagnosis.log"})
    try:
        cmd([sys.executable,"-B",R/"record.py","P4","stream_diagnosis",sys.executable,"-B",R/"tools/stream_diagnosis.py"])
    except subprocess.CalledProcessError as exc:
        save(OUT/"FULL_LN_DIAGNOSIS_BLOCKED.json",{"exit":exc.returncode,"log":"raw/P4/stream_diagnosis.log"})
