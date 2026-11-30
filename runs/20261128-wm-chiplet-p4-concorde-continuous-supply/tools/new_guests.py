"""Two unmodified Embench algorithm bodies and two independent HPCG input layouts."""
import math,struct,tarfile
from continuous_inputs import *
from build_guests import stencil
def fnv(words):
    x=2166136261
    for w in words:x=((x^(w & 0xffffffff))*16777619)&0xffffffff
    return x
def make_wrappers():
    graph='''#include <stdint.h>
#include "libnsichneu.c"
void prepare_guest(void){initialise_benchmark();}
uint32_t run_guest(void){
    int result=benchmark_body(1);
    if(!verify_benchmark(result))return 0;
    uint32_t h=2166136261u;
    int count[3]={P1_is_marked,P2_is_marked,P3_is_marked};
    for(int i=0;i<3;i++)h=(h^(uint32_t)count[i])*16777619u;
    for(int i=0;i<3;i++)h=(h^(uint32_t)P1_marking_member_0[i])*16777619u;
    for(int i=0;i<5;i++)h=(h^(uint32_t)P2_marking_member_0[i])*16777619u;
    for(int i=0;i<6;i++)h=(h^(uint32_t)P3_marking_member_0[i])*16777619u;
    return h;
}
'''
    seed=0;vals=[]
    for j in range(2):
        row=[]
        for i in range(100):
            seed=(133*seed+81)%8095;row.append(i+seed/8095.0)
        vals.append(row)
    a,b=vals;sa=sum(a);sb=sum(b);ma,mb=sa/100,sb/100
    ca=cb=num=0.
    for x,y in zip(a,b):
        xa,yb=x-ma,y-mb
        num+=xa*yb;ca+=xa*xa;cb+=yb*yb
    coef=num/(math.sqrt(ca)*math.sqrt(cb))
    assert math.isclose(sa,4999.002470660902) and math.isclose(sb,4996.843113032735) and math.isclose(coef,0.9999000548536193)
    bits=[struct.unpack("<Q",struct.pack("<d",x))[0] for x in [sa,sb,coef]]
    code='''#include <stdint.h>
#include "libst.c"
double sqrt(double x) {
    double y;
    __asm__("sqrtsd %1,%0" : "=x"(y) : "x"(x));
    return y;
}
void prepare_guest(void){initialise_benchmark();}
uint32_t run_guest(void){
    benchmark_body(1);
    union {double d;uint64_t bits;} val[3]={{.d=SumA},{.d=SumB},{.d=Coef}};
    const uint64_t golden[3]={BITS};
    uint32_t h=2166136261u;
    for(int i=0;i<3;i++){
        if(val[i].bits!=golden[i])return 0;
        h=(h^(uint32_t)val[i].bits)*16777619u;
        h=(h^(uint32_t)(val[i].bits>>32))*16777619u;
    }
    return h;
}
'''.replace("BITS",",".join(hex(x)+"ULL" for x in bits))
    terms=[v for x in bits for v in (x,x>>32)]
    expected=[3,5,0]+[0]*14
    return {HOLD[0]:("src/nsichneu/libnsichneu.c",graph,fnv(expected),{"all_marking_counts_and_members":expected,"independent_argument":"With all labels zero neither strict < nor > fires; initial counts and 14 elements are preserved."}),
            HOLD[1]:("src/st/libst.c",code,fnv(terms),{"sums_and_correlation_binary64":list(map(hex,bits)),"independent_sums_and_correlation":[sa,sb,coef]})}
def build():
    src=RUN/"sources";guests={};template=read(LQ/"derived/guest_inputs.json")["hpcg_local"]["compile_command"];flags=template[1:template.index("-DROWS=96")]
    with tarfile.open(next((HUFF/"sources").glob("embench-*.tar.gz"))) as t:
        for n,(rel,code,gold,proof) in make_wrappers().items():
            m,=(m for m in t.getmembers() if m.name.endswith("/"+rel));unit=src/Path(rel).name;unit.write_bytes(t.extractfile(m).read())
            wrapper=src/(n+"_wrapper.c");wrapper.write_text(code)
            if not elf(n).exists():
                command(["gcc",*flags,"-ffp-contract=off","-DCPU_MHZ=1","-I"+str(HUFF/"sources/embench/support"),wrapper,PAPER/"tools/guest_harness.S","-o",elf(n)])
            guests[n]={"gold":gold,"oracle":proof,"source":m.name,"source_sha256":digest(unit),"wrapper_sha256":digest(wrapper)}
    (src/"COPYING").write_bytes((HUFF/"sources/embench/COPYING").read_bytes())
    for n,stride in zip(HOLD[2:],(1,1877)):
        geom=dict(nx=68,ny=52,nz=36,rows=56,column_stride=stride)
        blobs,defs,gold=stencil(geom);lines=[".data"];hs={}
        for sym,buf in blobs.items():
            p=src/(n+"_"+sym+".bin");p.write_bytes(buf);hs[sym]=digest(p)
            lines+=[".balign 64",".global "+sym,sym+":",'.incbin "'+str(p)+'"']
        asm=src/(n+"_payload.S");asm.write_text("\n".join(lines+['.section .note.GNU-stack,"",@progbits'])+"\n")
        repl={"-DROWS=96":defs[0],"-DCOLUMNS=65536":defs[1],template[-3]:str(asm),template[-1]:str(elf(n))}
        if not elf(n).exists():command([repl.get(x,x) for x in template])
        guests[n]={"gold":gold,"geometry":geom,"payload_sha256":hs}
    for n,row in guests.items():
        with elf(n).with_suffix(".symbols").open("xb") as fp:command(["nm","-n",elf(n)],stdout=fp)
        expected=struct.pack("<I",row.pop("gold"));actual=command([elf(n)],capture_output=True).stdout
        assert actual==expected,(n,expected.hex(),actual.hex())
        row.update(checksum=expected.hex(),elf_sha256=digest(elf(n)))
    assert len({r["elf_sha256"] for r in guests.values()})==4 and guests[HOLD[2]]["checksum"]==guests[HOLD[3]]["checksum"]!=oracle("hpcg_v5_local")
    write(OUT/"guests.json",guests);print("Native inputs passed.",storage())
if __name__=="__main__":
    if sys.argv[1]=="build":build()
    else:adapter("functional").main()

