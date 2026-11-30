"""Join three independent, untimed streams and build a compact ISA/resource record."""
from continuous_inputs import *
from capture import parse
from collections import Counter,defaultdict
from itertools import groupby
import re,struct
OP=struct.Struct("<15I");STAT=struct.Struct("<6I");HEAD=struct.Struct("<4s6I");BAD=0xffffffff
def assembly(n):
    data=command(["objdump","-dw","-Mintel",elf(n)],text=True,capture_output=True).stdout;out={}
    for line in data.splitlines():
        fields=line.split("\t")
        if len(fields)<3 or not re.fullmatch(r"\s*[0-9a-f]+:",fields[0]):continue
        pc=int(fields[0].strip()[:-1],16);length=len(fields[1].split());parts=fields[2].split()
        if not parts:continue
        op=parts[0];kind=3 if op.startswith("call") else 4 if op.startswith("ret") else 2 if op.startswith("jmp") else 1 if op.startswith(("j","loop")) else 0
        arg=parts[1].rstrip(",") if len(parts)>1 else ""
        target=int(arg,16) if kind in (1,2,3) and re.fullmatch("[0-9a-f]{5,}",arg) else 0
        out[pc]=(length,kind,target)
    return out
def encode(n):
    path=RAW/("full_"+n);tr=read(tracepath(n));proof=read(path/"files.json")
    assert proof["elf"]==tr["guest_sha256"]==digest(elf(n)) and (path/"guest_result.bin").read_bytes().hex()==oracle(n)
    for name,v in proof["members"].items():
        p=path/name; packed=not p.exists()
        if packed:p=path/(name+".gz")
        assert digest(p)==v["archive_sha256"]
    ops=list(parse(path/"uops.tsv.gz"));u=[];mem={};pages={};branch={};miss=[]
    for l in gzip.open(path/"access.tsv.gz","rt"):
        tag,*vals=l.split();a=list(map(int,vals))
        if tag=="P":
            va,pa=a;assert pa%4096==va%4096==0;pages[va//4096]=pa
        elif tag=="D":
            ix,pc,pa,size,rd,wr=a;assert ix not in mem
            mem[ix]=(pc,pa,size,rd,wr)
        else:
            ix,pc,up,size,flags=a;assert tag=="U" and ix==len(u) and ops[ix][:2]==(pc,up) and 0<size<=15
            u.append((size,flags))
    rev={p//4096:v*4096 for v,p in pages.items()};assert len(rev)==len(pages)
    def phy(va):return pages[va//4096]+va%4096
    def virt(pa):return rev[pa//4096]+pa%4096
    assert len(ops)==len(u)
    for l in gzip.open(path/"branch.tsv.gz","rt"):
        tag,*vals=l.split();vs=list(map(int,vals))
        if tag=="M":miss.append(vs[0]);continue
        i,pc,up,kind,pp,pu,ap,au,bad,taken=vs
        assert tag=="B" and i not in branch and ops[i][:2]==(pc,up)
        assert i+1<len(ops) and ops[i+1][:2]==(ap,au)
        branch[i]=[kind,pp,pu,ap,au,bad,taken]
    assert miss==[i for i,v in branch.items() if v[5]]
    start,end=[i for i,r in enumerate(ops) if r[4]=="gem5Op"]
    assert end==len(ops)-1 and ops[start][0]+4==tr["roi"][0] and ops[start+1][0]==tr["roi"][0]
    stop=next(i for i,r in enumerate(ops) if r[0]==tr["roi"][1])
    static=assembly(n);parts=[];categories=[];active=False;macro=-1;dep_flat=[];last_reg={};last_write={};rawdata=bytearray()
    pools=read(CONF/"TIMING.json")["units"]["classes"]
    for i,(pc,up,isa,cls,uname,src,dst) in enumerate(ops):
        fst=(isa&2)!=0 or not isa&1;last=(isa&4)!=0 or not isa&1
        if fst:
            assert not active and up==0;macro+=1;parts.append([]);active=True
        assert active
        parts[-1].append(i)
        if last:active=False
        size,special=u[i];old=static.get(pc,(size,0,0))
        static[pc]=(size,old[1],old[2])
        rd,wr=bool(isa&8),bool(isa&16);pa=BAD;amount=0
        deps={last_reg[x] for x in src if x in last_reg and not x.startswith("7.")}
        if rd or wr:
            mp,pa,amount,lr,lw=mem[i]
            assert pc==mp and (rd,wr)==(lr,lw) and pa//64==(pa+amount-1)//64
            if rd:deps.update(last_write[a] for a in range(pa,pa+amount) if a in last_write)
            if wr:last_write.update(dict.fromkeys(range(pa,pa+amount),i))
        else:assert i not in mem
        last_reg.update(dict.fromkeys((x for x in dst if not x.startswith("7.")),i))
        ctrl=i in branch;wrong=taken=pt=False;target=tu=0
        if ctrl:
            kind,target,tu,ap,au,wrong,taken=branch[i]
            fall=(pc+size,0) if last else (pc,up+1)
            pt=(target,tu)!=fall
        flags=int(fst)|int(last)<<1|int(rd)<<2|int(wr)<<3|int(ctrl)<<4|int(wrong)<<5|int(taken)<<6|int(pt)<<7|int(bool(special&1))<<8|int(cls=="IntDiv")<<9|int(i==start)<<10|int(i==end)<<11
        assert not special&62,(n,pc,uname,special)
        if cls=="No_OpClass":pool,lat,occ=7,1,0
        else:
            desc,=pools[cls];pool=int(desc["pool"].replace("FUList",""));lat=desc["latency"];occ=desc["occupancy"]
        rawdata+=OP.pack(pc,up,phy(pc)//64,phy(pc+size-1)//64,macro,pa,amount,flags,target,tu,pool,lat,occ,len(dep_flat),len(deps))
        dep_flat.extend(sorted(deps));categories.append(cls)
    assert not active and sum(len(v) for v in parts)==len(ops)
    starts={g[0]:j for j,g in enumerate(parts)};body=parts[starts[start]+1:starts[stop]]
    assert len(body)==len(tr["instructions"]) and sum(map(len,body))==stop-start-1
    assert [ops[g[0]][0] for g in body]==[e["pc"] for e in tr["instructions"]]
    source_setup=[list(v) for _,v in groupby(tr["setup"],key=lambda x:(x["pc"] if x["opcode"]=="REP_STOSQ" else id(x)))]
    assert [ops[g[0]][0] for g in parts[:starts[start]]]==[v[0]["pc"] for v in source_setup]
    def addresses(g,events,stage):
        expected=[]
        for e in events:
            m=e["mem"]
            if m:
                if m["access"]=="load":expected.append((m["address"],m["bytes"],True,False))
                if m["access"]=="store" or m.get("writes_back"):expected.append((m["address"],m["bytes"],False,True))
        actual=[(virt(pa),sz,bool(rd),bool(wr)) for i in g if i in mem for pc,pa,sz,rd,wr in [mem[i]]]
        assert len(expected)==len(actual),(n,stage,events[0]["opcode"],expected,actual)
        for x,y in zip(actual,expected):
            assert x[1:]==y[1:]
            if x[0]<(1<<36):assert x[0]==y[0],(n,x,y)
            else:offsets[stage].add(x[0]-y[0])
    offsets=defaultdict(set)
    for ix,(g,evs) in enumerate(zip(parts,source_setup)):addresses(g,evs,"setup_first" if ix==0 else "setup")
    for g,e in zip(body,tr["instructions"]):addresses(g,[e],"region")
    assert len(offsets["region"])<=1 and len(offsets["setup"])<=1,(n,offsets)
    meta_body=ops[start+1:end+1]
    if n in DEV:
        old=S/"raw/P4"/("decode_"+n)/"uops.tsv.gz"
        assert meta_body==list(parse(old))
    region_classes=Counter(categories[start+1:]);mi=len(body)+3
    block=adapter("serial").committed_region(path/"stats.txt.gz",mi)
    assert sum(region_classes.values())==int(block["simOps"]) and all(int(block["system.cpu.commitStats0.committedInstType::"+k])==v for k,v in region_classes.items())
    assert int(block["system.cpu.branchPred.mispredicted_0::total"])==sum(i>start for i in miss)
    if n in HOLD:
        # Preserve the previous estimator's untimed body-only inputs for comparison.
        vpath=OUT/(n+"_body_uops.tsv.gz")
        lines=gzip.decompress((path/"uops.tsv.gz").read_bytes()).splitlines(keepends=True)
        vpath.write_bytes(gzip.compress(b"".join(lines[start+1:end+1]),compresslevel=4,mtime=0))
    bgroups={i:(j,k) for j,g in enumerate(body) for k,i in enumerate(g)}
    brow=[[j,k,*branch[i]] for i,(j,k) in bgroups.items() if i in branch]
    write(OUT/(n+"_body_branches.json.gz"),brow)
    viable=[(pc,size,kind,targ) for pc,(size,kind,targ) in sorted(static.items()) if pc//4096 in pages and (pc+size-1)//4096 in pages]
    staticblob=b"".join(STAT.pack(pc,phy(pc)//64,phy(pc+size-1)//64,size,kind,targ) for pc,size,kind,targ in viable)
    header=HEAD.pack(b"CWM1",len(ops),len(viable),len(dep_flat),start,end,len(body))
    target=OUT/(n+".ir.gz")
    with target.open("xb") as fp:
        with gzip.GzipFile(filename="",mode="wb",fileobj=fp,compresslevel=4,mtime=0) as z:
            z.write(header);z.write(staticblob);z.write(rawdata);z.write(struct.pack("<"+"I"*len(dep_flat),*dep_flat))
    return {"body_macros":len(body),"body_uops":stop-start-1,"full_uops":len(ops),"setup_architectural_macros":starts[start],"all_committed_classes":region_classes,
            "dynamic_control_ops":len(branch),"branch_misses":len(miss),"data_requests":len(mem),"pages":len(pages),"entry_marker_index":start,"end_marker_index":end,
            "qemu_stack_relocations":{k:list(v) for k,v in offsets.items()},"elf_sha256":digest(elf(n)),"ir_sha256":digest(target),
            "region_sha256":digest(tracepath(n)),"full_index_sha256":digest(path/"files.json"),"old_body_identical":n in DEV,
            "code_line_physical":{str(v):phy(v)//64 for v in range(text_section(elf(n))["vaddr"],text_section(elf(n))["vaddr"]+text_section(elf(n))["bytes"],64)},
            "table_lines":([] if n!="embench_aes128" else [phy(v)//64 for d in [read(T/"configs/CELLS.json")["descriptors"][n]["table"]] for v in range(d["vaddr"],d["vaddr"]+d["bytes"],64)])}
def main():
    result={}
    for n in DEV+HOLD:
        note=OUT/(n+"_encoding.json")
        if not note.exists():write(note,encode(n))
        result[n]=read(note);assert digest(OUT/(n+".ir.gz"))==result[n]["ir_sha256"]
        print(n,result[n]["setup_architectural_macros"],result[n]["body_macros"],result[n]["data_requests"],storage(),flush=True)
    write(OUT/"serial_input_parity.json",result)
if __name__=="__main__":main()

