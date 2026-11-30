"""Chinese delivery, phase status and cost boundaries."""
import jsonschema
from collections import Counter
from ctx import *
from figures import LABEL
def run():
    scores=read(OUT/"SCORES.json");cost=read(OUT/"COSTS.json");audit=read(OUT/"AUDIT.json")
    lane_topology={}
    for cpu in LOCK["budget"]["host_cpus"]:
        folder=Path(f"/sys/devices/system/cpu/cpu{cpu}")
        lane_topology[cpu]={}
        for name in ("topology/physical_package_id","topology/core_id","topology/thread_siblings_list","cpufreq/scaling_governor"):
            path=folder/name
            lane_topology[cpu][name]=path.read_text().strip() if path.is_file() else None
    cpu_model=next(line.split(":",1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name"))
    gem_version=next(line for line in (RAW/"direct_sq4/gem5.log").read_text().splitlines() if "gem5 version" in line)
    save(R/"environment/BENCHMARK.json",{"host_cpu":cpu_model,"actual_lanes":lane_topology,"gem5_banner":gem_version,"gem5_sha256":sha(GEM),
        "target_clock_hz":read(CONF/"ARCH.json")["clock_hz"],"frequency_control":"Affinity fixed. Other host frequency/load variations unregulated."})
    groups=scores["groups"];rank=scores["rank"];base=scores["analytical_contribution"];challenge=scores["analytical_challenge"]
    routes=cost["routes_wall_s"];full_cost=routes["fusion_including_all_trace_calibration_and_boundary_diagnostics"];reuse=cost["processing_reuse"]
    projected=scores["projected_cycles"];eq=audit["type_rule_equivalence"];k=sum(v["exact_match_with_type_rule"] for v in eq.values());x=scores["coverage"]
    decision=lambda ok:"通过" if ok else "未通过"
    raw=lambda file:list(csv.DictReader((OUT/file).open()))
    pairs=raw("PAIRS.csv");points=raw("POINTS.csv")
    failures=[z for z in pairs if int(z["fused"])!=int(z["gem5"])]
    with (OUT/"FAILED_PAIRS.csv").open("x",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(pairs[0]));w.writeheader();w.writerows(failures)
    evidence=lambda p,d:{"path":str(p.relative_to(R)),"sha256":sha(p),"description":d}
    conditions=[("CPU_MAPE",scores["accuracy_pass"],"SCORES.json","总体、算子与未标定容量的绝对百分比误差。"),("CPU_ALL_RANKS",scores["direction_pass"],"SCORES.json","全部 440 个区段配对及 10 个投影配对。"),
        ("SAME_QUALITY_SPEED",cost["at_registered_quality"],"COSTS.json","两条固定 CPU 通道，所有标定和轨迹准备的墙钟。"),("CROSS_CONFIG_REUSE",reuse["identical_points"]==220,"BENCH_noreuse.json","逐档重建与共享不可变分析的精确逐点比较。"),
        ("ENTRY_LAYOUT",scores["entry_pass"],"ENTRY_REFERENCE.json","两种启动布局、两档容量的配对。"),("ANALYTICAL_VS_GENERIC",base["pass"],"SCORES.json","需求锁定的四种同标定点通用比较。"),
        ("ANALYTICAL_VS_TYPE_RULE",challenge["pass"],"AUDIT.json","预见参考前登记的额外强对照，逐点重算。")]
    ok=all(v for _,v,_,_ in conditions)
    from row_observations import extract
    rows_trace=extract()
    save(OUT/"ARCHIVED_ROW_MARKERS.json",rows_trace)
    row_note="已有提交探针的行边界尚未通过核对。"
    if rows_trace["status"]=="verified":
        row_note=f"上一轮三行的两次计时调用中，四个相邻行调用之间的实测周期差依次为 {rows_trace['between_consecutive_row_calls_cycles_gain']}。所有边界间隔的带符号和为 {rows_trace['signed_gain_total']} 周期，等于完整区段差。标记记录指令提交时刻，各间隔包括对应的行计算和调用边界。"
    document={"schema_version":"1.0","phase":"P4","run_id":R.name,"status":"passed" if ok else "partial","scope":"Walker 139 FP32 x86 CPU segment evaluation; frozen workload and development-only timing. Organize each scientific claim independently.",
      "gates":[{"id":gid,"result":"pass" if val else "fail","evidence":[evidence(OUT/name,msg)]} for gid,val,name,msg in conditions],
      "science_claims":[{"claim":"Registered CPU accuracy, pairwise direction and tenfold cold execution efficiency in this window.","status":"supported" if cost["at_registered_quality"] else "contradicted","evidence_ids":["CPU_MAPE","CPU_ALL_RANKS","SAME_QUALITY_SPEED"]},
          {"claim":"A material extra benefit of the full analytical engine beyond the type-specific simple rule on this window.","status":"supported" if challenge["pass"] else "not_observed","evidence_ids":["ANALYTICAL_VS_TYPE_RULE"]}],
      "blockers":[msg for gid,val,name,msg in conditions if not val],
      "costs":{"wall_time_s":full_cost,"architectural_runs":16,"rtl_runs":0,"synthesis_runs":0,"offline_zero_tick_decode_runs":2,"scope":"Production route cold wall. Validation-only jobs and retrospective research sensitivity separately itemized."},
      "next_steps":["Resolve each failed near-threshold relation using independent matched row counts; freeze the next independent input before testing.",
          "Use a naturally changing address/queue regime to distinguish a fixed table from the physical model before entering whole-system DSE."]}
    folder=R/"phases/P4";jsonschema.validate(document,read(P3/"configs/task_pack/schemas/phase_status.schema.json"));save(folder/"phase_status.json",document)
    direction={0:"同速",1:"较大队列较快",-1:"较小队列较快"}
    sealed=read(OUT/"FORECAST_SEAL.json")["predictions"]
    devcase=next(v for v in read(P2/"106/cases.json") if v["family"]=="ln_small")
    def dev_cycle(q):
        return next(v["cycles"] for v in read(RAW/f"cal_sq{q}/reference.json")["rows"] if v["id"]==devcase["id"])
    d15,d17,d32=(dev_cycle(q) for q in (15,17,32))
    w=(1/16-1/17)/(1/15-1/17); est16=d17+(d15-d17)*w
    trace=[]
    for case in read(P2/"139/cases.json"):
        if case["family"]!="ln_small":continue
        cid=case["id"];a,b=(int(next(p["gem5"] for p in points if p["case"]==cid and int(p["sq"])==q)) for q in (16,32))
        scale=case["rows"]/devcase["rows"];model=sealed[cid]
        delta=model["16"]["fused"]-model["32"]["fused"]
        assert abs(delta-scale*(est16-d32))<1e-8
        trace.append({"case":cid,"rows":case["rows"],"row_ratio":scale,"development_interpolated_delta":est16-d32,
          "frozen_target_delta_cycles":delta,"observed_target_delta_cycles":a-b,"frozen_difference_pct":100*delta/max(model["16"]["fused"],model["32"]["fused"]),
          "measured_difference_pct":100*(a-b)/max(a,b),"mechanism_identifiability":"No 2-row q16 development observation and no decomposition cadence for different row counts at identical queue capacity."})
    save(OUT/"SHORT_LN_TRANSFER.json",{"dev_rows":devcase["rows"],"dev_raw_cycles":{"15":d15,"17":d17,"32":d32},
      "dev_q16_inverse_capacity_pred":est16,"actual_new_target":trace,"diagnosis":"The frozen rule multiplies the entire service difference by row count. The target resource minus scaled development resource contributed zero. The evidence does not independently identify the share from odd-to-even-capacity interpolation versus one-time startup/drain effects."})
    summary=list(dict.fromkeys([base["stronger_sim_only"],"sim_family","fused"]))
    mtable="\n".join(f"| {LABEL[m]} | {groups['all'][m]['mape']:.3f}% | {groups['blind'][m]['mape']:.3f}% | {groups['blind'][m]['p95']:.3f}% | {rank['all'][m]['correct']}/440 | {rank['blind'][m]['correct']}/132 |" for m in ("pure","two_anchor_fused","sim_nearest","sim_linear","sim_inverse","sim_upper","sim_family","fused","no_entry","no_reuse"))
    ftable="\n".join(f"| {j['case']} | {j['q1']} / {j['q2']} | {float(j['gem5_difference_pct']):.4f}% | {direction[int(j['gem5'])]} | {float(j['fused_difference_pct']):.4f}% | {direction[int(j['fused'])]} |" for j in failures[:20])
    if not ftable:ftable="| 全部正确 | — | — | — | — | — |"
    pair=next(z for z in raw("PROJECTED_PAIRS.csv") if z["q1"]=="32" and z["q2"]=="48")
    target_table="\n".join(f"| {q} | {projected[str(q)]['gem5']:,} | {projected[str(q)]['gem5']/2e6:.5f} | {projected[str(q)]['fused']/2e6:.5f} | {audit['effective_cpu_config_sha256'][str(q)]} |" for q in LOCK["sq"])
    et=scores["entry"];readcost=cost["if_old_validation_sweep_billed_entirely_to_one_new_window"]
    text=f"""# P4 · Walker 139 的 CPU 边界验证与解析消融

**验收**。总体 MAPE 为 {groups["all"]["fused"]["mape"]:.3f}%，未标定容量为 {groups["blind"]["fused"]["mape"]:.3f}%。440 对区段判对 {rank["all"]["fused"]["correct"]} 对，累计时延的 10 对判对 {rank["projected"]["fused"]["correct"]} 对。相同双核、含准备与标定的墙钟比为 {cost["speedup"]:.2f} 倍。精度、全部排序、等质量十倍三项分别{decision(scores["accuracy_pass"])}、{decision(scores["direction_pass"])}、{decision(cost["at_registered_quality"])}。

**解析层的增量**。四种通用仿真点外推中，误差最低的是「{LABEL[base["stronger_sim_only"]]}」。未标定容量上，融合相对它的平均误差改善 {base["blind_gain_pp"]:+.3f} 个百分点，独有正确配对 {base["blind_pairs_fixed"]}，独有错误配对 {base["blind_pairs_lost"]}。扩大到预先登记的按算子选规则基线，最佳简单法是「{LABEL[challenge["best"]]}」。与之相比，误差改善 {challenge["blind_gain_pp"]:+.3f} 个百分点，融合独有判对 {challenge["fusion_only_correct"]} 对，简化法独有判对 {challenge["alternative_only_correct"]} 对。强对照增益验收{decision(challenge["pass"])}。

## 为何需要这组对照

开发种子 106 的完整连续客体只在 4／32 项各跑一次。两种规模的 LayerNorm 另在 12、15、17、47、49 项运行同一客体的头两个真实区段，检查使用有限写队列时的饱和边界。7 次 gem5 共取得 18 个开发标定区段。44 个留出区段共享同一目标程序，独立 Walker 场景数为 1。按算子选规则使用同样的 18 点和上一轮发现的两类响应形态，利用行数与队列容量倒数做简单换算。它省去了完整 Concorde 的指令依赖分析、缓存重放与有限队列求解。所有方法在 Walker 的 8／16／48 项上均没有新开发时延标签。每次预测先锁定源文件、输入和结果，再运行独立直接仿真。

融合运行 Concorde 的依赖、资源及存储队列计算，共享每段的指令和地址分析，再为容量求解剩余成本。归一化在相邻代表容量间按容量倒数插值，以目标与开发的解析资源差修正。广播保留原两标定点的解析容量形状。软件质量、算子实现、方案状态和 1% 同速带按冻结规则执行。

完整融合与「归一化倒数插值、乘法取较高档」在 **{k}/220 点完全相同**。34 个完整归一化的 170 点、2 个短归一化的 10 点和 6 个完整乘法的 30 点全部一致。其余 10 个短乘法点中 8 个一致，两个差异只出现在 4 项，分别是 10.5 和 17.5 个周期。132 个未标定点全部逐点相同，440 个区段配对和 10 个累计配对的预测判定也全部相同。全部区段的目标解析资源项与按行数换算的开发资源项之差均为零。在本次采用同类行布局、对齐方式和预热规则的采样中，大部分解析修正相消。精度或原始加速单独不足以证明完整 Concorde 的必要性。[逐点复算](../../derived/AUDIT.json)

| 方法 | 总体 MAPE | 未标定 MAPE | 未标定 P95 | 全部排序 | 未标定排序 |
|---|---:|---:|---:|---:|---:|
{mtable}

四类区段分别等权再平均，完整融合为 {audit["balanced_four_family_mape"]["fused"]:.3f}%，按算子简单规则为 {audit["balanced_four_family_mape"]["sim_family"]:.3f}%。区段级 MAPE 对每个真实区段和容量给相同权重，完整归一化占 34/44。

相对于原始 Concorde，本工程保留 B+R−H 资源和依赖计算，配合本地 x86 解码、动态地址、写队列与入口暴露建模。开发代表区段的 gem5 剩余成本迁移、本轮五个相邻容量探针和跨配置解析复用属于项目改动。新增拟合系数为 0。原作者完整实现与运行环境、原仿真后端及私有参考标签仍缺。本轮独立参考为本地 gem5 v24.1.0.2 的 x86 SE 乱序核。[Concorde 已验证改动与原件状态](../../../20261128-wm-chiplet-p4-concorde-continuous-supply/MODEL_CHANGES_AND_RESULTS.md)

相同新输入上，原两点融合为 {groups["all"]["two_anchor_fused"]["mape"]:.3f}% 和 {rank["all"]["two_anchor_fused"]["correct"]}/440 对，加入五个 LayerNorm 开发探针后为 {groups["all"]["fused"]["mape"]:.3f}% 和 {rank["all"]["fused"]["correct"]}/440 对。接受相同新增探针的按算子简单规则也能给出全部相同的配置判定。这项变化可归因于采用更接近边界的开发详细参考和相应的迁移方法。在主窗口固定的入口初态上，关闭入口项的结果与完整融合数值一致，入口机制的区分力由单独配对验证。

轨迹独立性与 CPU 工作变化另做复核。对照上一轮种子 137 的相同事件、行数和容量，44 个区段中有 {audit["primary_target_data_sha_differs_from_old_seed137"]} 个第一输入张量的字节摘要发生变化。gem5 共配到 {audit["retrospective_cycles_across_real_seeds"]["matched_points"]} 个点，其中 {audit["retrospective_cycles_across_real_seeds"]["identical_target_cycles"]} 个周期完全相同，最大绝对差为 {audit["retrospective_cycles_across_real_seeds"]["maximum_absolute_cycle_difference"]} 周期。该比较在新预测及独立计时结束后进行，说明跨种子与跨微架构行为应各自核验。

## 实际的快慢与同速

两次计时调用均计入每个区段的周期，44 段的累计周期除以 2 GHz 得到目标毫秒。五档有效硬件配置只改变写队列项数，表中给出各自的哈希。测试中各档保持同一个客体、输入和缓存预热协议。

| 队列项数 | gem5 合计周期 | gem5 毫秒 | 融合毫秒 | 有效硬件 SHA-256 |
|---:|---:|---:|---:|---|
{target_table}

32 至 48 项的累计真实变化为 {float(pair["gem5_difference_pct"]):.4f}%，预测为 {float(pair["fused_difference_pct"]):.4f}%。同速定义为两档之差不超过较慢者的 1%。每对保留精确方向与带容差方向。{rank["all"]["real_ties"]} 对真实同速中判对 {rank["all"]["fused"]["ties_correct"]} 对，{440-rank["all"]["real_ties"]} 对明显快慢中判对 {rank["all"]["fused"]["material_correct"]} 对。

| 错误区段 | 队列项数 | gem5 差异 | 实际判定 | 融合差异 | 融合判定 |
|---|---|---:|---|---:|---|
{ftable}

[全部差异](../../derived/FAILED_PAIRS.csv) · [44 段、220 点](../../derived/POINTS.csv) · [440 个配对](../../derived/PAIRS.csv) · [累计配对](../../derived/PROJECTED_PAIRS.csv)

短归一化的预测来源可以逐项追到开发数据。两行开发样本在 15／17 项实测 {d15:,}／{d17:,} 周期，插到 16 项得到 {est16:,.2f}。相对 32 项的 {d32:,} 周期，预计节省 {est16-d32:.2f} 周期。整个差额乘行数比例后，三行及四行分别预测节省 {trace[0]["frozen_target_delta_cycles"]:.2f}、{trace[1]["frozen_target_delta_cycles"]:.2f} 周期，实际分别节省 {trace[0]["observed_target_delta_cycles"]}、{trace[1]["observed_target_delta_cycles"]} 周期。可以定位到插值后按行迁移这一环节。上一轮同一三行客体在 16／32 项的两次观测都记录到物理队列满 231 周期、写回执时延中位数 2 周期。该观测属于种子 137，本次种子 139 同一对区段的参考周期再次得到核对。[历史队列探针](../../../20261129-wm-chiplet-cpu-fusion-efficiency/derived/SHORT_LN_DIAGNOSIS.json)要区分邻档插值误差与一次性启动、排空成本，仍需相同行数和队列的独立测量。[误差分解](../../derived/SHORT_LN_TRANSFER.json)

{row_note} [既有日志的逐行复核](../../derived/ARCHIVED_ROW_MARKERS.json)

## 入口与跨配置复用

在同一段 12 行真实乘法上，只改变启动参数布局，保持指令和真实输入不变。同一行缓存入口的 4／32 项实测 {et["shared"]["cycles_4_32"]} 周期，跨行的实测 {et["split"]["cycles_4_32"]} 周期。保留目标入口项时，分别预测{direction[et["shared"]["fused"]["direction"]]}、{direction[et["split"]["fused"]["direction"]]}。只移除这一个目标项时，预测{direction[et["shared"]["target_term_off"]["direction"]]}、{direction[et["split"]["target_term_off"]["direction"]]}。独立比较说明一次性栈写条件对该区段的作用。未证明完整解析引擎对所有受测区段均不可替代。

跨配置共享不可变分析消耗 {reuse["on"]:.2f} 秒，逐档重建耗时 {reuse["off"]:.2f} 秒，共 {reuse["factor"]:.2f} 倍。220 点的预测、各对照和中间项逐项完全一致。摊到整条融合路线，复用本身给出 {reuse["whole_route_factor"]:.3f} 倍。[入口原始参考](../../derived/ENTRY_REFERENCE.json) · [关闭复用](../../derived/BENCH_noreuse.json)

## 总成本、预算与缺口

直接 gem5 共 {routes["direct_gem5"]:.2f} 秒，融合共 {full_cost:.2f} 秒，给同样标定点的简单规则共 {routes["simulation_only"]:.2f} 秒。相同标定预算下，加入完整融合多花 {cost["additional_fusion_wall_over_equal_observation_rule_s"]:.2f} 秒。两条路线都计入新轨迹准备、功能验证和客体构建。融合还计入开发轨迹和原始配对、历史追踪与系数标定、边界诊断、7 次开发 gem5（本轮 {cost["calibration_batch_s"]:.2f} 秒）、模型重建、复用求解和封存。若把启发边界策略的上一轮完整盲测与其准备共 {cost["previous_full_validation_sweep_and_preparation_s"]:.2f} 秒也全部计入这一个新窗口，总计 {readcost["fusion_wall_s"]:.2f} 秒，时间比为 {readcost["ratio"]:.2f} 倍。按相同口径给简单规则计费为 {readcost["type_rule_wall_s"]:.2f} 秒。此处的历史筛查没有重复计入本轮开发探针。本轮验证专用的独立入口、关闭复用、计分等逐项列在成本账本。人工研发时间和 GPU 活跃内核秒数未计量。[成本明细](../../derived/COSTS.json)

运行使用 1 次离线 H100 采集、7/7 次开发 gem5、5/5 次独立完整 gem5、4/4 次入口控制、2/2 次结构求解扫描与 2 次零周期解码，线程固定于 27、28 号逻辑 CPU。该实验证据覆盖单核 FP32 下这 44 个真实算子区段。完整 CPU 控制流、Xeon 芯片实测误差、NPU/RTL、其他两类 WM 和全系统效率须由相应独立参考验证。

## 复现与下一步

本目录的 [命令](../../commands.log)、[分项墙钟](../../cost_ledger.csv)、[原始 gem5](../../raw/P4) 与 [预测封存](../../derived/FORECAST_SEAL.json) 可追溯每个测量。Git 提交及补丁查询均返回错误，原始信息保存在 environment，归档由文件 SHA-256 固定。[六页消融图](../../derived/CPU_ABLATION_CN.pdf)

先核对短归一化从两行迁移到三、四行时，一次性排空和逐行稳态各占多少。下一份留出先按功能轨迹核对算子形状、动态指令和访存地址的工作集或写入突发确有变化，再冻结同预算盲测。对于行布局或缓存状态确有改变的真实区段，逐项检验简单规则与物理模型给出的预测。已经配对验证的局部入口规则可用于对应的适用条件。三层融合 DSE 的整机精度和对仿真、RTL 的等质量效率在 P6/P8 验收。
"""
    (folder/"PHASE_REPORT.md").write_text(text)
    findings=f"""# Walker 139 · CPU 独立验证

新场景四步中有一次首次规划、三次自然重规划。44 个真实区段的 220 个周期参考与全部封存预测已完成独立配对。全点 MAPE 为 {groups['all']['fused']['mape']:.3f}%，未标定容量为 {groups['blind']['fused']['mape']:.3f}%。逐区段排序 {rank['all']['fused']['correct']}/440，区段累计排序 {rank['projected']['fused']['correct']}/10。两条固定宿主 CPU 上的直接 gem5 为 {routes['direct_gem5']:.2f} 秒，含轨迹、标定与模型准备的融合为 {full_cost:.2f} 秒。等质量 10 倍目标{decision(cost['at_registered_quality'])}。

同标定点的按算子简单规则与融合在 132 个未标定点上逐点相同，在所有 440 个区段配对和 10 个累计配对上判定相同。两种入口栈布局的实测分别为 {et['shared']['cycles_4_32']}、{et['split']['cycles_4_32']} 周期。应按实际能区分两种预测的布局与机制评估解析层的增量。

| 原始证据与复算 | 文件 |
|---|---|
| 本轮目标和有限预算 | [ROUND_LOCK.json](configs/ROUND_LOCK.json) |
| 轨迹、44 个区段和功能核对 | [P2 报告](phases/P2/PHASE_REPORT.md) |
| 五档硬件哈希、目标时间、实际误判和下一步 | [P4 报告](phases/P4/PHASE_REPORT.md) |
| 全部模型消融及计费边界 | [六页实验图](derived/CPU_ABLATION_CN.pdf) |
| 配对数据与独立复算 | [220 点](derived/POINTS.csv) · [440 对](derived/PAIRS.csv) · [独立核验](derived/AUDIT.json) |
| 执行命令、原始参考和预算消耗 | [命令](commands.log) · [gem5 原始日志](raw/P4) · [账本](cost_ledger.csv) · [计费口径](derived/COSTS.json) |
"""
    (R/"FIRST_DELIVERY.md").write_text(findings)
if __name__=="__main__":run()

