"""Blind capacity transfer from two development endpoints; target timing files are never inputs."""
from ctx import *
from layout import stack
SERVICE=ROOT/"runs/20261128-wm-chiplet-p4-concorde-commit-release/configs/SERVICE_AND_RELEASE.json"
SVC=read(SERVICE)
WRITE=[SVC["write_service_cycles"][k] for k in ("l1d","l2","llc","ram")]
STAGE=SVC["stage"]
RELEASE=sum(STAGE[k] for k in ("renameToIEWDelay","iewToCommitDelay","commitToIEWDelay","iewToRenameDelay"))
QS=LOCK["sq"]
def structural(c,q,counts,shapes):
    family="cal_ln" if c["family"].startswith("ln") else "cal_mul"
    template_rows=2 if family=="cal_ln" else 8
    steady=shapes[family][str(q)]["cycles"]
    interval=shapes[family]["32"]["cycles"]/sum(shapes["template_accesses"][family][4:])
    arch=read(CONF/"ARCH.json")["profiles"][f"sq{q}"]
    read_stalls=sum(n*(lat-WRITE[0])/arch["l1d_mshrs"] for n,lat in zip(counts[:4],WRITE))
    # An outstanding write can hide queue credits x steady store spacing; count only excess beyond an L1 hit.
    def exposed(lat):return max(0,lat+RELEASE-(q-1)*interval)
    write_stalls=sum(n*(exposed(lat)-exposed(WRITE[0])) for n,lat in zip(counts[4:],WRITE))
    return steady*c["rows"]/template_rows+read_stalls+write_stalls
def entry(miss,q,cadence):
    return max(0.,WRITE[-1]-WRITE[0]-(q-1)*cadence) if miss else 0.
def reference(path):
    return {item["id"]:item["cycles"] for item in read(path)["rows"]}
def interpolate(a,b,u):return b+(a-b)*u
def fraction(x,a,b):
    # Interpolate within the sampled structural range, allow physically decreasing cost beyond 32.
    return (x-b)/(a-b) if abs(a-b)>1e-8 else 0.
def diagnostic():
    # The earlier matched small development multiply exposed one split stack line.
    f=OLD/"raw/P4/cal_mul"
    def label(q):
        return next(json.loads(l)["cycles"] for l in (f/f"sq{q}/stdout.log").read_text().splitlines() if l.startswith('{"profile"'))
    a,b=label(4),label(32)
    count=read(OLD/"derived/cal_mul/analytical.json")["points"]["32"]["store_uops"]
    ii=b/count;ratio=12/8
    rows={}
    for name,length in (("shared",118),("split",112)):
        argv="/"+"w"*(length-1);info=stack(argv,False)
        assert info["second_miss"]==(name=="split")
        rows[name]={"argv":argv,"stack":info,"forecast":{str(q):{
            "fused":ratio*(b-entry(True,32,ii))+entry(info["second_miss"],q,ii),
            "no_entry":ratio*(a if q==4 else b),"sim_nearest":ratio*(a if q==4 else b)}
            for q in (4,32)}}
    return rows
