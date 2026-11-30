"""Plot the independent earlier 12-point result, with error and ordering on separate scales."""
import cairo
from ctx import *
sys.path.insert(0,str(RUNS/"20261128-wm-chiplet-evidence-atlas/tools"))
from render_figures import W,H,INK,MUTED,TEAL,BLUE,GOLD,SLATE,SOFT,header,footer,bars,text,line,fill
j=read(OUT/"HISTORICAL_ABLATION.json");z=j["results"]
def draw(c):
    header(c,"P4 · 历史留出复算","报时误差小，容量排序仍可能出错",
        "Walker 种子 119 · 两种真实 CPU 算子 · 四个区段 · 4、32、48 项写队列。该组结果独立于新种子 137 的实验。")
    text(c,58,195,INK,18,"绝对周期误差",bold=True)
    text(c,644,195,INK,18,"容量关系判对数",bold=True)
    labels=["纯解析","只用 gem5 标定点","当时的完整融合"];ids=["pure","sample_only","fused"];colors=[SLATE,GOLD,TEAL]
    for i,(name,k,col) in enumerate(zip(labels,ids,colors)):
        y=256+85*i
        text(c,58,y+4,INK,16,name,width=164)
        x=240;w=z[k]["mape"]/30*293
        fill(c,x,y-11,293,15,SOFT);fill(c,x,y-11,w,15,col)
        text(c,552,y+3,INK,15,f"{z[k]['mape']:.2f}%")
        for b in range(12):fill(c,645+23*b,y-12,17,17,col if b<z[k]["pairs_correct"] else SOFT)
        text(c,947,y+4,INK,16,f"{z[k]['pairs_correct']} / 12",bold=True)
    line(c,57,491,1060,491)
    text(c,57,538,INK,18,"加入解析信息后，平均误差比只用标定点低 0.027 个百分点；判对数相同。",bold=True)
    text(c,57,580,MUTED,15,"排序按各自较慢配置的 1% 分辨。两种带标定的方法均判对 4 个明显快慢，另有 4 次把同速报成有差异。")
    footer(c,"1 / 1","HISTORICAL_ABLATION.json  ·  种子 119 的原始 gem5 数据及预测封存")
pdf=cairo.PDFSurface(str(OUT/"HISTORICAL_ABLATION_CN.pdf"),W,H);c=cairo.Context(pdf);draw(c);c.show_page();pdf.finish()
print("Wrote verified seed 119 ablation comparison.")
