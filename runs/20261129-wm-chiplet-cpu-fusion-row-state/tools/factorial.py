"""Controlled store-queue × row-count test on an unchanged, genuine 24-row input."""
import array
import configparser
import struct
from concurrent.futures import ThreadPoolExecutor
from ctx import *
from layout import sym
DEV=LOCK["development_seed"]
CASES=P2/str(DEV)
F=RAW/"factorial"
PROBE=RUNS/"20261129-wm-chiplet-cpu-fusion-efficiency/tools/capacity_probe_o3.py"
LIB=JOINT/"runtime/work/sq_probe.so"
def make():
    F.mkdir()
    suite=RAW/f"suite{DEV}";binary=suite/"walker";old=binary.read_bytes()
    symbols=sym(suite/"symbols");va=symbols["workload"]
    base=struct.unpack_from("<Q",old,32)[0];width,count=struct.unpack_from("<HH",old,54)
    headers=[struct.unpack_from("<II6Q",old,base+i*width) for i in range(count)]
    seg,=[v for v in headers if v[0]==1 and v[1]==4 and v[3]<=va<va+64<=v[3]+v[5]]
    off=seg[2]+va-seg[3]
    case=read(CASES/"cases.json")[0]; source=read(CASES/"factorial_source.json")
    assert source["id"]==case["id"] and case["rows"]==2 and source["rows"]==24
    paths=[CASES/x["name"] for x in source["files"]]
    assert all(sha(p)==x["sha256"] for p,x in zip(paths,source["files"]))
    assert (CASES/case["backing_x"]["name"]).read_bytes()==paths[0].read_bytes()
    target_text=next(v for v in headers if v[0]==1 and v[1]&1)
    code=slice(target_text[2],target_text[2]+target_text[5])
    for n in LOCK["row_counts"]:
        out=F/f"n{n}";out.mkdir();image=bytearray(old)
        assert struct.unpack_from("<II",old,off+24)==(2,1)
        struct.pack_into("<I",image,off+24,n);struct.pack_into("<Q",image,off+32,0)
        assert image[code]==old[code] and struct.unpack_from("<Q",image,off)[0]==symbols[f"v_{case['id']}_0"]
        exe=out/"walker";exe.write_bytes(image);exe.chmod(0o755)
        oracle=cmd([exe],capture_output=True).stdout
        reference=b"".join(p.read_bytes()[:size] for p,size in zip(paths[3:],[n*2048,n*4,n*4]))
        a=array.array("f");a.frombytes(oracle);b=array.array("f");b.frombytes(reference)
        assert len(a)==len(b)==n*514 and all(abs(x-y)<=1e-5+abs(y)*1e-5 for x,y in zip(a,b))
        (out/"oracle.bin").write_bytes(oracle)
        save(out/"cases.json",[{**case,"rows":n}])
        save(out/"identity.json",{"elf":sha(exe),"parent":sha(binary),"workload_va":va,"table_file_offset":off,"row_count":n,"x_va":symbols[f"v_{case['id']}_0"],"output_va":symbols["region_output"],"text_sha":hashlib.sha256(image[code]).hexdigest(),"cpu":sha(out/"oracle.bin"),"gpu":hashlib.sha256(reference).hexdigest(),"max_abs_error":max(abs(x-y) for x,y in zip(a,b))})
def collect():
    records=RAW/"row_launches.jsonl";assert not records.exists()
    jobs=[(n,q) for n in LOCK["row_counts"] for q in LOCK["row_probes"]]
    assert len(jobs)==LOCK["budget"]["dev_row_o3_starts_max"] and not set(LOCK["blind_sq"]) & set(LOCK["row_probes"])
    def worker(lane):
        for n,q in jobs[lane::2]:
            case=F/f"n{n}";d=case/f"sq{q}";d.mkdir(); k=n<=4 and q in (15,16,17,32)
            tail=[PROBE,CONF/"ARCH.json",q,case/"walker","/walker/cpu/walker",LIB,600000,4*n*514] if k else [R/"tools/whole_o3.py",CONF/"ARCH.json",q,case/"walker",case/"cases.json","/walker/cpu/walker","whole"]
            argv=list(map(str,["taskset","-c",LOCK["budget"]["host_cpus"][lane],GEM,"-d",d,*tail]))
            with records.open("a") as f:f.write(json.dumps({"rows":n,"sq":q,"probe":k,"argv":argv,"start_ns":time.monotonic_ns()})+"\n")
            t=time.perf_counter()
            with (d/"gem5.log").open("xb") as f:cmd(argv,stdout=f,stderr=subprocess.STDOUT)
            wall=time.perf_counter()-t
            rec=read(d/"measurement.json") if k else read(d/"reference.json")["rows"][0]
            assert rec["cycles"]==(rec["end"]-rec["begin"])//500
            output=d/("first_output.bin" if k else "output.bin")
            ini=configparser.ConfigParser(strict=False);ini.read(d/"config.ini")
            assert ini["system.cpu"]["sqentries"]==str(q) and ini["system.clk_domain"]["clock"]=="500"
            assert output.read_bytes()==(case/"oracle.bin").read_bytes()
            save(d/"verified.json",{"cycles":rec["cycles"],"output_sha":sha(output),"host_s":wall,"probe":k,"rows":n,"q":q})
    start=time.perf_counter()
    with ThreadPoolExecutor(2) as e:list(e.map(worker,range(2)))
    values={n:{q:read(F/f"n{n}/sq{q}/verified.json")["cycles"] for q in LOCK["row_probes"]} for n in LOCK["row_counts"]}
    save(OUT/"ROW_LABELS.json",{"host_s":time.perf_counter()-start,"cycles":values,"grid":jobs})
    a=values[2];w=(1/16-1/17)/(1/15-1/17);i=w*a[15]+(1-w)*a[17]
    results=[]
    for n,b in values.items():
        actual=b[16]-b[32];scale=n/2
        inter=scale*(i-a[16]);length=scale*(a[16]-a[32])-actual
        error=scale*(i-a[32])-actual
        assert abs(error-inter-length)<1e-6
        results.append(dict(n=n,actual_gain=actual,legacy_gain=scale*(i-a[32]),interpolation_error=inter,length_error=length,total_error=error))
    save(OUT/"ROW_FACTORIAL.json",{"reference":"same addresses, same input and native binary text, only row count and SQ differ","partitions":results})
if __name__=="__main__":
    if sys.argv[1]=="make":make()
    elif sys.argv[1]=="collect":collect()

