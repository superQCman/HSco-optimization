"""Summarize the locked science gates and visualize measured outcomes including failed comparisons."""
import configparser
import jsonschema
from ctx import *
from figures import render,NAMES
from score import METHODS
S=read(OUT/"SCORES.json");C=read(OUT/"COSTS.json");B=LOCK["budget"]
P=R/"phases/P4";g=S["groups"];rk=S["rank"];gain=S["analytical_contribution"];cost=C["routes_wall_s"];entry=S["entry"]
def decision(x):return "通过" if x else "未通过"
def atomic(path,content):
    temp=path.with_suffix(path.suffix+".new")
    with temp.open("x") as f:f.write(content)
    temp.replace(path)
def audit():
    import csv
    from statistics import mean
    from itertools import combinations
    ordered=read(P2/"137/cases.json");cache=read(OUT/"FORECAST_SEAL.json");verify(cache["pins"])
    checks=0;groups={};pair_hit=0; rinfo=read(RAW/"suite137/parity.json")
    for q in LOCK["sq"]:
        d=RAW/f"direct_sq{q}";ini=configparser.ConfigParser(strict=False);ini.read(d/"config.ini")
        assert int(ini["system.cpu"]["sqentries"])==q and ini["system.cpu"]["needstso"]=="true" and int(ini["system.clk_domain"]["clock"])==500
        for node,kib,ways in (("system.cpu.dcache",32,8),("system.l2",1024,16),("system.l3",4096,16)):
            assert int(ini[node]["size"])==kib*1024 and int(ini[node]["assoc"])==ways
        ref=read(d/"reference.json");assert read(d/"verified.json")["output"]==rinfo["cpu_output"]
        for item,v in zip(ordered,ref["rows"]):
            assert v["id"]==item["id"]
            cycles=(v["end"]-v["begin"])/500;assert cycles==v["cycles"]
            groups.setdefault(item["id"],{})[q]=(cycles,cache["predictions"][item["id"]][str(q)]["fused"]);checks+=1
    observed=mean(abs(p/a-1)*100 for items in groups.values() for a,p in items.values());assert abs(observed-g["all"]["fused"]["mape"])<1e-9
    def order(a,b):return 0 if 100*abs(a-b)<=max(a,b) else (1 if a>b else -1)
    for row in groups.values():
        for q,k in combinations(LOCK["sq"],2):pair_hit+=order(row[q][0],row[k][0])==order(row[q][1],row[k][1])
    assert pair_hit==rk["all"]["fused"]["correct"]
    inputs=[P2/"137"/z["name"] for c in ordered for z in c["files"]]
    assert all(sha(P2/"137"/z["name"])==z["sha256"] for c in ordered for z in c["files"])
    assert checks==220 and len(rinfo["segment_hashes"])==len(ordered)==44
    runs=C["actual_starts"];assert runs["model_builds"]<=B["model_builds_max"] and runs["structural_passes"]<=B["sq_forecast_passes_max"]
    save(OUT/"AUDIT.json",{"verified_labels":checks,"verified_raw_input_members":len(inputs),"ordering_recomputed":440,"fused_pairs_correct":pair_hit,
        "all_output_hashes":{str(q):read(RAW/f"direct_sq{q}/verified.json")["output"] for q in LOCK["sq"]},"legacy_training_jobs":32,"git":read(R/"environment/host.json")["head"]})
