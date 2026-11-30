"""Account for matched two-lane route wall time, including source templates and calibration ancestry."""
from ctx import *
def ledger(directory):
    with (directory/"cost_ledger.csv").open() as f:return {r["id"]:r for r in csv.DictReader(f)}
def elapsed(archive,key):
    r=ledger(archive)[key];assert int(r["exit_code"])==0
    return float(r["wall_time_s"])
def history():
    base=RUNS/"20261128-wm-chiplet-p4-concorde-integrated-transfer";grid=RUNS/"20261128-wm-chiplet-p4-concorde-hpcg-independent-grid"
    lq=RUNS/"20261127-wm-chiplet-p4-concorde-lq-study";ob=RUNS/"20261128-wm-chiplet-p4-concorde-hpcg-onboarding"
    keys=read(base/"derived/calibration.json")["training_keys"];samples=read(grid/"derived/training_hpcg_labels.json")
    jobs=[]
    def charge(ar,k,why):jobs.append({"archive":ar.name,"job":k,"actual_wall_s":elapsed(ar,k),"why":why})
    for k in keys:
        row=samples[k];archive=(grid if "job" in row else lq)
        charge(archive,row.get("job") or row["archive_case"],k)
    assert len(jobs)==32 and len({(z["job"],z["archive"]) for z in jobs})==32
    # Conservative serial charge; overlapping independent jobs or preparation for other programs
    # only increase this upper bound on the cost of producing the three pre-existing coefficients.
    for ar,jobs_to_add in ((lq,("hpcg_official_source","verify_hpcg_source","extract_hpcg_reference","build_guests","capture_new_guests")),
              (ob,("capture_both_hpcg_layouts","normalize_independent_hpcg_traces")),
              (base,("capture_serial_inputs","qualify_all_functional_inputs","assemble_fit_seal","check_resident_hit_latency"))):
        for k in jobs_to_add:charge(ar,k,"one-time development preparation/feature assembly/fit, conservatively charged")
    return jobs
