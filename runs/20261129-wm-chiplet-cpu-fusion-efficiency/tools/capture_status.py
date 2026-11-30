"""Document the finished real workload acquisition separately from the pending timing study."""
import jsonschema
from ctx import *
d=R/"phases/P2";d.mkdir(exist_ok=True)
ident={s:read(P2/str(s)/"identity.json") for s in (106,137)}
cases={s:read(P2/str(s)/"cases.json") for s in ident}
assert all(x["pass"]["bitwise_rollout_match"] for x in ident.values())
assert list(map(lambda c:c["step"],cases[137]))==sorted(c["step"] for c in cases[137])
assert len(cases[106])==4 and len(cases[137])==44 and ident[137]["reasons"]=={"episode_reset":1,"deviation_exceeded":3}
file=P2/"137/identity.json"
with (R/"cost_ledger.csv").open() as f:
    costs={r["id"]:float(r["wall_time_s"]) for r in csv.DictReader(f)}
elapsed=costs["capture_new"]+costs["capture_dev"]
j={"schema_version":"1.0","phase":"P2","run_id":R.name,"status":"passed","scope":"Bounded real acquisition for the P4 CPU study, two Walker prefixes; full three-WM P2 is outside this round.",
   "gates":[{"id":"ACTUAL_WALKER_PREFIX","result":"pass","limitation":"Seed 137 four steps, no natural semantic reuse in this prefix.",
       "evidence":[{"path":str(file.relative_to(R)),"sha256":sha(file),"description":"Per-step functional replay agrees bitwise and the actual planner reasons are recorded."}]},
       {"id":"SELECTED_CPU_REGIONS","result":"pass","evidence":[{"path":"raw/P2/137/cases.json","sha256":sha(P2/"137/cases.json"),"description":"44 ordered real regions, shapes, captured bytes, output and provenance."}]}],
   "science_claims":[{"claim":"Natural replanning occurred on new held-out seed 137.","status":"supported","evidence_ids":["ACTUAL_WALKER_PREFIX"]},
        {"claim":"Reuse occurs in this four-step prefix.","status":"not_observed","evidence_ids":["ACTUAL_WALKER_PREFIX"]}],
   "blockers":[],"costs":{"wall_time_s":elapsed,"architectural_runs":0,"rtl_runs":0,"synthesis_runs":0,"gpu_container_starts":2,"gpu_active_kernel_time_s":None},
   "next_steps":["Use only the selected work and true FP32 operands in the pre-registered CPU timing and ablation study."]}
jsonschema.validate(j,read(P3/"configs/task_pack/schemas/phase_status.schema.json"))
save(d/"phase_status.json",j)
(d/"PHASE_REPORT.md").write_text(f"""# P2 · 本轮真实 Walker 轨迹

种子 106 的开发前缀选出 4 个算子区段。新种子 137 的连续 4 步观察到 1 次初始规划和 3 次由偏差超过阈值触发的自然重规划，4 步均未走计划复用。对照重放的初始状态、每步动作、观测、奖励和后继观测逐位一致。输入权重的指纹在两个采集记录中相同。

冻结的选择规则从初始规划和首次自然重规划各取 22 个真实 CPU 区段，涵盖 34 个完整 LayerNorm、6 个完整广播乘法、各 2 个少量行的对应算子。保留事件号、取行位置、张量形状、字节和哈希。目标 CPU 函数的广播乘法逐位匹配捕获输出，LayerNorm 的输出、均值与逆标准差通过冻结的绝对加相对容差。GPU 时间没有用作目标 CPU 周期。

开发采集耗时 {costs['capture_dev']:.2f} 秒，留出采集及独立前缀重放耗时 {costs['capture_new']:.2f} 秒，合计 {elapsed:.2f} 秒，均为宿主墙钟。GPU 核心活跃时间未测量。初次设备可见性检查退出，随后使用已授权的本地离线容器取得两个真实前缀。下一步按 P4 协议验证这 44 个区段的周期、排序与全流程开销。

[真实开发记录](../../raw/P2/106/identity.json) · [独立窗口记录](../../raw/P2/137/identity.json) · [完整轨迹](../../raw/P2/137/trajectory.json) · [原始采集索引](../../raw/P2/137/cases.json) · [CPU 功能核对](../../raw/P4/suite137/parity.json) · [命令](../../commands.log)
""")
print("P2 raw region acquisition verified for this CPU scope.")
