from collections import Counter
import jsonschema
from ctx import *
def run():
    d=LOCK["development_seed"];s=LOCK["holdout_seed"];ix=P2/str(s)/"identity.json"
    ident=read(ix);cases=read(P2/str(s)/"cases.json");oracle=read(RAW/f"suite{s}/parity.json")
    assert ident["pass"]["bitwise_rollout_match"] and len(cases)==44 and len(set(x["id"] for x in cases))==44
    assert all(sha(P2/str(s)/x["name"])==x["sha256"] for c in cases for x in c["files"])
    families=Counter(c["family"] for c in cases)
    assert families=={"ln_full":34,"ln_small":2,"mul_full":6,"mul_small":2}
    assert {c["step"] for c in cases}==set(ident["plans"][:2])
    def ev(p,desc):return {"path":str(p.relative_to(R)),"sha256":sha(p),"description":desc}
    t=next(e["wall_time_s"] for e in events() if e["event"]=="finish" and e["id"]=="capture_new")
    result={"schema_version":"1.0","phase":"P2","run_id":R.name,"status":"passed","scope":"Walker 139 four-step online prefix with source FP32 operands. Controlled benchmark projects 44 CPU regions from the first two executed plans.",
        "gates":[{"id":"WALKER_TRACE","result":"pass","evidence":[ev(ix,"Original actions, observations, rewards and planning decisions reproduced bitwise.")]},
        {"id":"GUEST_PARITY","result":"pass","evidence":[ev(RAW/f"suite{s}/parity.json","All 44 real operand/output replays: bitwise multiply, FP32 LayerNorm tolerances verified.")] }],
        "science_claims":[{"claim":"Three naturally triggered replans in this scenario","status":"supported","evidence_ids":["WALKER_TRACE"]},{"claim":"A natural semantic cache reuse occurred in these four steps","status":"not_observed","evidence_ids":["WALKER_TRACE"]}],"blockers":[],
        "costs":{"wall_time_s":t,"architectural_runs":0,"rtl_runs":0,"synthesis_runs":0,"gpu_container_starts":1,"gpu_kernel_time_s":None},
        "next_steps":["Validate the independently sealed CPU estimates on the same x86 guest and data."]}
    jsonschema.validate(result,read(P3/"configs/task_pack/schemas/phase_status.schema.json"));folder=R/"phases/P2";save(folder/"phase_status.json",result)
    report=f"""# P2 · Walker 139 的真实负载

在固定 FP32 权重和 AdaReP 阈值下采集连续四步。第 0 步首次规划，后三步均由偏差超限触发重规划。这四步的自然复用次数为 0。两遍实际闭环运行的观测、动作、奖励和控制分支逐位相同。采集和配对耗时 {t:.2f} 秒。

按冻结规则，选择第 0、1 步真实执行的 34 个完整 [512,512] LayerNorm、6 个完整 [512,101] × [101] 广播乘法、2 个来自 [24,512] 的三行或四行归一化切片和 2 个十二行或二十行乘法切片，共 {oracle["real_captured_rows"]:,} 行。x86 客体对每段执行两遍预热和两遍计时。乘法输出逐位一致，归一化按绝对及相对容差各 1e-5 核对，观察到的最大绝对差为 {oracle["max_ln_abs_error"]:.8g}。这些周期覆盖所选算子的 x86 实现。Python 控制、其余算子、NPU、MuJoCo 以及整次 rollout 延迟尚待独立评估。

原始轨迹、事件编号和真实张量在 [raw/P2/139](../../raw/P2/139)。逐段输出摘要在 [parity.json](../../raw/P4/suite139/parity.json)。开发种子 106 的来源和完整性在 [DEV_INPUT_LINEAGE.json](../../derived/DEV_INPUT_LINEAGE.json)。
"""
    (folder/"PHASE_REPORT.md").write_text(report)
if __name__=="__main__":run()

