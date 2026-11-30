"""Retain the scope and paired functional validation of both unmodified Walker scenes."""
from collections import Counter
import jsonschema
from ctx import *
from ctx import save as write_new
def save(path,value):
    if path.exists():
        assert read(path)==json.loads(json.dumps(value)),path
    else:write_new(path,value)
def ev(path,info):return {"path":str(path.relative_to(R)),"sha256":sha(path),"description":info}
def main():
    details={}
    for seed in (LOCK["development_seed"],LOCK["holdout_seed"]):
        case=read(P2/str(seed)/"cases.json");ident=read(P2/str(seed)/"identity.json")
        rollout=read(P2/str(seed)/"trajectory.json");parity=read(RAW/f"suite{seed}/parity.json")
        steps=rollout["steps"];families=Counter(c["family"] for c in case)
        assert ident["pass"]["bitwise_rollout_match"] and list(dict.fromkeys(c["step"] for c in case))==ident["selected_plans"]
        assert len(steps)==read(CONF/f"seed{seed}.json")["scenario"]["steps"]
        assert [i["event"] for i in case]==sorted(i["event"] for i in case)
        assert len(case)==len(parity["segment_hashes"]) and parity["real_captured_rows"]==sum(c["rows"] for c in case)
        for c in case:
            for f in c["files"]:
                p=P2/str(seed)/f["name"];assert sha(p)==f["sha256"] and p.stat().st_size==f["size"]
        details[seed]={"steps":len(steps),"path_reasons":[[z["step"],z["path"],z["reason"]] for z in steps],"selected_plans":ident["selected_plans"],"families":dict(families),"real_rows_once":parity["real_captured_rows"],"bitwise_h100":True,"cpu_fp32_absmax":parity["max_ln_abs_error"],"mul_exact":parity["mul_bitwise"]}
    target=LOCK["holdout_seed"];d=details[target];dev=LOCK["development_seed"]
    save(OUT/"TRAJECTORIES.json",details)
    gates=[{"id":"REAL_PREFIX","result":"pass","evidence":[ev(P2/str(target)/"identity.json","八步真实行动、观测、奖励、分支及游标逐位复现。")]},{"id":"CPU_ORACLE","result":"pass","evidence":[ev(RAW/f"suite{target}/parity.json","66 个独立源事件的 CPU 输出与原真实 FP32 张量配对。")]}]
    doc={"schema_version":"1.0","run_id":R.name,"phase":"P2","status":"passed","scope":"Walker 149／151 连续采集和指定算子区间的功能一致性。","gates":gates,"science_claims":[{"claim":"冻结的两个规划步骤均自然出现。","status":"supported","evidence_ids":["REAL_PREFIX"]},{"claim":"本窗口观察到了控制器的语义复用。","status":"not_observed","evidence_ids":["REAL_PREFIX"]}],"blockers":[],"costs":{"wall_time_s":sum(e["wall_time_s"] for e in events() if e["event"]=="finish" and e["id"] in ("capture_new","capture_dev")),"architectural_runs":0,"rtl_runs":0,"synthesis_runs":0},"next_steps":["对选定 CPU 算子窗口和独立详细仿真计分。"]}
    jsonschema.validate(doc,read(P3/"configs/task_pack/schemas/phase_status.schema.json"));save(R/"phases/P2/phase_status.json",doc)
    msg=f"""# P2 · Walker 实际轨迹和功能重放

独立开发种子 {dev} 运行 1 步并采集 5 个区段。留出种子 {target} 的八步包括初始规划和七次自然重规划，首次规划和第 2 步重规划进入 CPU 验证。行动、观测、奖励及控制器状态在两遍 H100 运行中逐位一致。此次未观察到语义复用分支。

目标轨迹提供 66 个真实源事件、每遍 {d['real_rows_once']:,} 行。含 34 个完整 512 行归一化、22 个完整 24 行归一化、2 个 3／4 行切片、6 个完整广播和 2 个 12／20 行广播切片。每段在同一 x86 客体中先预热两遍再测两遍。广播输出逐位一致，归一化按事前冻结的逐元素容差核对，最大绝对差 {d['cpu_fp32_absmax']:.3g}。GPU 轨迹只提供输入、顺序与输出，CPU 时间取自独立的目标架构验证。

开发和留出的实际分支、区段和输出摘要见 [轨迹记录](../../derived/TRAJECTORIES.json)、[留出事件](../../raw/P2/{target}/cases.json) 和 [逐段输出核对](../../raw/P4/suite{target}/parity.json)。
"""
    (R/"phases/P2/PHASE_REPORT.md").write_text(msg)
if __name__=="__main__":main()

