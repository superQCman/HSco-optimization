"""Vector report from raw-scored experimental cells and measured costs."""
import math
import cairo
from ctx import *
sys.path.insert(0,str(RUNS/"20261128-wm-chiplet-evidence-atlas/tools"))
from render_figures import W,H,INK,MUTED,TEAL,BLUE,GOLD,CORAL,GRAY,GREEN,SLATE,SOFT,GRID,header,footer,key,bars,text,line,fill,dot
NAMES={"pure":"纯解析","sim_nearest":"只用标定点 · 最近档","sim_inverse":"只用标定点 · 插值","no_entry":"移除入口修正","fused":"完整融合","no_reuse":"逐档重新解析"}
C={"pure":SLATE,"sim_nearest":GOLD,"sim_inverse":BLUE,"fused":TEAL,"gem5":INK}
def render(scores,cost):
    g=scores["groups"];rank=scores["rank"];ab=scores["analytical_contribution"];b=ab["stronger_sim_only"]
    def errors(c):
        header(c,"P4 · 真实 Walker CPU 区段","拿掉解析层，对新容量的预测会怎样？",
            "同一开发种子与标定预算。结果来自种子 137 的 44 个区段，每段有五档独立 gem5 参考。")
        xs=[54,295,458,622,779,936]
        for x,l in zip(xs,["方法","全部 220 点","留出 132 点","留出 P95","最坏留出点","留出排序"]):text(c,x,194,INK,15,l,bold=True)
        for i,m in enumerate(("pure","sim_nearest","sim_inverse","no_entry","fused","no_reuse")):
            y=224+i*47
            if i%2==0:fill(c,51,y-19,1018,43,SOFT)
            vals=[NAMES[m],f"{g['all'][m]['mape']:.2f}%",f"{g['blind'][m]['mape']:.2f}%",
                  f"{g['blind'][m]['p95']:.2f}%",f"{g['blind'][m]['max']:.2f}%",f"{rank['blind'][m]['correct']} / 132"]
            for x,l in zip(xs,vals):text(c,x,y+8,TEAL if m=="fused" else INK,16,l,bold=m=="fused")
        verb="低" if ab["blind_gain_pp"]>0 else "高"
        text(c,54,544,INK,18,f"相对较强的单用标定点对照，融合的留出平均误差{verb} {abs(ab['blind_gain_pp']):.2f} 个百分点。",bold=True)
        text(c,54,583,MUTED,15,f"配对比较中新增判对 {ab['blind_pairs_fixed']} 对，同时新增误判 {ab['blind_pairs_lost']} 对。留出容量为 8、16、48 项。")
        footer(c,"1 / 6","POINTS.csv  ·  PAIRS.csv  ·  SCORES.json")
    def operators(c):
        header(c,"P4 · 解析层的适用范围","哪些真实算子在留出容量上受益？",
            "每格为平均绝对百分比误差，依次列出同预算外推和完整融合。对照固定为三档留出总体表现较好的外推方法。")
        xs=[315,567,817]
        for x,q in zip(xs,LOCK["blind_sq"]):text(c,x,204,INK,18,f"写队列 {q} 项",bold=True)
        for i,(k,n) in enumerate((("ln_full","完整 LayerNorm · 34 段"),("mul_full","完整广播乘法 · 6 段"),("ln_small","少量行 LayerNorm · 2 段"),("mul_small","少量行乘法 · 2 段"))):
            y=264+i*74
            if i%2==0:fill(c,52,y-28,1016,65,SOFT)
            text(c,64,y+3,INK,16,n,width=235)
            for x,q in zip(xs,LOCK["blind_sq"]):
                row=g[f"sq{q}_{k}"];old=row[b]["mape"];new=row["fused"]["mape"]
                text(c,x,y+3,TEAL if new<old else INK,18,f"{old:.2f}% → {new:.2f}%",bold=True)
        text(c,55,578,MUTED,15,"各算子行保留同一组实际事件。一个种子里的重复算子共享来源，跨场景结论仍需独立窗口。")
        footer(c,"2 / 6","POINTS.csv  ·  SCORES.json")
    def all_points(c):
        header(c,"P4 · 逐区段核验","44 个真实区段、五档容量的全部融合误差",
            "每格为相对独立 gem5 周期的绝对误差（%）。行按真实算子出现顺序排列，颜色加深表示误差增加。")
        with (OUT/"POINTS.csv").open() as f:rows=list(csv.DictReader(f))
        order=list(dict.fromkeys((r["step"],r["case"],r["family"]) for r in rows))
        lookup={(r["case"],int(r["sq"])):100*abs(float(r["fused"])/int(r["gem5"])-1) for r in rows}
        short={"ln_full":"LN","ln_small":"LN 小","mul_full":"乘法","mul_small":"乘法小"}
        palettes=((.94,.97,.97),(.81,.93,.92),(.99,.88,.74),(.97,.71,.60))
        for column,step in enumerate(dict.fromkeys(r[0] for r in order)):
            origin=54+column*521;subset=[r for r in order if r[0]==step]
            text(c,origin,171,TEAL,15,"初始规划" if column==0 else "首次自然重规划",bold=True)
            text(c,origin,199,MUTED,11,"事件号 / 类型")
            for j,q in enumerate(LOCK["sq"]):text(c,origin+135+70*j,199,MUTED,12,f"{q} 项","center")
            for i,(_,cid,k) in enumerate(subset):
                y=210+17.3*i
                text(c,origin,y+10,INK,10.5,f"{cid.split('_e')[1]}  {short[k]}",width=93)
                for j,q in enumerate(LOCK["sq"]):
                    v=lookup[cid,q];x=origin+101+70*j
                    fill(c,x,y-2,68,15,palettes[sum(v>t for t in (1,5,10))])
                    text(c,x+34,y+9,INK,10.5,f"{v:.2f}","center")
        text(c,55,625,MUTED,13,"色阶边界为 1%、5%、10%。LN 表示 LayerNorm，小表示少量真实输入行。未着色的表头为容量。")
        footer(c,"3 / 6","POINTS.csv  ·  raw/P2/137/cases.json")
    def capacity(c):
        header(c,"P4 · 容量变化","同一批 CPU 区段的累计计时随写队列变化",
            "总量为 44 段的计时区间之和。目标 CPU 为单核 2 GHz，相同执行顺序，算子之间保留缓存状态。")
        qs=LOCK["sq"]; proj=scores["projected_cycles"]
        methods=("gem5","fused",b,"pure")
        allvals=[proj[str(q)][m]/2e6 for q in qs for m in methods]
        top=math.ceil(max(allvals)/25)*25
        lo=0;x0=132;x1=955;y0=515;y1=225
        for i in range(6):
            val=i*top/5;y=y0-(y0-y1)*val/top
            line(c,x0,y,x1,y);text(c,x0-13,y+4,MUTED,13,f"{val:.0f}","right")
        text(c,54,193,MUTED,14,"目标毫秒")
        for j,q in enumerate(qs):
            x=x0+(x1-x0)*j/(len(qs)-1)
            text(c,x,y0+29,INK,14,str(q),"center")
        for i,m in enumerate(methods):
            key(c,168+i*220,172,"gem5 参考" if m=="gem5" else NAMES[m],C[m])
            pts=[(x0+(x1-x0)*j/(len(qs)-1),y0-(y0-y1)*proj[str(q)][m]/2e6/top) for j,q in enumerate(qs)]
            for (x,y),(xx,yy) in zip(pts,pts[1:]):line(c,x,y,xx,yy,C[m],2.8 if m in ("gem5","fused") else 1.5,() if m in ("gem5","fused") else (6,3))
            for x,y in pts:dot(c,x,y,4 if m in ("gem5","fused") else 3,C[m],m=="fused")
        text(c,55,577,INK,16,f"投影总量的 10 对容量中判对 {rank['projected']['fused']['correct']} 对。逐区段 440 对中判对 {rank['all']['fused']['correct']} 对。",bold=True)
        text(c,55,611,MUTED,14,"横轴为写队列项数。实测与预测各自使用相对较慢配置 1% 的同速带。")
        footer(c,"4 / 6","PROJECTED_PAIRS.csv  ·  SCORES.json")
    def entry(c):
        header(c,"P4 · 同速与快慢","入口栈写只改变一次，能否判对两档容量？",
            "种子 137 的同一段 12 行真实 FP32 广播乘法。固定指令与张量，只改变启动栈的布局和写队列容量。")
        xs=[54,200,330,510,676,846]
        for x,l in zip(xs,["入口布局","容量","第二次栈写","gem5 周期","融合预测","移除修正"]):text(c,x,202,INK,16,l,bold=True)
        raw=read(OUT/"ENTRY_REFERENCE.json")
        for i,(n,q) in enumerate((("shared",4),("shared",32),("split",4),("split",32))):
            v=raw[n][str(q)];y=244+i*63
            if i%2==0:fill(c,51,y-24,1017,53,SOFT)
            e=v["entries"][1]
            vals=["同缓存行" if n=="shared" else "分跨两行",str(q),"{} · {} 周期".format("命中" if e["access"]=="H" else "未命中",e["service_cycles"]),
                  f"{v['cycles']:,}",f"{v['sealed_predictions']['fused']:,.0f}",f"{v['sealed_predictions']['no_entry']:,.0f}"]
            for x,l in zip(xs,vals):text(c,x,y+8,INK,17,l)
        text(c,54,537,INK,17,"目标布局先由二进制和启动参数推导，随后从提交 PC 和缓存回执逐条核对。",bold=True)
        text(c,54,576,MUTED,15,"该配对独立于主窗口的 220 点。主窗口若已热身，两种入口处理可以给出相同预测。")
        footer(c,"5 / 6","ENTRY_REFERENCE.json  ·  raw/P4/entry/")
    def efficiency(c):
        header(c,"P4 · 计算一个候选需要多久","同一双核预算下的全流程耗时",
            "墙钟包含目标轨迹准备与功能核对。融合还计入开发轨迹、模板、建模工具、标定和预测。")
        route=cost["routes_wall_s"];keys=("direct_gem5","fusion_with_original_parameter_development_upper_s","simulation_only")
        values=[route[k]/60 for k in keys];mx=max(values);end=math.ceil(mx/10)*10
        bars(c,["逐档直接 gem5","完整融合（含历史标定）","只用标定点外推"],[values],[TEAL],285,205,668,74,[i*end/4 for i in range(5)],fmt=lambda v:f"{v:.2f} 分",label_w=220)
        reuse=cost["reuse_ablation"]
        text(c,56,509,INK,20,f"含历史标定的墙钟比为 {cost['wall_ratio_conservative']:.2f} 倍。",bold=True)
        text(c,56,550,MUTED,16,f"只看解析和预测，逐档重算为 {reuse['off_s']:.2f} 秒，复用后为 {reuse['on_s']:.2f} 秒，220 点数值一致。")
        text(c,56,593,MUTED,15,"等质量十倍门槛"+("通过。" if cost["quality_plus_10x"] else "尚未通过。")+"高精度参考穷举和诊断开销另列。")
        footer(c,"6 / 6","COSTS.json  ·  cost_ledger.csv")
    target=OUT/"CPU_ABLATION_CN.pdf";pdf=cairo.PDFSurface(str(target),W,H)
    for fn in (errors,operators,all_points,capacity,entry,efficiency):
        context=cairo.Context(pdf);fn(context);context.show_page()
    pdf.finish()
    preview=cairo.ImageSurface(cairo.FORMAT_ARGB32,W,H);errors(cairo.Context(preview));preview.write_to_png(str(OUT/"CPU_ABLATION_OVERVIEW.png"))
