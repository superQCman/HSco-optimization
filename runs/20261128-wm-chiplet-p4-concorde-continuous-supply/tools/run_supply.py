"""Supply trace events and public core capacities to the C++ resource schedule."""
from continuous_inputs import *
from collections import defaultdict
def schedule(n,cells,config,meta):
    specs=read(CONF/"TIMING.json");s=specs["stages"];cache=specs["cache"];svc=specs["service"]
    first=[s[k] for k in ("fetchWidth","decodeWidth","renameWidth","issueWidth","commitWidth","fetchQueueSize","numIQEntries","dispatchWidth","wbWidth","fetchToDecodeDelay","decodeToRenameDelay","renameToIEWDelay","issueToExecuteDelay","iewToCommitDelay","commitToFetchDelay","commitToIEWDelay","iewToRenameDelay","cacheLoadPorts","cacheStorePorts")]
    second=[specs["line_bytes"],specs["fetch"]["l1i_hit"],*(svc[k] for k in ("l1d","l2","llc","ram")),specs["ticks_per_cycle"],
          int(specs["line_bytes"]*specs["bandwidth_ticks_per_byte"]),*(cache[k]["assoc"] for k in ("l1i","l1d","l2","llc")),
          *(cache[k]["mshrs"] for k in ("l1i","l2","llc")),cache["l1d"]["tgts_per_mshr"]]
    code=sorted(set(meta["code_line_physical"].values()));table=meta["table_lines"]
    rows=[first,second,[specs["units"]["pools"]["FUList"+str(i)] for i in range(7)],[len(code),*code],[len(table),*table]]
    for ix,cell in cells:
        p=config[cell["profile"]]
        assert all(p[k]==s[v] for k,v in [("fetch_width","fetchWidth"),("decode_width","decodeWidth"),("rename_width","renameWidth"),("commit_width","commitWidth")])
        assert p["prefetch"]==0 and p["predictor"]=="tage"
        for mode in range(4 if cell["role"]=="development" else 2):
            rows.append([ix,mode,*(p[k] for k in ("l1i_kib","l1d_kib","l2_kib","llc_kib","rob","load_queue","store_queue","l1d_mshrs")),
                         cell["div"],int(cell["code"]),int(cell["table"])])
    return "".join(" ".join(map(str,row))+"\n" for row in rows)
def main():
    tag=sys.argv[1];assert tag.isalnum();assert not any(e["id"].startswith("align_") for e in events())
    cells=read(CONF/"CASES.json");config=read(SETTINGS)["profiles"];meta=read(OUT/"serial_input_parity.json");by=defaultdict(list)
    for i,c in enumerate(cells):by[c["program"]].append((i,c))
    all_out={}
    for n,group in by.items():
        args=CONF/(n+"_schedule.txt");data=schedule(n,group,config,meta[n])
        if args.exists():assert args.read_text()==data
        else:args.write_text(data)
        job="schedule_"+tag+"_"+n
        record(job,[RUN/"tools/continuous_events",OUT/(n+".ir.gz"),args])
        for l in (RAW/(job+".log")).read_text().splitlines():
            r=json.loads(l);c=cells[r.pop("case")];mode=r.pop("mode");k=c["key"]
            assert r["cycles"]>0 and c["program"]==n
            all_out.setdefault(k,{})[str(mode)]=r
        print(n,"configurations",len(group),flush=True)
    assert set(all_out)=={c["key"] for c in cells}
    assert all(len(all_out[c["key"]])==(4 if c["role"]=="development" else 2) for c in cells)
    write(OUT/("schedules_"+tag+".json.gz"),all_out)
if __name__=="__main__":main()