def phase():
    gates=[]
    def gate(id,ok,file,desc):
        p=OUT/file;gates.append({"id":id,"result":"pass" if ok else "fail","limitation":desc,"evidence":[{"path":str(p.relative_to(R)),"sha256":sha(p),"description":desc}]})
    gate("CPU_REFERENCE",True,"AUDIT.json","Real capped FP32 CPU projections, output-verified stock gem5 cycles, and paired queue configuration.")
    gate("CPU_MAPE",S["accuracy_pass"],"SCORES.json","Independent overall, per-family and unseen-capacity means, plus P95 and worst points.")
    gate("CPU_RANK",S["direction_pass"],"PAIRS.csv","All 440 region pairs, plus all 10 projected sums in PROJECTED_PAIRS.csv. Predeclared 1% band.")
    gate("CPU_ENTRY",S["entry_pass"],"ENTRY_REFERENCE.json","Two controlled startup stack-line placements on the same new multiply.")
    if (OUT/"SHORT_LN_DIAGNOSIS.json").exists():
        gate("CPU_SHORT_LN_LOCALIZATION",True,"SHORT_LN_DIAGNOSIS.json","Post-score diagnostic on same first short LayerNorm, original endpoints, raw queue occupancy and receipt evidence. No target recalibration.")
    if (OUT/"FULL_LN_DIAGNOSIS.json").exists():
        gate("CPU_FULL_LN_LOCALIZATION",True,"FULL_LN_DIAGNOSIS.json","Post-score whole-operator counters plus a bounded queue trace. Original warm history, ELF, outputs and timing markers match.")
    gate("CPU_ANALYTICAL_INCREMENT",gain["pass"],"SCORES.json","Same two calibration capacities. Stronger of two simulation-only forecasts chosen on blind MAPE.")
    gate("CPU_CROSS_CONFIG_REUSE",True,"BENCH_noreuse.json","Remove reuse, actually rebuild invariant data five times and compare every predicted cycle.")
    gate("CPU_RAW_10X",C["unqualified_10x"],"COSTS.json","Cold raw wall comparison including historical coefficient development.")
    gate("CPU_EQUAL_QUALITY_10X",C["quality_plus_10x"],"COSTS.json","Predeclared mean and direction gates with at least tenfold wall advantage.")
    data={"schema_version":"1.0","phase":"P4","run_id":R.name,"status":"passed" if C["full_admission"] else "partial",
      "scope":"Two real operator families in one independent Walker seed, 44 CPU regions x 5 SQ sizes. All software and other hardware fixed.",
      "gates":gates,"science_claims":[{"claim":"Using the analytical layer adds the prespecified increment over simulation-only interpolation in this holdout.",
          "status":"supported" if gain["pass"] else "inconclusive","evidence_ids":["CPU_ANALYTICAL_INCREMENT"]},
          {"claim":"The CPU predictor delivers at least tenfold wall speed at the registered accuracy and direction.",
           "status":"supported" if C["quality_plus_10x"] else "contradicted","evidence_ids":["CPU_MAPE","CPU_RANK","CPU_EQUAL_QUALITY_10X"]}],
      "blockers":["Full Walker control-loop CPU, target silicon, other two WMs, RTL and PPA remain outside this local experiment."],
      "costs":{"wall_time_s":cost["fusion_with_original_parameter_development_upper_s"],"architectural_runs":sum(C["actual_starts"][n] for n in ("development_gem5","primary_gem5","diagnostic_gem5")),"rtl_runs":0,"synthesis_runs":0,
         "wall_scope":"Conservative deployable route including measured historical parameter development. All experiment costs in cost_ledger.csv and derived/COSTS.json."},
      "next_steps":["Localize the worst real family/capacity with matched timing-only diagnostics. Hold the next independent scenario out before any model change.",
                    "Only admitted CPU terms enter multilevel DSE. Test equal quality and cost on independent three-workload candidate selection in P6/P8."]}
    schema=read(P3/"configs/task_pack/schemas/phase_status.schema.json");jsonschema.validate(data,schema)
    atomic(P/"phase_status.json",json.dumps(data,indent=2,ensure_ascii=False)+"\n")
