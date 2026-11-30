"""Add explicit O3 rename/IEW SQ credits to the archived continuous Concorde solver."""
import difflib
import subprocess

from base import *

def main():
    assert_budget("build_cpu_model",read(LOCK)["budget"]["cpu"]["model_builds_max"])
    src=CONCORDE/"tools/continuous_events.cpp"
    start=read(RUN/"manifest.start.json")["input_pins"]
    assert sha(src)==start[rel(src)]
    old=src.read_text()
    model=old

    def change(from_text,to_text):
        nonlocal model
        assert model.count(from_text)==1,from_text
        model=model.replace(from_text,to_text)

    change(
        "    std::deque<StoreEntry> committedStores;\n",
        """    std::deque<StoreEntry> committedStores;
    struct SQReport { Cycle visible; int free; int dispatched; };
    std::deque<Cycle> renamedStores;
    std::deque<SQReport> sqReports;
    int physicalSQ=0, sentToIEW=0, reservations=0;
    int reportedDispatched=0, reportedFree=c.sq;
    int maxPhysicalSQ=0, renameCreditBlocks=0;
""")
    change(
        "        while(!stRelease.empty() && stRelease.front()<=now){stRelease.pop_front();--sq;}\n",
        """        while(!sqReports.empty() && sqReports.front().visible<=now){
            auto frame=sqReports.front();sqReports.pop_front();
            reportedDispatched=frame.dispatched;
            reportedFree=frame.free;
        }
        bool capacityChanged=false;
""")
    change(
        "            committedStores.pop_front();stRelease.push_back(now+c.i2r);\n        }\n        int ports=0;",
        """            committedStores.pop_front();
            check(physicalSQ>0,"write reply for an unallocated store");
            --physicalSQ;
            capacityChanged=true;
        }
        while(!renamedStores.empty() && renamedStores.front()<=now){
            renamedStores.pop_front();
            ++physicalSQ;
            ++sentToIEW;
            capacityChanged=true;
        }
        check(physicalSQ<=c.sq,"physical SQ overbooked");
        maxPhysicalSQ=std::max(maxPhysicalSQ,physicalSQ);
        if(capacityChanged) sqReports.push_back({now+c.i2r,c.sq-physicalSQ,sentToIEW});
        int ports=0;""")
    change(
        'const auto&o=s.ops[head];if(o.flags&Store)committedStores.push_back({head,now+c.c2i,never});',
        '''const auto&o=s.ops[head];
            // IEW runs store writeback before consuming committed-store notices.
            if(o.flags&Store)committedStores.push_back({head,now+c.c2i+1,never});''')
    change(
        'iq.size()>=unsigned(c.iq) || ((o.flags&Load) && lq>=c.lq) || ((o.flags&Store) && sq>=c.sq))break;\n            check(id==renameAt,"out-of-order rename");decoded.pop_front();++renameAt;\n            if(o.flags&Load)++lq;if(o.flags&Store)++sq;',
        '''iq.size()>=unsigned(c.iq) || ((o.flags&Load) && lq>=c.lq))break;
            int inFlight=reservations-reportedDispatched;
            check(inFlight>=0,"invalid dispatch acknowledgement");
            if((o.flags&Store) && reportedFree-inFlight<=0){
                if(begin>=0) ++renameCreditBlocks;
                break;
            }
            check(id==renameAt,"out-of-order rename");decoded.pop_front();++renameAt;
            if(o.flags&Load)++lq;
            if(o.flags&Store){
                ++reservations;
                renamedStores.push_back(now+c.r2i);
            }''')
    change(
        r';arr(commitSamples);std::cout<<"}\n";',
        r';arr(commitSamples);std::cout<<",\"max_physical_sq\":"<<maxPhysicalSQ'
        r'<<",\"sq_rename_credit_events\":"<<renameCreditBlocks<<"}\n";')
    dest=WORK/"sq_concorde.cpp"
    with dest.open("x") as f:
        f.write(model)
    with (OUT/"CPU_MECHANISM.diff").open("x") as out:
        out.writelines(difflib.unified_diff(old.splitlines(True),model.splitlines(True),
                       fromfile=rel(src),tofile=rel(dest)))
    argv=["g++","-O3","-std=c++17",str(dest),"-lz","-o",str(WORK/"sq_concorde")]
    print(argv,flush=True)
    subprocess.run(argv,check=True)
    commit=G5SRC/"src/cpu/o3/iew.cc"
    body=commit.read_text()
    assert body.index("    ldstQueue.writebackStores();")<body.index("            ldstQueue.commitStores(fromCommit")
    write(OUT/"CPU_MECHANISM_PROVENANCE.json",{"changes_sha256":sha(OUT/"CPU_MECHANISM.diff"),
        "structural_measurement":"Additional IEW tick before a commit notice is eligible for writeback, and delayed published occupancy net of renamed but unacknowledged stores.",
        "static_sources":pins([src,commit,G5SRC/"src/cpu/o3/rename.cc",G5SRC/"src/cpu/o3/lsq_unit.cc"]),
        "new_fit_parameters":0,"timed_labels_used":False})
    print("Built source-derived queue-credit mechanism",flush=True)

if __name__=="__main__":
    main()
