"""Generate two print-ready pages from the scored blind cells."""
import csv
import cairo
from paths import *

sys.path.insert(0,str(RUNS/"20261128-wm-chiplet-evidence-atlas/tools"))
from render_figures import W,H,INK,MUTED,TEAL,BLUE,CORAL,SLATE,GOLD,GRID,SOFT,header,footer,key,bars,text,line,fill,dot

result=read(OUT/"ACCEPTANCE.json")
with (OUT/"HOLDOUT_CYCLES.csv").open() as f:
    points=list(csv.DictReader(f))
def overview(c):
    header(c,"P4 · CPU 局部留出","两类 Walker 算子的周期预测均进入 5% 门槛",
        "TD-MPC2＋AdaReP · 种子 106 的 4 个短区段配置用于标定 · 种子 119 的 12 个点在预测封存后用完整 gem5 O3 核对")
    key(c,54,172,"纯解析",SLATE); key(c,176,172,"解析＋短区段仿真",TEAL); key(c,404,172,"只按标定行数外推",GOLD)
    data=[result["overall"],result["by_family"]["layernorm"],result["by_family"]["multiply"],result["by_sq"]["48"]]
    series=[[r[k]["mape_pct"] for r in data] for k in ("pure","fused","sample_only")]
    bars(c,["全部 12 点","LayerNorm · 6 点","广播乘法 · 6 点","未标定的 48 项 · 4 点"],series,[SLATE,TEAL,GOLD],
         258,211,708,66,[0,5,10,20,30,40,50],fmt=lambda x:f"{x:.2f}%",threshold=5)
    text(c,259,520,MUTED,14,"相对于相同二进制、输入和窗口的 gem5 周期，取绝对百分比后等权平均。虚线为 5% 门槛。")
    text(c,55,567,INK,17,"总体平均 1.10%   ·   单点最大 2.36%   ·   12 个点均在 5% 以内",bold=True)
    text(c,55,602,MUTED,14,"四个真实区段来自同一留出种子。48 项这一行是全部样本中的配置子集。")
    footer(c,"1 / 2","HOLDOUT_CYCLES.csv · ACCEPTANCE.json")
def ranking(c):
    header(c,"P4 · CPU 写队列","12 次配置比较中，4 个有明显快慢的方向均判对",
           "各格为 gem5 周期 / 融合预测周期，预测值取整显示。显著快慢的操作性分辨带在运行前固定为 1%。")
    cols=[68,325,573,818]
    for col,label in zip(cols,["真实留出区段","4 项 SQ","32 项 SQ","48 项 SQ"]):
        text(c,col,207,INK,17,label,bold=True)
    groupnames={"test_ln_plan":"LayerNorm · 规划","test_ln_replan":"LayerNorm · 重规划","test_mul_a":"广播乘法 · 12 行","test_mul_b":"广播乘法 · 20 行"}
    for i,(n,label) in enumerate(groupnames.items()):
        y=245+55*i
        if i%2==0:fill(c,54,y-23,W-108,47,SOFT)
        text(c,68,y+7,INK,16,label)
        for x,item in zip(cols[1:],[r for r in points if r["case"]==n]):
            text(c,x,y+7,INK,16,f"{int(item['gem5']):,} / {float(item['fused']):,.0f}")
    line(c,54,451,W-54,451)
    text(c,55,491,INK,18,"两段广播乘法在三档 gem5 配置上各自同速，融合预测误报了 4 个快慢关系。",bold=True)
    text(c,55,532,MUTED,15,"开发样本发生一次函数入口栈写未命中，回执用时 234 周期。留出样本的同一条写均命中，回执只用 2 周期。")
    text(c,55,569,MUTED,15,"带内并列也计入验收，排序共判对 8 / 12。CPU 时间预测已过局部精度门槛，容量选型仍待独立复验。")
    footer(c,"2 / 2","CAPACITY_RANK.csv · STACK_ENTRY_DIAGNOSIS.json")
pdf=cairo.PDFSurface(str(OUT/"CPU_FUSION_VALIDATION_CN.pdf"),W,H)
for fn in (overview,ranking):
    c=cairo.Context(pdf);fn(c);c.show_page()
pdf.finish()
print("Two vector pages, all scored cells represented.")