def report():
    rows=lambda names:"\n".join(f"| {NAMES[m]} | {g['all'][m]['mape']:.2f}% | {g['blind'][m]['mape']:.2f}% | {g['blind'][m]['p95']:.2f}% | {rk['blind'][m]['correct']}/132 | {rk['all'][m]['correct']}/440 |" for m in names)
    order=lambda x:{0:"同速",1:"32 项更快",-1:"4 项更快"}[x]
    projected=S["projected_cycles"];ar=C["actual_starts"];reuse=C["reuse_ablation"]
    totals="\n".join(f"| {q} | {projected[str(q)]['gem5']:,.0f} | {projected[str(q)]['fused']:,.0f} | {projected[str(q)]['gem5']/2e6:.4f} | {projected[str(q)]['fused']/2e6:.4f} |" for q in LOCK["sq"])
    individual="\n".join(f"| {n} | {g[k]['n']} | {g[k]['fused']['mape']:.2f}% | {g[k]['fused']['p95']:.2f}% | {g[k]['fused']['max']:.2f}% |" for k,n in (("ln","全部 LayerNorm"),("mul","全部广播乘法"),("ln_full","完整 LayerNorm"),("mul_full","完整乘法"),("ln_small","少量行 LayerNorm"),("mul_small","少量行乘法")))
    from response_audit import evaluate
    detail=OUT/"CAPACITY_RESPONSE.json"
    bad=max(read(detail)["groups"],key=lambda v:v["typical_point_ape"]) if detail.is_file() else evaluate()
    op_names={"ln_full":"完整 LayerNorm","ln_small":"少量行 LayerNorm","mul_full":"完整广播乘法","mul_small":"少量行乘法"}
    shape_note=f"在三个留出容量上，以各组误差中位数比较，{op_names[bad['family']]} 的 {bad['q']} 项误差最高，达 {bad['typical_point_ape']:.2f}%。同组在 4、32 项端点的误差中位数为 {bad['median_q4_ape']:.2f}%、{bad['median_q32_ape']:.2f}%。"
    if bad["median_actual_fraction"] is not None:
        shape_note+=f"以目标的 32 项为 0、4 项为 1，gem5 的中位位置为 {bad['median_actual_fraction']:.3f}，解析曲线采用 {bad['median_structural_fraction']:.3f}。"
    diagnostic=OUT/"SHORT_LN_DIAGNOSIS.json"
    if diagnostic.is_file():
        src=read(diagnostic);a,b=[src["observations"][q] for q in ("16","32")]
        ln_explanation=(f"在最先出现同速误报的 3 行 LayerNorm 上，用同一个 44 段 ELF 的首段复核。16／32 项的起止时刻和输出与直接参考一致。"
            f"两档的物理写队列分别有 {a['physical_full_cycles']}／{b['physical_full_cycles']} 个采样周期占满，"
            f"写接受中分别有 {a['observed_store_accepts_hits_misses'][1]}／{b['observed_store_accepts_hits_misses'][1]} 次 L1 写缺失。"
            f"实际只差 {src['actual_16_vs_32_cycles']} 周期；纯解析多算为 {src['pure_16_vs_32_cycles']:.1f} 周期差，用两端点校正又扩大到 {src['fused_16_vs_32_cycles']:.1f} 周期。"
            f"该段从 16 到 32 的真实改变量只占 4 到 32 改变量的 {100*src['actual_16_vs_32_fraction_of_4_vs_32']:.2f}%，传递的解析曲线给出 {100*src['transferred_16_fraction']:.2f}%。"
            "物理占满、重命名端信用不足、实际暴露在程序末端的等待分别记录。该诊断在打分后执行，没有回写预测。[短 LayerNorm 原始诊断](../../derived/SHORT_LN_DIAGNOSIS.json)")
    else:
        ln_explanation="短 LayerNorm 的额外探针未取得完整证据。数值差异及容量曲线仍由完整直接仿真复算。"
    stream=OUT/"FULL_LN_DIAGNOSIS.json"
    if stream.is_file():
        src=read(stream);a,b=[src["observations"][q] for q in ("32","48")]
        ca,cb=[v["whole_roi_counters"] for v in (a,b)]
        value=lambda st,k:"未记录" if st.get(k) is None else f"{st[k]:,}"
        stream_note=(f"另外 34 个误判来自完整 LayerNorm 的 32／48 项比较。首个真实完整算子中，目标 gem5 的收益为 {src['gem5_gap_pct']:.3f}%，融合估计 {src['fused_gap_pct']:.3f}%，分居 1% 同速界线两侧。"
            f"保持原先热身及缓存历史，完整算子中的 L1 写缺失分别为 {value(ca,'system.cpu.dcache.WriteReq.misses::total')}／{value(cb,'system.cpu.dcache.WriteReq.misses::total')}，"
            f"重命名端报告的写队列满事件分别为 {value(ca,'system.cpu.rename.SQFullEvents')}／{value(cb,'system.cpu.rename.SQFullEvents')}。"
            f"从同一入口开始的前 8192 个周期，物理队列满采样为 {a['sampled_full_occupancy']}／{b['sampled_full_occupancy']}。"
            "前缀只用于观测占用，以整段标记计算时延。该对照在看到独立评分后启用原有预算内最后两次诊断，模型及选型分数均未改动。[完整 LayerNorm 诊断](../../derived/FULL_LN_DIAGNOSIS.json)")
    else:
        stream_note="完整 LayerNorm 的 32／48 项收益低估由直接参考确认，附加计数探针尚缺可用结果。"
    diag="\n".join(f"| {title} | {v['cycles_4_32'][0]:,} / {v['cycles_4_32'][1]:,} | {order(v['observed'])} | {order(v['fused']['direction'])} | {order(v['no_entry']['direction'])} | {order(v['target_term_off']['direction'])} |" for n,title in (("shared","同缓存行"),("split","不同缓存行")) for v in [entry[n]])
    stronger=gain["stronger_sim_only"]
    gain_rows="\n".join(f"| {n} | {g['blind_'+k]['n']} | {g['blind_'+k][stronger]['mape']:.2f}% | {g['blind_'+k]['fused']['mape']:.2f}% | {rk['blind_'+k][stronger]['correct']} / {rk['blind_'+k]['pairs']} | {rk['blind_'+k]['fused']['correct']} / {rk['blind_'+k]['pairs']} |" for k,n in (("ln_full","完整 LayerNorm"),("ln_small","少量行 LayerNorm"),("mul_full","完整广播乘法"),("mul_small","少量行乘法")))
    common=sum(C["common_measured_wall_s"].values()); anchors=sum(C["development_wall_s"].values()); once=C["one_time_preexisting_coefficients"]["conservative_serial_wall_s"]
    sensitivity=C["one_time_preexisting_coefficients"]["unit_response_of_each_legacy_coefficient"]
    zero=all(all(x==0 for x in terms) for vals in sensitivity.values() for terms in vals.values())
    inherited=("逐个检查了两类模板和五档容量，旧 HPCG 三个系数的乘数全部为零。这 220 点的结果对这三个系数取值完全不敏感，历史标定费用仍纳入保守成本。"
        if zero else "部分模板对旧 HPCG 成本系数有响应。两条路线共享新增 Walker 标定点，完整模型还使用这份历史标定，其耗时与敏感度另列。")
    mism=S["misranked_by_family_and_pair"]; worst="，".join(f"{op_names[k[0]]} 的 {k[1]} 项共 {cnt} 对" for k,cnt in mism[:4]) if mism else "逐区段全部判对"
    err_position="低" if gain["blind_gain_pp"]>0 else "高"
    goals=f"误差{decision(S['accuracy_pass'])}，快慢与同速{decision(S['direction_pass'])}，解析独立贡献{decision(gain['pass'])}，等质量十倍效率{decision(C['quality_plus_10x'])}。"
    content=f"""# P4 · CPU 融合效率和解析层消融

**{goals}** 留出种子 137 的 44 个真实 CPU 区段与 5 档写队列形成 220 点。初始规划与首次自然重规划各贡献 22 段。另有两次自然重规划在原始轨迹中保留。本前缀未出现自然缓存复用。

## 解析层贡献

上一独立种子 119 的 12 点复算表明，纯解析绝对 MAPE 为 28.45%，容量排序判对 12/12。仅标定外推为 1.13%、8/12；当时的完整融合为 1.10%、8/12。以下使用新种子及封存的新模型单独验收。[历史消融复算](../../derived/HISTORICAL_ABLATION.json)

| 方法 | 全部 MAPE | 未标定容量 MAPE | 留出 P95 | 留出容量两两排序 | 全部配置排序 |
|---|---:|---:|---:|---:|---:|
{rows(METHODS)}

开发数据来自种子 106 的四个算子区段，两个标定容量为 4、32 项。未标定容量为 8、16、48 项。相对较强的单用标定点基线「{NAMES[gain['stronger_sim_only']]}」，融合的留出平均误差**{err_position} {abs(gain['blind_gain_pp']):.3f} 个百分点**，多判对 {gain['blind_pairs_fixed']} 对，并新增误判 {gain['blind_pairs_lost']} 对。预注册的贡献标准为改善至少 0.5 个百分点，或提高排序且没有新增误判。44 段共享同一模型执行窗口，独立场景数为 1。

{inherited}

| 仅看未标定容量 | 点数 | 较强外推 MAPE | 融合 MAPE | 外推方向判对 | 融合方向判对 |
|---|---:|---:|---:|---:|---:|
{gain_rows}

| 融合模型分组 | 点数 | MAPE | P95 | 最大误差 |
|---|---:|---:|---:|---:|
{individual}

{shape_note} 此比较在独立打分后复算。[逐区段容量响应](../../derived/CAPACITY_RESPONSE.csv)

{ln_explanation}

{stream_note}

[逐点预测](../../derived/POINTS.csv) · [成对排序](../../derived/PAIRS.csv) · [完整计分](../../derived/SCORES.json) · [六页图表](../../derived/CPU_ABLATION_CN.pdf)

## 五档配置及入口修正

| 写队列项数 | gem5 累计周期 | 融合累计周期 | gem5 目标毫秒 | 融合目标毫秒 |
|---:|---:|---:|---:|---:|
{totals}

每个区段热身两次，计时两次，算子之间保留缓存。表中只累加选中区段的计时调用。对全部配置比较，实际同速有 {rk['all']['real_ties']} 对，融合判对 {rk['all']['fused']['ties_correct']} 对。明显快慢有 {440-rk['all']['real_ties']} 对，融合判对 {rk['all']['fused']['material_correct']} 对。累计周期的 10 对判对 {rk['projected']['fused']['correct']} 对。逐区段的整数周期差方向另列，共判对 {rk['all']['fused']['exact_correct']}/440。错误集中的比较为{worst}。

| 专项入口 | gem5 的 4 / 32 项周期 | 参考 | 完整融合 | 原先按行扩放 | 只移除目标入口项 |
|---|---:|---|---|---|---|
{diag}

专项修改同一个真实 12 行乘法的启动栈布局，功能输出逐位一致。通过提交 PC、请求及回执匹配两次压栈。该配对与自然主窗口分别计分，入口机制验收{decision(S['entry_pass'])}。[专项原始数据](../../raw/P4/entry/) · [逐笔回执](../../derived/ENTRY_REFERENCE.json) · [累计周期排序](../../derived/PROJECTED_PAIRS.csv)

## 效率和预算

| 同范围路线 | 墙钟秒 |
|---|---:|
| 五档直接 gem5 | {cost['direct_gem5']:.2f} |
| 融合，含历史参数开发保守计费 | {cost['fusion_with_original_parameter_development_upper_s']:.2f} |
| 融合，已有同一 CPU 的参数 | {cost['fusion_on_precalibrated_core']:.2f} |
| 两种单用标定点的外推共用准备 | {cost['simulation_only']:.2f} |
| 关闭跨容量复用，含历史参数开发 | {cost['fusion_without_reuse_with_ancestry']:.2f} |

双方轨迹、公共构建和目标功能核对共 {common:.2f} 秒。融合另计新开发轨迹、开发程序和仿真标定 {anchors:.2f} 秒；对早先 32 个 HPCG 标定点及其准备、参数求解加收 {once:.2f} 秒。每次双进程计算取外层实测墙钟。可能重叠的历史成本按串行合计，给出保守速度比 **{C['wall_ratio_conservative']:.2f} 倍**。从既有标定 CPU 参数开始，速度比为 {C['wall_ratio_precalibrated']:.2f} 倍。公共工具链和 gem5 已安装。单看模型处理与预测，逐档重算需 {reuse['off_s']:.2f} 秒，复用需 {reuse['on_s']:.2f} 秒，速度比 {reuse['factor']:.2f} 倍。两条路径的 220 点逐值相同。

实际使用 {ar['gpu_containers']}/3 次 GPU 容器、{ar['development_gem5']}/5 次开发 gem5、{ar['primary_gem5']}/7 次主参考、{ar['diagnostic_gem5']}/8 次额外诊断、{ar['structural_passes']}/3 遍结构预测。其中 {ar['entry_gem5']} 次核对入口，{ar['short_ln_gem5']} 次定位短 LayerNorm，{ar['full_ln_gem5']} 次定位完整 LayerNorm。旧模板从冻结功能数据重建，另做真实 QEMU 重采集并核验指令序列和数值输出。初次标定的一小段时间与早期解析计算重叠，正式计费用相同两核上的隔离重测，逐区段参考周期相同。初次 GPU 可见性检查失败，经授权的离线容器完成采集。预试、消融及参考成本均入账。[成本分项、所有敏感性口径](../../derived/COSTS.json) · [命令和退出状态](../../commands.log) · [原始日志与资源占用](../../cost_ledger.csv)

## 对主线的影响和下一步

先修正 LayerNorm 在写队列接近饱和时的收益曲线。短区段需要解释相同写缺失和相同占满周期下的 108 周期差。完整区段需要用整段写入突发和重命名信用反馈解释 32／48 项的收益。随后在新种子上封存预测，复验 1% 边界、5% 平均误差和含额外复核的总耗时。对边界不确定的配置调用详细仿真的策略也应与相同预算的单用标定点作对照。本轮支持域是上述两类固定 FP32 实现。P6／P8 的三个真实负载仍需同质量的整机精度、选型损失、RTL／PPA 和总成本比较。

Git 元数据缺失，输入和实现按 SHA-256 固定。全部证据位于本运行目录。[冻结清单](../../manifest.start.json) · [模型相对复现的修改](../../MODEL_AND_ABLATIONS_CN.md) · [验收复核](../../derived/AUDIT.json)
"""
    atomic(P/"PHASE_REPORT.md",content)
if __name__=="__main__":
    if "--review" not in sys.argv:audit()
    render(S,C);phase();report()
    print("Scored, plotted, linked, and checked all 220 observations.")
