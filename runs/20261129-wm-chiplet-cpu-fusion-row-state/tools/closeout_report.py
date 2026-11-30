"""Publish only the measurements available at the user-requested pause."""
import cairo
import jsonschema
from ctx import *
from figures import LABEL,FAM,W,H,INK,MUTED,TEAL,BLUE,GOLD,SOFT,header,footer,text,fill
from trajectory import ev
from closeout import C
def main():
    s=read(C/"STATUS.json");g=s["mape_percent"];r=s["rank_observed"];co=s["cost"];n=s["mid24_pair"]
    allm=g["all_observed"];un=g["unseen_observed"];full="fused"
    methods=("pure","row_scaled","two_anchor_fused","two_point_family","sim_inverse","sim_linear","sim_nearest","sim_upper","sim_family","without_exact16","no_entry","fused")
    tbl="\n".join(f"| {LABEL[m]} | {allm[m]:.3f}% | {un[m]:.3f}% | {r[m]}/{r['n']} |" for m in methods)
    coverage=s["coverage"];avail={4:"完成",8:"完成",16:"进程已挂起",24:"进程已挂起",32:"未启动",48:"未启动"}
    cov="\n".join(f"| {q} | {avail[q]} | {coverage[str(q)]['verified'] if coverage[str(q)]['verified'] is not None else '—'} / 66 |" for q in LOCK["sq"])
    pts=list(csv.DictReader((C/"POINTS.csv").open()));cases=read(P2/"151/cases.json");by={(v["case"],int(v["sq"])):v for v in pts}
    def table(c,headers,xs,rows,initial=177,spacing=36):
        for j,(x,h) in enumerate(zip(xs,headers)):text(c,x,initial,TEAL,15,h,bold=True,width=(xs+[1080])[j+1]-x-7)
        for i,data in enumerate(rows):
            y=initial+spacing*(i+1)
            if i%2==0:fill(c,50,y-spacing*.68,1018,spacing,SOFT)
            for j,(x,v) in enumerate(zip(xs,data)):text(c,x,y,INK,15,str(v),bold=data[0]==LABEL["fused"],width=(xs+[1080])[j+1]-x-7)
    def overview(c):
        header(c,"CPU P4 · Walker 151 · 暂停快照","已核对的误差与排序","开发 Walker 149；目标 Walker 151。这里只统计时钟边界及对应输出都已核对的 258 个区段与容量组合。")
        table(c,["方法","已核对点 MAPE","未标定已核对点 MAPE","已核对区段排序"],[55,397,633,894],[[LABEL[m],f"{allm[m]:.3f}%",f"{un[m]:.3f}%",f"{r[m]}/{r['n']}"] for m in methods],165,33)
        text(c,54,600,MUTED,15,"4／8 项各有 66 段，16／24 项各有 63 段。32／48 项尚未启动。完整六档速度比待实测。")
        footer(c,"1 / 4","closeout/POINTS.csv · closeout/PAIRS.csv")
    def boundary(c):
        header(c,"CPU P4 · 写队列容量对照","24 行归一化的 22 个同速误判","相同真实输入、固定代码与地址。目标独立窗口同时保留此前短归一化和完整 512 行归一化。")
        f=read(OUT/"ROW_FACTORIAL.json")["partitions"]
        table(c,["开发输入行数","16→32 项实测节省","旧法预测节省","容量插值误差","按行换算误差"],[54,300,536,742,926],[[v["n"],v["actual_gain"],f"{v['legacy_gain']:.1f}",f"{v['interpolation_error']:+.1f}",f"{v['length_error']:+.1f}"] for v in f],185,49)
        text(c,54,448,INK,19,f"开发测得 23／25 项为 {n['neighbor_development_cycles_23_25'][0]:,}／{n['neighbor_development_cycles_23_25'][1]:,} 周期。")
        text(c,54,493,INK,18,f"封存预测认为 16→24 项只节省 {n['fused_pct']:.3f}%。22 段实测节省 {n['ref_pct_range'][0]:.3f}% 至 {n['ref_pct_range'][1]:.3f}%。")
        text(c,54,541,MUTED,16,"1% 同速带将这两者分到不同类别。两邻档的耗时不足以可靠判断中间容量的排序。")
        footer(c,"2 / 4","ROW_FACTORIAL.json · PAIRS.csv · 开发单位为目标周期")
    def heat(c,step,page):
        header(c,f"CPU P4 · 规划步 {step}","已取得的逐区段误差","每个格子为融合相对 gem5 的带符号误差（%）。蓝色低估，橙色高估。空缺表示尚无完成核验的参考。")
        subset=[z for z in cases if z["step"]==step]
        for j,part in enumerate([subset[:17],subset[17:]]):
            xx=52+526*j
            for k,q in enumerate(LOCK["sq"]):text(c,xx+124+63*k,174,MUTED,14,q,"center")
            for i,v in enumerate(part):
                y=184+24*i;text(c,xx,y+14,INK,12,f"{v['event']} · "+("LN" if v["family"].startswith("ln") else "乘")+str(v["rows"]),width=91)
                for k,q in enumerate(LOCK["sq"]):
                    item=by.get((v["id"],q));xp=xx+95+63*k
                    if item is None:color=SOFT;val="—"
                    else:
                        z=100*(float(item["fused"])/int(item["gem5"])-1);a=min(abs(z)/5,1);hue=(.38,.65,.86) if z<0 else (.94,.55,.34)
                        color=tuple(1-a*(1-u) for u in hue);val=f"{z:+.2f}"
                    fill(c,xp,y,59,19,color);text(c,xp+30,y+14,INK,12,val,"center")
        footer(c,f"{page} / 4","closeout/POINTS.csv · 实际规划步和原始事件号")
    pdf=cairo.PDFSurface(str(C/"CPU_ABLATION_CN.pdf"),W,H)
    for fn in (overview,boundary,lambda c:heat(c,0,3),lambda c:heat(c,2,4)):
        context=cairo.Context(pdf);fn(context);context.show_page()
    pdf.finish()
    pic=cairo.ImageSurface(cairo.FORMAT_ARGB32,W,H);overview(cairo.Context(pic));pic.write_to_png(str(C/"OVERVIEW.png"))
    txt=f"""# Walker CPU 融合与消融 · 暂停收尾

## 实际完成

Walker 149 的 1 个开发步骤与 Walker 151 的 8 个留出步骤均通过双遍功能核验。种子 151 发生 1 次初始规划、7 次自然重规划。冻结的第 0、2 步提供 66 个真实 CPU 源区段，每遍 21,047 行。六档写队列的 396 个预测和各消融均早于独立目标仿真封存。[轨迹与功能核验](../phases/P2/PHASE_REPORT.md)

| 写队列容量（项） | 仿真状态 | 已核对区段 |
|---:|---|---:|
{cov}

已核对 **{s['verified_points']}/396** 个时延和 **{s['verified_pairs']}/990** 对区段比较。每个计时区段都用 500 ps 周期还原并核对客体输出。未完整容量只接纳已有完整时间边界、已写出全部输出并通过逐段摘要核对的前缀。融合平均绝对百分比误差为 **{allm[full]:.4f}%**，其中开发未标定容量已有的 {un['n']} 点为 **{un[full]:.4f}%**。已核对排序为 **{r[full]}/{r['n']}**。4／8 项累计 66 段的排序已核对，剩余 14 对累计排序仍待完整参考。六档总体 MAPE 和完整端到端速度比保持待验。

## 消融回答了什么

| 方法 | 已核对 {allm['n']} 个时延 MAPE | 已取得的 {un['n']} 个未标定时延 MAPE | 已核对排序 |
|---|---:|---:|---:|
{tbl}

相同开发预算下，对归一化做容量倒数插值、对广播取较高档的简单方法，已核对误差为 {allm['sim_family']:.4f}%。事前封存的 198 个未标定容量预测与融合全部相同，990 对区段及 15 对累计选型的预测类别也都相同。所有 396 点的目标解析资源周期减去按实际行数折算的开发资源周期都为零，当前常规入口一次性修正也为零。相同行数、布局及预热已有开发数据时，尚无证据表明完整解析器为它增加排序或精度收益。另一条简单规则统一取较高开发档，已核对点 MAPE 为 {allm['sim_upper']:.3f}%，已核对排序为 {r['sim_upper']}/{r['n']}。[封存方法差异](../derived/SEALED_CONTRASTS.json) · [解析分项](../derived/SEALED_RESOURCE_ATTRIBUTION.json)

纯解析已核对 MAPE 为 {allm['pure']:.3f}%。有限写队列、基于客体地址的访存和入口摊销、开发剩余周期迁移、行数配对及跨容量复用属于本地 Concorde 适配。原作者完整代码和私有后端的缺口继续独立登记。[总体计划](../../../WM_CHIPLET_DSE_PLAN_CN.md)

## 新证据及原因

三行短归一化从 16 到 32 项实测节省 108 周期，旧方法算成 313.59。相同真实张量上的对照将 205.59 周期多估分为容量插值 133.59 和按行比例放大 72。两次计时调用的行边界已按已提交的调用指令逐一核对。[行数实验](../derived/ROW_FACTORIAL.json) · [提交边界](../derived/ROW_MARKERS.json)

22 个新增的完整 24 行归一化在 **16→24 项**全部被误判为同速。融合预计只快 **{n['fused_pct']:.3f}%**，独立参考实测快 **{n['ref_pct_range'][0]:.3f}%–{n['ref_pct_range'][1]:.3f}%**，超过事前冻结的 1% 同速带。开发侧同一份输入在 23／25 项分别耗时 {n['neighbor_development_cycles_23_25'][0]:,}／{n['neighbor_development_cycles_23_25'][1]:,} 周期，倒数插值得到 {n['interpolated_q24']:,.2f} 周期。该开发客体两档均提交 499,606 条指令，但执行阶段记录到的加载／存储队列满事件分别为 77,524／6,706。计数包含预热，可用于定位队列响应变化，尚不能分摊目标计时段的具体停顿周期。

## 成本与暂停边界

两条固定 Xeon CPU 通道上，包含真实轨迹、所有开发标定、旧训练参考及模型重建的融合预测成本为 **{co['fusion_including_trace_and_cal_s']:,.2f} 秒**，同开发预算简单方法为 **{co['simple_equal_calibration_s']:,.2f} 秒**。独立直接批次到挂起时实际运行 **{co['active_direct_until_SIGSTOP_s']:,.2f} 秒**。六档尚未跑完，十倍效率保持待验。全部区段排序条件已有实测反例。当前已用 2 次 GPU 采集、8 个连续开发 gem5、44 个行数对照、4 个留出 gem5 启动。新入口布局对照、关闭跨档复用复测、32／48 项留出都尚未执行。

当前只挂起本次的 16／24 项 gem5 和三个本次控制器。仿真内存、原始日志、已写输出、预测和启动身份均保留。暂停时段须从恢复后的直接批次实耗中扣除。程序被系统重启清除时，应记录中断和预算，保留已有证据。

## 下一步与最终目标

恢复后先收齐当前留出和对照，保持预先封存的预测及预算。针对新增的 24 行区段，下一项机制验证是用独立开发输入配对 23、24、25 项的写队列占用、接受及停顿，判明何时相邻容量插值会跨过 1% 同速带。之后再用独立、确实改变缓存布局或初态的真实场景检验解析层能否减少详细仿真调用。三负载共享芯粒的端到端精度与效率仍待 P6／P8 独立验证。

[四页消融图](CPU_ABLATION_CN.pdf) · [原始周期与封存预测](POINTS.csv) · [逐对判断](PAIRS.csv) · [结构化状态及成本](STATUS.json) · [预测封存](../derived/FORECAST_SEAL.json) · [预算](../configs/ROUND_LOCK.json) · [实验命令](../commands.log) · [命令索引](../environment/COMMAND_INDEX.md) · [挂起记录](../environment/PAUSE_RECEIPT.json) · [快照清单](MANIFEST.json)
"""
    (C/"PHASE_REPORT.md").write_text(txt)
    stat={"schema_version":"1.0","phase":"P4","run_id":R.name,"status":"partial","scope":"已核对的 Walker 151 四档全或前缀参考及同标签消融，按用户要求暂停。","gates":[{"id":k,"result":v,"evidence":[ev(C/"STATUS.json",reason)]} for k,v,reason in [("VERIFIED_PREFIX","pass","已核对 258 个目标计时区间及客体输出。"),("ALL_RANKS","fail","22 个真实 16／24 项区段分类误判。"),("FULL_MAPE","not_run","剩余目标区段与 32／48 项独立参考待完成。"),("QUALIFIED_TENFOLD","not_run","六档直接批次墙钟尚未采全。"),("UNIQUE_ANALYTICAL_BENEFIT","fail","同标定预算规则在所有未标定容量上给出相同预测。"),("ENTRY_CONTROL","not_run","本轮新入口对照尚未启动。"),("NO_REUSE_CONTROL","not_run","关闭复用的本轮对照尚未启动。")]],"science_claims":[{"claim":"按算子简单规则在密集标定窗口与融合给出相同配置选择。","status":"supported","evidence_ids":["UNIQUE_ANALYTICAL_BENEFIT"]}],"blockers":["用户暂停目标，仿真与排队控制器保留在挂起状态。"],"costs":{"wall_time_s":co["active_direct_until_SIGSTOP_s"],"architectural_runs":56,"rtl_runs":0,"synthesis_runs":0},"next_steps":["恢复后从同一进程及封存预测继续，核对六档并扣除挂起时长。","另行冻结对 23／24／25 项的仲裁及占用验证。"]}
    jsonschema.validate(stat,read(P3/"configs/task_pack/schemas/phase_status.schema.json"))
    save(C/"phase_status.json",stat);save(R/"phases/P4/phase_status.json",stat)
    (R/"phases/P4/PHASE_REPORT.md").write_text("# P4 暂停快照\n\n已核对 258 个目标时延和 381 对区段关系，完整排序已有 22 对反例。完整证据、消融和成本见[暂停收尾报告](../../closeout/PHASE_REPORT.md)。\n")
if __name__=="__main__":main()

