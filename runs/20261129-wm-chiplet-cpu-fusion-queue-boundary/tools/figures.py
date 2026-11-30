"""Standalone vector plots from the independently verified real held-out experiment."""
import cairo
from ctx import *
sys.path.insert(0,str(RUNS/"20261128-wm-chiplet-evidence-atlas/tools"))
from render_figures import W,H,INK,MUTED,TEAL,BLUE,GOLD,CORAL,GRAY,GREEN,SLATE,SOFT,GRID,header,footer,text,line,fill,dot
LABEL={"pure":"纯解析","two_anchor_fused":"原两点融合","sim_nearest":"最近标定容量","sim_inverse":"倒数插值","sim_linear":"线性插值","sim_upper":"使用较高档","sim_family":"按算子选简单规则","no_entry":"关闭入口项","fused":"完整融合","no_reuse":"关闭跨档复用"}
def render():
    s=read(OUT/"SCORES.json");k=read(OUT/"COSTS.json");g=s["groups"];r=s["rank"];qv=LOCK["sq"]
    def table(c,headers,xs,rows,y,step):
        for x,h in zip(xs,headers):text(c,x,y,TEAL,14,h,bold=True)
        for i,(label,values) in enumerate(rows):
            yy=y+31+i*step
            if i%2==0:fill(c,xs[0]-5,yy-19,W-2*xs[0]+10,step,SOFT)
            for x,val in zip(xs,[label,*values]):text(c,x,yy,INK,15,str(val),bold=label=="完整融合")
    def methods(c):
        header(c,"P4 · 独立 Walker 139","移除解析模型后，误差与排序分别怎样变化？","同一轨迹、五档容量和一组开发标定点。132 个未标定点由 8、16、48 项组成。")
        order=("pure","two_anchor_fused","sim_nearest","sim_linear","sim_inverse","sim_upper","sim_family","fused","no_entry","no_reuse")
        rows=[]
        for m in order:
            rows.append((LABEL[m],[f"{g['all'][m]['mape']:.3f}%",f"{g['blind'][m]['mape']:.3f}%",f"{g['blind'][m]['p95']:.2f}%",f"{r['all'][m]['correct']}/440",f"{r['blind'][m]['correct']}/132"]))
        table(c,["方法","全点 MAPE","未标定 MAPE","未标定 P95","全部排序","未标定排序"],[55,285,445,625,807,948],rows,180,33)
        text(c,55,579,MUTED,15,"132 个未标定容量配对来自 44 个区段，每段三对。同速带为较慢者的 1%。")
        text(c,55,610,MUTED,15,"短区段、完整区段及 44 个算子来自同一 Walker 场景，指标按区段及容量加权。")
        footer(c,"1 / 6","SCORES.json · PAIRED_ABLATIONS.csv")
    def condition(c):
        header(c,"P4 · 同标定预算","哪类算子从解析层获益？","按算子及规模统计未标定容量。区段参考、预测以及每一对的快慢都可复算。")
        with (OUT/"PAIRED_ABLATIONS.csv").open() as f:paired=list(csv.DictReader(f))
        ms=[s["analytical_contribution"]["stronger_sim_only"],"sim_family"]
        groups=("ln_small","ln_full","mul_small","mul_full")
        cn={"ln_small":"短归一化","ln_full":"完整归一化","mul_small":"短广播乘法","mul_full":"完整广播乘法"}
        rows=[]
        for fam in groups:
            for m in ms:
                z=next(z for z in paired if z["group"]==fam and z["removed_or_alternative"]==m)
                rows.append((cn[fam],[LABEL[m],f"{g['blind_'+fam][m]['mape']:.3f}%",f"{g['blind_'+fam]['fused']['mape']:.3f}%",z["fusion_only_correct"],z["alternative_only_correct"]]))
        table(c,["真实区段","比较方法","简化模型误差","融合误差","仅融合判对","仅简化判对"],[55,218,447,615,785,928],rows,193,43)
        text(c,55,606,MUTED,15,"按算子选简单规则在归一化上用倒数插值，在广播乘法上直接用较高档位。规则在新参考运行前锁定。")
        footer(c,"2 / 6","CHALLENGER.json · PAIRED_ABLATIONS.csv")
    def projected(c):
        header(c,"P4 · 五档写队列","44 个真实区段合计的目标 CPU 时间","目标频率 2 GHz，两次计时执行的总和。整条控制循环的其余开销另计。")
        proj=s["projected_cycles"]; data=s["projected_cycles"]; ms=("gem5","two_anchor_fused","sim_family","fused")
        names=("gem5","原两点融合","按算子选规则","完整融合");cs=(INK,GOLD,BLUE,TEAL)
        for i,(name,color) in enumerate(zip(names,cs)):
            x=75+i*240;line(c,x,170,x+23,170,color,3);text(c,x+31,175,MUTED,14,name)
        upper=max(data[str(q)][m]/2e6 for q in qv for m in ms)*1.08
        for i in range(6):
            y=480-i*52; line(c,106,y,966,y);text(c,91,y+5,MUTED,13,f"{upper*i/5:.0f}","right")
        xpos=lambda q:106+(q-4)/(48-4)*860
        for q in qv:text(c,xpos(q),510,INK,14,str(q),"center")
        text(c,53,207,MUTED,13,"毫秒")
        for m,color in zip(ms,cs):
            pts=[(xpos(q),480-260*(data[str(q)][m]/2e6)/upper) for q in qv]
            for (x,y),(xx,yy) in zip(pts,pts[1:]):line(c,x,y,xx,yy,color,2.3,() if m in ("gem5","fused") else (6,3))
            for x,y in pts:dot(c,x,y,4,color,m=="fused")
        real=s["rank"]["projected"];text(c,55,561,INK,18,f"完整融合判对 {real['fused']['correct']}/10 对，按算子选简单规则判对 {real['sim_family']['correct']}/10 对。",bold=True)
        text(c,55,601,MUTED,15,"全部单区段的原始周期和精确方向在 POINTS.csv、PAIRS.csv。")
        footer(c,"3 / 6","PROJECTED_PAIRS.csv · 2 GHz")
    def entry(c):
        header(c,"P4 · 配对机制消融","写入同一行缓存与跨行写入的区别","同一份 12 行真实乘法、相同指令与输入，在两种入口栈布局各测两档队列。")
        raw=read(OUT/"ENTRY_REFERENCE.json");rows=[]
        for geom,label in (("shared","同一行"),("split","分属两行")):
            for q in (4,32):
                z=raw[geom][str(q)];p=s["entry"][geom];j=0 if q==4 else 1
                rows.append((label,[q,z["entries"][1]["access"],z["entries"][1]["service_cycles"],z["cycles"],f"{p['fused']['cycles_4_32'][j]:.1f}",f"{p['target_term_off']['cycles_4_32'][j]:.1f}"]))
        table(c,["入口栈","队列","命中 H/缺失 M","服务周期","gem5 周期","融合预测","关闭目标入口项"],[55,216,304,466,602,739,881],rows,207,57)
        for i,(geom,label) in enumerate((("shared","同一行"),("split","分属两行"))):
            z=s["entry"][geom];names={0:"同速",1:"较大容量更快",-1:"较小容量更快"}
            text(c,57,510+i*45,INK,18,label+"实测 "+names[z["observed"]]+"，完整融合预测 "+names[z["fused"]["direction"]]+"，关闭目标入口项预测 "+names[z["target_term_off"]["direction"]]+"。")
        footer(c,"4 / 6","ENTRY_REFERENCE.json · ENTRY_TERM_OFF.json")
    def cost(c):
        header(c,"P4 · 相同双核并行度","把轨迹、标定和预测时间一起计入","直接 gem5 与融合覆盖相同 44 段、五档容量。校对与额外研究成本分别列出。")
        v=k["routes_wall_s"];z=k["processing_reuse"];rd=k["if_old_validation_sweep_billed_entirely_to_one_new_window"]
        rows=[("直接逐档 gem5",v["direct_gem5"]),("融合，含轨迹与全部标定",v["fusion_including_all_trace_calibration_and_boundary_diagnostics"]),("相同标定点的简单规则",v["simulation_only"]),("融合，逐档重新解析",v["fusion_without_reuse"]),("融合，再计入上一轮完整筛查",rd["fusion_wall_s"])]
        mx=max(item[1] for item in rows)
        for i,(label,vv) in enumerate(rows):
            y=211+i*60;text(c,53,y+4,INK,15,label);fill(c,334,y-13,525*vv/mx,22,TEAL if i==1 else SLATE);text(c,901,y+4,INK,15,f"{vv/60:.2f} 分")
        text(c,55,545,INK,18,f"固定模型比较为 {k['speedup']:.2f} 倍。把上一轮完整筛查全摊到这个窗口为 {rd['ratio']:.2f} 倍。",bold=True)
        text(c,55,589,MUTED,15,f"单独看解析处理，复用为 {z['on']:.2f} 秒，逐档重算为 {z['off']:.2f} 秒，全部 220 点一致。")
        footer(c,"5 / 6","COSTS.json · cost_ledger.csv")
    def cells(c):
        header(c,"P4 · 全部独立参考","44 个真实区段在五档写队列上的逐点误差","单元格为有符号百分比误差。蓝色表示低估时延，橙色表示高估时延，颜色深度在 5% 截止。")
        with (OUT/"POINTS.csv").open() as f:points=list(csv.DictReader(f))
        cases=read(P2/"139/cases.json");steps=sorted({v["step"] for v in cases})
        assert len(steps)==2
        by={(v["case"],int(v["sq"])):100*(float(v["fused"])/int(v["gem5"])-1) for v in points}
        families={"ln_full":"LN","ln_small":"短 LN","mul_full":"乘","mul_small":"短乘"}
        for j,step in enumerate(steps):
            x0=53+525*j;text(c,x0,168,TEAL,16,f"规划步 {step}",bold=True)
            for col,q in enumerate(qv):text(c,x0+137+67*col,168,MUTED,14,str(q),"center")
            subset=[v for v in cases if v["step"]==step];assert len(subset)==22
            for i,v in enumerate(subset):
                y=182+i*18
                text(c,x0,y+12,INK,11,f"{v['event']} · {families[v['family']]}")
                for col,q in enumerate(qv):
                    val=by[v["id"],q];blend=min(abs(val)/5.0,1.0)
                    hue=(0.39,0.66,0.87) if val<0 else (0.95,0.61,0.41)
                    color=tuple(1.-blend*(1.-ch) for ch in hue)
                    x=x0+106+67*col;fill(c,x,y,63,16,color)
                    text(c,x+31,y+12,INK,11,f"{val:+.1f}","center")
        text(c,53,614,MUTED,14,"左侧编号为原轨迹事件号。精确周期、未取整误差及所有对照的预测均可由逐点 CSV 复算。")
        footer(c,"6 / 6","POINTS.csv · 原始 gem5 周期 · 2 GHz")
    target=OUT/"CPU_ABLATION_CN.pdf"; assert not target.exists()
    pdf=cairo.PDFSurface(str(target),W,H)
    for fn in (methods,condition,projected,entry,cost,cells):
        c=cairo.Context(pdf);fn(c);c.show_page()
    pdf.finish()
    pic=cairo.ImageSurface(cairo.FORMAT_ARGB32,W,H);methods(cairo.Context(pic));pic.write_to_png(str(OUT/"CPU_ABLATION_OVERVIEW.png"))
if __name__=="__main__":render()

