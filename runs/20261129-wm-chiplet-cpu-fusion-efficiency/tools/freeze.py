from ctx import *
basis=read(OLD/"configs/ARCH.json")
basis["profiles"]={f"sq{q}":{**basis["profiles"]["sq32"],"store_queue":q} for q in LOCK["sq"]}
save(CONF/"ARCH.json",basis)
sc=read(P3/"configs/TD_SCENARIO.json")
eff=read(P3/"configs/effective_A.json")["effective"]
for seed in (106,137):
    case={**sc,"seed":seed,"steps":1 if seed==106 else LOCK["steps"],"scene_id":f"walker-walk-{seed}"}
    save(CONF/f"seed{seed}.json",{"scenario":case,"effective":{**eff,"scenario":case}})
source=[GEM,G5/"src/arch/x86/process.cc",CON/"tools/continuous_events",TRI/"sources/aten_fp32_row.cpp",
    OLD/"tools/layernorm_rows.cpp",OLD/"configs/TIMING.json",TRI/"tools/split_backend.py",OLD/"tools/prepare_guests.py",
    OLD/"tools/diagnose_startup.py",OLD/"derived/STACK_ENTRY_DIAGNOSIS.json",P3/"model_snapshot/capture_td.py",
    P3/"model_snapshot/capture_common_fp32.py",ROOT/"wm_h100_phase0"/sc["checkpoint"],TRI/"sources/pytorch_2_7_1_headers.tar.gz",
    OLD/"cost_ledger.csv",OLD/"commands.log",OLD/"raw/P2/106/identity.json",R/"record.py",*CONF.glob("*.json")]
for n in ("cal_ln","cal_mul"):
    source.extend([OLD/"derived"/n/(n+"_functional.json.gz"),OLD/"derived"/n/"qualified_body_transactions.json.gz",
                   OLD/"derived"/n/(n+"_body_uops.tsv.gz"),OLD/"derived"/n/(n+".ir.gz"),OLD/"derived"/n/"schedule.txt",
                   OLD/"raw/P4"/n/"guests"/n])
env={"affinity":sorted(os.sched_getaffinity(0)),"clock":"time.perf_counter_ns","host":os.uname().nodename}
for tag,args in (("head",["rev-parse","--verify","HEAD"]),("patch",["diff","--binary","HEAD"])):
    cp=subprocess.run(["git","-C",str(ROOT),*args],capture_output=True);(R/"environment"/(tag+".log")).write_bytes(cp.stdout if not cp.returncode else cp.stderr)
    env[tag]="blocked" if cp.returncode else "verified"
save(R/"environment/host.json",env)
save(R/"manifest.start.json",{"utc":datetime.now(timezone.utc).isoformat(),"input_pins":pins(source),"heldout_labels":0,"goals":["<=5%","all material/tie classes","10x inclusive","analytical ablation"]})
print("Acceptance, resource caps, comparisons and ablations frozen before capture.")
