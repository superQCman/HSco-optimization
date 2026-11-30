"""Export searchable scientific figures from measured, sealed and audited CSV/JSON records."""
import cairo
from ctx import *
sys.path.insert(0,str(RUNS/"20261128-wm-chiplet-evidence-atlas/tools"))
from render_figures import W,H,INK,MUTED,TEAL,BLUE,GOLD,CORAL,SOFT,GRAY,header,footer,text,line,fill,dot
LABEL={"fused":"完整融合","pure":"纯解析","row_scaled":"两行收益按行放大","without_exact16":"开发侧去掉 16 项时延","two_anchor_fused":"只用 4／32 项的解析融合","two_point_family":"只用 4／32 项的按算子规则","two_point_inverse":"只用 4／32 项的倒数插值","sim_inverse":"容量倒数插值","sim_linear":"容量线性插值","sim_upper":"直接取较高档","sim_nearest":"取最近标定档","sim_family":"按算子选简单规则","no_entry":"关闭入口栈写修正","no_reuse":"每档重做依赖、访存分析"}
FAM={"ln_small":"3／4 行归一化","ln_mid":"24 行归一化","ln_full":"512 行归一化","mul_small":"12／20 行广播","mul_full":"512 行广播"}
def render():
    s=read(OUT/"SCORES.json");cost=read(OUT/"COSTS.json");g=s["groups"];rank=s["rank"];d=s["coverage"]
    ab=s["analytical_challenge"];best=ab["best"];pts=list(csv.DictReader((OUT/"POINTS.csv").open()));qs=LOCK["sq"]
    def table(c,titles,xs,rows,y=182,dy=37):
        for j,(xp,title) in enumerate(zip(xs,titles)):text(c,xp,y,TEAL,14,title,bold=True,width=(xs+[1085])[j+1]-xp-6)
        for i,row in enumerate(rows):
            yy=y+(i+1)*dy
            if i%2==0:fill(c,48,yy-dy*.69,W-96,dy,SOFT)
            for j,(xp,val) in enumerate(zip(xs,row)):text(c,xp,yy,INK,15,val,width=(xs+[1085])[j+1]-xp-6,bold=row[0]==LABEL["fused"])
    def methods(c):
        header(c,"CPU P4 · 独立 Walker 151","同一标定预算下，解析模型带来了多少增益？","开发 Walker 149 与留出 Walker 151 独立。8／24／48 项从所有 Walker 开发时延中留出。")
        ms=("pure","sim_inverse","sim_linear","sim_nearest","sim_upper","sim_family","fused","row_scaled","without_exact16","no_entry","no_reuse")
        rows=[[LABEL[m],f"{g['all'][m]['mape']:.3f}%",f"{g['blind'][m]['mape']:.3f}%",f"{g['blind'][m]['p95']:.2f}%",f"{rank['all'][m]['correct']}/990",f"{rank['projected'][m]['correct']}/15"] for m in ms]
        table(c,["方法","总体 MAPE","留出容量 MAPE","留出容量 P95","区段排序","累计排序"],[52,325,483,660,822,953],rows,176,34)
        text(c,52,601,MUTED,15,"每段 6 档容量、15 对比较。同速带是较慢一方周期的 1%。每个策略使用完全相同的目标输入。")
        footer(c,"1 / 7","POINTS.csv · PAIRS.csv · PROJECTED_PAIRS.csv")
    def sparse(c):
        header(c,"CPU P4 · 同标签对照","只保留两档标定时逐项核对","在同一行数和 4／32 项开发观测下比较。最后两行给出使用全部开发观测的融合与简单规则。")
        ms=("two_anchor_fused","two_point_inverse","two_point_family","fused","sim_family")
        rows=[[LABEL[m],f"{g['blind'][m]['mape']:.3f}%",f"{rank['blind'][m]['correct']}/198",f"{rank['all'][m]['correct']}/990",f"{rank['projected'][m]['correct']}/15"] for m in ms]
        table(c,["方法","留出容量 MAPE","双留出容量排序","所有区段排序","累计排序"],[52,380,568,762,957],rows,182,51)
        text(c,54,520,INK,18,"全部开发观测下的最强简单规则为「"+LABEL[best]+"」。")
        text(c,54,558,MUTED,16,f"相对它，完整融合在留出容量配对上单独判对 {ab['fusion_only_correct']} 对，简单规则单独判对 {ab['alternative_only_correct']} 对。")
        text(c,54,592,MUTED,15,"两档方法只作精度消融。其独立冷启动耗时没有实测。")
        footer(c,"2 / 7","SCORES.json · PAIRED_ABLATIONS.csv · ABLATION_ADDENDUM.json")
    def factorial(c):
        header(c,"CPU P4 · 同一开发输入的机制对照","把容量插值误差与按行外推误差分开","每格测同一份真实输入，客体代码、输入地址和预热方式一致。正值表示多估 16→32 项的节省周期。")
        f=read(OUT/"ROW_FACTORIAL.json")["partitions"]
        table(c,["行数","实测节省周期","旧法预测","容量插值误差","按行放大误差","总误差"],[52,171,363,531,724,938],[[str(v["n"]),str(v["actual_gain"]),f"{v['legacy_gain']:.1f}",f"{v['interpolation_error']:+.1f}",f"{v['length_error']:+.1f}",f"{v['total_error']:+.1f}"] for v in f],194,56)
        text(c,52,500,INK,18,"22 个新留出区段各有 24 行。真实输入为 48 KiB，目标 L1 数据缓存容量为 32 KiB。")
        z=s["novel_geometry"];text(c,52,548,MUTED,16,f"五个历史容量上的 110 个新时延中，有 {z['new_timing_values_absent_in_previous_same_capacity']} 个周期值从未在上一窗口的同档区段出现。")
        footer(c,"3 / 7","ROW_FACTORIAL.json · ROW_MARKERS.json · MEMORY_NOVELTY.json")
    def families(c):
        header(c,"CPU P4 · 泛化范围","按真实算子选择解析或详细仿真的依据","每行只统计 8／24／48 三个开发未见容量。额外列出各方法相对 gem5 的判定。")
        rr=[]
        for k in FAM:
            z=g["blind_"+k];a=rank["blind_"+k]
            rr.append([FAM[k],str(z["n"]),f"{z['pure']['mape']:.2f}%",f"{z[best]['mape']:.2f}%",f"{z['fused']['mape']:.2f}%",f"{a['fused']['correct']}/{a['pairs']}"])
        table(c,["几何","时延数","纯解析 MAPE","最佳简单法 MAPE","融合 MAPE","融合排序"],[52,277,400,602,806,964],rr,187,52)
        en=s["entry"];names={-1:"4 项更快",0:"同速",1:"32 项更快"}
        for i,(key,name) in enumerate((("shared","同一缓存行"),("split","跨缓存行"))):
            v=en[key];a,b=v["cycles_4_32"];text(c,55,508+40*i,INK,16,f"12 行广播，{name}。4／32 项独立实测 {a:,}／{b:,} 周期。融合判断「{names[v['fused']['direction']]}」，去入口项判断「{names[v['target_term_off']['direction']]}」。")
        footer(c,"4 / 7","SCORES.json · ENTRY_REFERENCE.json")
    def costpage(c):
        header(c,"CPU P4 · 等并行度冷启动","同样两条 CPU 执行通道，计入真实准备和标定","直接 gem5 每档只启动一次，连续测完 66 个区段。墙钟用秒计，CPU 目标周期另行统计。")
        routes=cost["routes_s"];rows=[("完整逐档 gem5",routes["direct"]),("融合，含所有准备及标定",routes["fused_cold"]),("相同开发标签的简单方法",routes["sim_only"]),("每档重做解析",routes["fused_no_reuse"])]
        mx=max(v for _,v in rows)
        for i,(name,v) in enumerate(rows):
            y=212+i*64;text(c,52,y,INK,17,name);fill(c,342,y-19,570*v/mx,22,TEAL if i==1 else BLUE);text(c,935,y,INK,17,f"{v:,.1f} 秒")
        p=cost["processing_s"];text(c,53,499,INK,19,f"同一组预测，模型处理 {p['rebuild_each_q']:.2f} → {p['reuse']:.2f} 秒。全流程实测时间比 {cost['raw_speedup']:.2f} 倍。")
        text(c,53,546,MUTED,16,f"若一次性承担前两个窗口的全部登记研发支出，时间比降为 {cost['including_both_previous_campaigns_ratio']:.2f} 倍。")
        text(c,53,582,MUTED,15,"这一单窗比较覆盖所选 CPU 算子。三个 World Model 的整机多层 DSE 仍需独立验收。")
        footer(c,"5 / 7","COSTS.json · cost_ledger.csv")
    def heat(c,step,page):
        header(c,f"CPU P4 · 规划步 {step}","每个真实区段的封存预测相对独立 gem5 的偏差","热图数字为带符号百分比，蓝色为低估、橙色为高估。目标 2 GHz，正负 5% 达到色阶上限。")
        cases=[x for x in read(P2/"151/cases.json") if x["step"]==step];assert len(cases)==33
        by={(x["case"],int(x["sq"])):100*(float(x["fused"])/int(x["gem5"])-1) for x in pts}
        for j,part in enumerate([cases[:17],cases[17:]]):
            x0=53+526*j
            for k,q in enumerate(qs):text(c,x0+123+k*63,174,MUTED,14,str(q),"center")
            for i,v in enumerate(part):
                y=186+i*24;text(c,x0,y+14,INK,12,str(v["event"])+" · "+("LN" if v["family"].startswith("ln") else "乘")+str(v["rows"]),width=90)
                for k,q in enumerate(qs):
                    z=by[v["id"],q];mix=min(abs(z)/5,1);hue=(.38,.67,.87) if z<0 else (.94,.55,.34)
                    color=tuple(1-mix*(1-vv) for vv in hue)
                    xp=x0+94+k*63;fill(c,xp,y,59,19,color);text(c,xp+30,y+14,INK,12,f"{z:+.2f}","center")
        footer(c,f"{page} / 7","POINTS.csv · 原始事件和单项预测均可逐点还原")
    pages=(methods,sparse,factorial,families,costpage,lambda c:heat(c,0,6),lambda c:heat(c,2,7))
    fn=OUT/"CPU_ABLATION_CN.pdf";assert not fn.exists()
    pdf=cairo.PDFSurface(str(fn),W,H)
    for page in pages:
        c=cairo.Context(pdf);page(c);c.show_page()
    pdf.finish()
    pic=cairo.ImageSurface(cairo.FORMAT_ARGB32,W,H);methods(cairo.Context(pic));pic.write_to_png(str(OUT/"CPU_ABLATION_OVERVIEW.png"))
if __name__=="__main__":render()

