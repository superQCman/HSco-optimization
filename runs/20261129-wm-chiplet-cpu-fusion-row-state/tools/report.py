"""Translate checked results to the project delivery template and phase evidence schema."""
import jsonschema
from ctx import *
from trajectory import ev
from figures import LABEL,FAM
def main():
    s=read(OUT/"SCORES.json");cost=read(OUT/"COSTS.json");audit=read(OUT/"AUDIT.json")
    g=s["groups"];rank=s["rank"];routes=cost["routes_s"];p=cost["processing_s"];z=s["analytical_challenge"]
    from boundary import diagnose
    boundary=diagnose();save(OUT/"NEW_BOUNDARY_DIAGNOSIS.json",boundary)
    best=z["best"];f="fused";rd=cost["including_both_previous_campaigns_ratio"]
    def verdict(v):return "通过" if v else "未通过"
    checks=[("CPU_MAPE",s["accuracy_pass"],"SCORES.json","总体、归一化、广播以及三个全留出容量各组 MAPE 门槛。"),("ALL_RANKS",s["direction_pass"],"SCORES.json","每个区段的 990 对及累计 15 对，1% 同速带。"),("COLD_TENFOLD",cost["at_quality_speed_pass"],"COSTS.json","两条相同通道，轨迹、原始训练和开发标定全部计费。"),("ENTRY_PAIR",s["entry_pass"],"ENTRY_REFERENCE.json","同一真实 12 行广播的两种栈布局及 4／32 项。"),("REUSE",p["identical"]==396,"BENCH_noreuse.json","去除跨容量复用后，每个单元的预测均一致。"),("STRONG_SIM_ONLY",s["unique_analytic_benefit_in_full_budget_window"],"SCORES.json","对比能看到完全相同开发标定点的最佳简单规则。")]
    gates=[{"id":k,"result":"pass" if v else "fail","evidence":[ev(OUT/file,desc)]} for k,v,file,desc in checks]
    if not s["direction_pass"]:
        failures=s["misranked_by_family_and_pair"]
        focus="、".join(f"{FAM[k[0]]} 的 {k[1]} 项（{count} 对）" for k,count in failures[:3])
        next_step="逐个核对"+focus+"的误判，在独立开发输入上检验同一容量的缓存初态、地址组和队列接受时机。冻结下一份留出前保留全部反例。"
    elif not cost["at_quality_speed_pass"]:
        next_step="压缩开发标定或离线输入分析的实测成本，在相同质量条件下复核十倍冷启动效率。"
    elif not s["unique_analytic_benefit_in_full_budget_window"]:
        next_step="固定真正未见的访存布局或输入几何、限制每类详细标定次数，再比较按算子规则与解析模型的泛化收益。"
    else:next_step="用另一种真实 CPU 算子或不同微架构核验可迁移性，并将已验收部分接回 CPU／NPU 事件模型。"
    claims=[{"claim":title,"status":"supported" if val else "not_observed","evidence_ids":[key]} for key,val,title in [(k,v,desc) for k,v,_,desc in checks]]
    doc={"schema_version":"1.0","phase":"P4","run_id":R.name,"scope":"TD-MPC2＋AdaReP 在 Walker 151 中显式投影至 x86 的 66 个归一化及广播区段。","status":"passed" if all(v for _,v,_,_ in checks) else "partial","gates":gates,"science_claims":claims,"blockers":[desc for _,v,_,desc in checks if not v],"costs":{"wall_time_s":routes["fused_cold"],"architectural_runs":62,"rtl_runs":0,"synthesis_runs":0},"next_steps":[next_step,"将通过独立验证的局部机制纳入三层 DSE 的配置初筛和选择性复核。"]}
    jsonschema.validate(doc,read(P3/"configs/task_pack/schemas/phase_status.schema.json"))
    phase_file=R/"phases/P4/phase_status.json"
    if phase_file.exists():
        assert read(phase_file)==read(R/"closeout/phase_status.json")
        newer=phase_file.with_suffix(".next.json");save(newer,doc);newer.replace(phase_file)
    else:save(phase_file,doc)
    points=list(csv.DictReader((OUT/"PAIRS.csv").open()))
    with (OUT/"FAILED_PAIRS.csv").open("x",newline="") as out:
        w=csv.DictWriter(out,fieldnames=points[0]);w.writeheader();w.writerows(x for x in points if x["fused"]!=x["gem5"])
    ms=("pure","sim_inverse","sim_linear","sim_nearest","sim_upper","sim_family","two_point_family","two_anchor_fused","row_scaled","without_exact16","no_entry","no_reuse","fused")
    table="\n".join(f"| {LABEL[m]} | {g['all'][m]['mape']:.3f}% | {g['blind'][m]['mape']:.3f}% | {g['blind'][m]['p95']:.3f}% | {rank['all'][m]['correct']}/990 | {rank['blind'][m]['correct']}/198 | {rank['projected'][m]['correct']}/15 |" for m in ms)
    famtable="\n".join(f"| {FAM[k]} | {g[k]['n']} | {g[k][f]['mape']:.3f}% | {g['blind_'+k][f]['mape']:.3f}% | {g['blind_'+k][best]['mape']:.3f}% | {g[k][f]['p95']:.3f}% | {g[k][f]['max']:.3f}% |" for k in FAM)
    win=s["projected_cycles"];wt="\n".join(f"| {q} | {win[str(q)]['gem5']:,} | {win[str(q)][f]:,.1f} | {win[str(q)]['gem5']/2e6:.4f} | {win[str(q)][f]/2e6:.4f} |" for q in LOCK["sq"])
    factor=read(OUT/"ROW_FACTORIAL.json")["partitions"];ft="\n".join(f"| {v['n']} | {v['actual_gain']} | {v['legacy_gain']:.2f} | {v['interpolation_error']:+.2f} | {v['length_error']:+.2f} |" for v in factor)
    eq=s["identical_to_fusion"][best];es=s["entry"]
    terms=read(OUT/"SEALED_RESOURCE_ATTRIBUTION.json")["groups"];zero=sum(v["exact_zero"] for v in terms.values())
    count=cost["budget_actual"];actual=read(P2/"151/identity.json");mem=s["novel_geometry"]
    mis="、".join(f"{FAM[k[0]]} {k[1]} 项 {v} 对" for k,v in s["misranked_by_family_and_pair"]) or "全部判对"
    file=R/"phases/P4/PHASE_REPORT.md";body=f"""# P4 · 新 Walker CPU 窗口与解析模型消融

## 实际完成

在 TD-MPC2＋AdaReP 真实 Walker 151 上，将 66 个源算子区段投影至同一 x86 客体，用 6 档写队列容量预测 396 个目标时延。每档直接启动一次 gem5 v24.1.0.2 的 O3 模型，参考周期范围和仿真配置逐段检查。开发来自独立 Walker 149。8、24、48 项在本轮所有 Walker 开发时延中完全留出。8 和 48 项曾用于更早的 Walker 137／139 研究，24 项是这组候选中新加的 Walker 全窗档。16 项作为已标定容量，同时单列移除其开发数值的预测。预测及简单对照均在直接参考开始前封存。

融合总体 MAPE **{g['all'][f]['mape']:.3f}%**，未标定容量 **{g['blind'][f]['mape']:.3f}%**。逐区段判对 **{rank['all'][f]['correct']}/990**，其中真实同速 **{rank['all'][f]['ties_correct']}/{rank['all']['real_ties']}**，明显快慢 **{rank['all'][f]['material_correct']}/{990-rank['all']['real_ties']}**。累计 66 段的容量比较 **{rank['projected'][f]['correct']}/15**。5% 精度、全排序和等质量冷启动十倍三项分别{verdict(s['accuracy_pass'])}、{verdict(s['direction_pass'])}、{verdict(cost['at_quality_speed_pass'])}。

## 解析模型贡献及其条件

完整融合复用每段指令依赖和访存分析，为每个写队列容量重算受影响的周期。归一化使用开发侧相同行数的实测代表，按邻近容量倒数插值，并加上真实目标与开发之间的解析资源差。广播沿用有限写队列的解析响应。一次性入口栈写按实际栈地址和缓存行处理。本轮新拟合系数为零。所复用的早期三个系数和 32 项训练参考均计费。 本地实现沿用 Concorde 的指令依赖与资源界。基于目标 ELF 布局的访存重放、有限队列和入口项、用开发 gem5 残差迁移、按实测行数匹配及跨配置复用均为本项目适配。作者完整模型源码、原仿真器和私有实验标签仍缺，本文使用本地公开 gem5 的 x86 O3 参考。[既有 Concorde 验证与作者制品状态](../../../../WM_CHIPLET_DSE_PLAN_CN.md)

同标定预算下，未标定容量误差最低的简单对照为「{LABEL[best]}」。融合相对它的平均误差改善 **{z['blind_gain_pp']:+.4f} 个百分点**，盲测容量配对中融合独有正确 **{z['fusion_only_correct']}** 对，简单法独有正确 **{z['alternative_only_correct']}** 对。相对这一基线的预设增益门槛{verdict(z['pass'])}。对全部简单方法再检查，相同未见时延和所有选型判断可由「{'、'.join(LABEL[m] for m in s['alternative_matching_blind_values_and_all_selections']) or '无'}」给出，本窗完整解析的独有增益{verdict(s['unique_analytic_benefit_in_full_budget_window'])}。396 个数值预测中，{eq['points_exact']} 个完全相同，198 个未标定数值中 {eq['blind_exact']} 个完全相同。两种方法在 990 个区段配对中给出 {eq['same_roi_labels']} 个相同判断，在 15 个累计配对中给出 {eq['same_window_labels']} 个相同判断。

在 {zero}/396 个点上，目标区段的解析资源周期减去按行数调整的开发区段资源周期恰好为零。24 行算子的访存确实有别于旧窗口，但在这轮标定里已经有相同行数和放置方式的真实开发样本，所以解析修正相消。全预算的两条路线只在 4 项写队列下两个短广播预测上相差 10.5 和 17.5 周期。在仅保留 4／32 项时，两种预测确有差异，表中单列该消融以检验这些差异是否有助于泛化。[封存结构项分解](../../derived/SEALED_RESOURCE_ATTRIBUTION.json)

| 方法 | 总体 MAPE | 未标定 MAPE | 未标定 P95 | 全部排序 | 两端均未标定的排序 | 累计排序 |
|---|---:|---:|---:|---:|---:|---:|
{table}

同一份客体在常规入口预热状态下，两次栈写都命中。完整融合和关闭入口项的 396 个预测中有 {s['identical_to_fusion']['no_entry']['points_exact']} 个完全相同。在独立的 12 行真实广播对照中，同一缓存行布局的 4／32 项实测 {es['shared']['cycles_4_32'][0]:,}／{es['shared']['cycles_4_32'][1]:,} 周期；跨行布局的对应实测 {es['split']['cycles_4_32'][0]:,}／{es['split']['cycles_4_32'][1]:,} 周期。融合的两种布局判断{verdict(s['entry_pass'])}。去掉目标入口项会得到同一预测，无法同时识别两种情形。[入口证据](../../derived/ENTRY_REFERENCE.json)

| 算子区段 | 预测个数 | 融合 MAPE | 未标定融合 | 未标定最佳简单法 | 融合 P95 | 融合最大误差 |
|---|---:|---:|---:|---:|---:|---:|
{famtable}

各几何等权的融合 MAPE 为 {s['equal_family_mean_mape'][f]:.3f}%。新旧区段分别判对 {rank['new_22'][f]['correct']}/{rank['new_22']['pairs']} 与 {rank['core_44'][f]['correct']}/{rank['core_44']['pairs']}。保留原 44 段及原五档容量时判对 {rank['old_44_five_q'][f]['correct']}/440。全部误判分布为 {mis}。[可复算逐对结果](../../derived/PAIRS.csv)

## 为何修正旧模型

固定开发侧第一份 24 行真实归一化输入、代码与地址，只改写行数和写队列容量，在 44 个对照中核对输出。旧算法在两行上用 15／17 项猜 16 项，再按行数比例放大收益。表中后两项的和等于旧预测减实测，单位为目标周期。被动探针从已提交的行调用划分每段，两遍调用的分段周期加总与独立区段总数一致。

| 行数 | 16→32 项实际节省 | 旧预测 | 由插值多估 | 由行数换算多估 |
|---:|---:|---:|---:|---:|
{ft}

新增的 22 个源事件各有 24 行，输入为 48 KiB，目标 L1D 为 32 KiB。预先计算的 22 组目标缓存访问计数均有别于旧窗口。五个相同容量下的 110 个新实测周期中，{mem['new_timing_values_absent_in_previous_same_capacity']} 个从未在上一窗口的同容量区段出现。[结构对照](../../derived/MEMORY_NOVELTY.json)

开发侧同一 24 行输入在 23／25 项分别为 {boundary["registered_labels_24row_development"][23]:,}／{boundary["registered_labels_24row_development"][25]:,} 周期，邻档差 {boundary["neighbor_spread_pct"]:.2f}%。按预设倒数插值得到 24 项 {boundary["inverse24_estimate"]:,.1f} 周期，预测 16→24 项节省 {boundary["predicted_gain_16_to_24_pct"]:.3f}%。22 个新目标区段实测节省范围为 {boundary["min_actual_effect_pct"]:.3f}% 至 {boundary["max_actual_effect_pct"]:.3f}%，上述单对容量误判 {boundary["heldout_errors_16_24"]}/22。开发两档提交的指令数、加载与存储相同。全客体（含预热）IEW 的 LSQ 满事件为 77,524／6,706，说明相邻容量的队列行为已有明显变化。计数作用域覆盖整份客体，精确到计时段内哪个流水级贡献多少周期仍待定位。[边界诊断与原始计数](../../derived/NEW_BOUNDARY_DIAGNOSIS.json)

## 候选配置的可复算差异

6 档配置只改变写队列条目数。目标频率 2 GHz，同速阈值取较慢目标的 1%。表中为所选区段的累计执行时间。每个区段均有两次行计算；源轨迹的 CPU 控制间隙、NPU、DMA 和端到端回合耗时在本轮范围之外。

| SQ 条目 | gem5 周期 | 融合周期 | gem5 毫秒 | 融合毫秒 |
|---:|---:|---:|---:|---:|
{wt}

## 动态性、命令与成本

Walker 151 的八个连续环境步包括一次初始规划和七次自然重规划，逐位复核两遍行动、观测、奖励及控制状态。冻结的步 {actual['selected_plans'][0]} 和 {actual['selected_plans'][1]} 提供所选区段。此次没有观察到语义复用。[轨迹报告](../P2/PHASE_REPORT.md)

两条相同 CPU 通道上的实测冷启动总墙钟为直接 gem5 **{routes['direct']:,.2f} 秒**，融合 **{routes['fused_cold']:,.2f} 秒**，同开发预算简单法 **{routes['sim_only']:,.2f} 秒**。融合增加 {cost['added_fusion_vs_simple_s']:.2f} 秒。原始时间比 **{cost['raw_speedup']:.2f} 倍**。按每个候选分别重建依赖和访存，模型处理耗时 {p['rebuild_each_q']:.2f} 秒；跨候选复用为 {p['reuse']:.2f} 秒，396 个预测单元逐项一致。把前两轮登记的完整研发和盲测也一次性计给这个窗口，保守时间比为 {rd:.2f} 倍。

开发采集和标定包括真实 GPU 采集、全部 {count['dev_stream_o3']} 个开发连续流进程（{count['dev_stream_ROI_labels']} 个定时区间）、{count['dev_factor_o3']} 个行数对照进程。目标直接仿真 {count['target_o3']} 次，入口对照 {count['entry_o3']} 次，零时钟解码 2 次。每个分支的阶段耗时、历史成本及额外验证成本见 [成本明细](../../derived/COSTS.json)。宿主频率与负载使用当时的实际状态。

## 剩余风险和下一步

{next_step} 目前证据来自一个留出 Walker 场景和两类算子，容量变化只覆盖 CPU 写队列。在重复事件及同一场景上得到的 396 个点不能算作 396 份独立工作负载。P6／P8、NPU 独立留出、另外两个 WM 及整机 RTL／PPA 成本继续单独验收。

[七页验证图](../../derived/CPU_ABLATION_CN.pdf) · [396 个原始配对](../../derived/POINTS.csv) · [逐项消融](../../derived/PAIRED_ABLATIONS.csv) · [误判明细](../../derived/FAILED_PAIRS.csv) · [独立复算](../../derived/AUDIT.json) · [所有实验命令](../../commands.log) · [参考与原始日志](../../raw/P4) · [预算与冻结条件](../../configs/ROUND_LOCK.json) · [清单](../../manifest.json)
"""
    file.write_text(body.replace("；","。"))
    save(OUT/"NEXT.json",{"minimum":next_step,"status_by_gate":{o[0]:o[1] for o in checks}})
if __name__=="__main__":main()

