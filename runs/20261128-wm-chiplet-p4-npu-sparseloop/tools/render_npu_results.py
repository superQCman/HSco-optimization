"""Generate a small vector PDF with the reproduced comparisons and timing results."""
import csv
import sys
from pathlib import Path
import cairo

from common import RUN, read

old_artist = RUN.parent / "20261128-wm-chiplet-evidence-atlas/tools"
sys.path.insert(0,str(old_artist))
from render_figures import (W,H, BLUE,TEAL,CORAL,INK,MUTED, header,footer,key,bars,text,line)

OUTPUT = RUN / "derived"

def load_rows(path):
    with path.open(newline="",encoding="utf8") as fd:
        return list(csv.DictReader(fd))

def author_page(c):
    folder = OUTPUT if (OUTPUT/"PAPER_SCORES.json").is_file() else OUTPUT/"paper_core"
    paper = read(folder/"PAPER_SCORES.json")
    n=sum(paper["successful_cases"].values())
    header(c,"MICRO 2022 · Sparseloop 公开制品","五组论文实验的本地复现",
           f"{n} 个已复算用例 · 固定作者映射及 ERT/ART · Fig.1 使用原版 mapper")
    kw=dict(fmt=lambda v:f"{v:.1f}",label_w=153)
    t=load_rows(folder/"TABLE7_EYERISS.csv")
    key(c,53,173,"论文 Eyeriss 实测",BLUE)
    key(c,237,173,"重新生成的 Timeloop",TEAL)
    bars(c,[r["layer"].replace("alexnet_","") for r in t],
         [[float(r[x]) for r in t] for x in ("published_hardware","rounded")],
         [BLUE,TEAL],166,199,320,53,[0,.5,1,1.5,2],**kw)
    text(c,55,520,INK,16,"表 7 · DRAM 压缩比",bold=True)
    text(c,55,548,MUTED,13,"五层的比值均等于论文 Sparseloop 行")
    d=[r for r in load_rows(folder/"FIG13_DSTC.csv") if r["paper_plot"]=="True"]
    key(c,550,173,"作者基线",BLUE)
    key(c,737,173,"本地 Sparseloop",TEAL)
    bars(c,[f"{r['A_density']} / {r['B_density']}" for r in d],
         [[float(r[x]) for r in d] for x in ("paper_reference","normalized_to_dense")],
         [BLUE,TEAL],670,189,340,39,[0,.25,.5,.75,1],fmt=lambda v:f"{v:.2f}")
    fig13=paper["fig13"]["paper_metric"]["paper_script_mape_pct"]
    text(c,550,548,INK,16,f"Fig.13 · 归一化周期误差 {fig13:.2f}%",bold=True)
    actual=paper["fig12"]["paper_metric"]["actual_mask_layers"]
    line(c,54,571,1064,571)
    text(c,54,604,MUTED,13,f"Fig.12 正式对照含 8 个统计层和 {actual} 个真实掩码层。Fig.15 的 2:4 点相对稠密基准加速 2.00×。")
    footer(c,"公开制品","TABLE7_EYERISS.csv · FIG13_DSTC.csv · PAPER_SCORES.json")

def timing_page(c):
    measured=read(OUTPUT/"TIMING_PAIR_84_85_86.json")
    rank=read(OUTPUT/"AB_RERANK.json")
    header(c,"TD-MPC2＋AdaReP · 局部 RTL 到事件回放","尾块时序和两档 SRAM 的条件排序",
           "同一 GEMM 与 DMA 数据 · 局部 RTL 参考在已声明结构内通过 · 系统时延未标定")
    key(c,55,169,"原 P3 解析",BLUE)
    key(c,225,169,"配对 RTL",TEAL)
    stages=[measured["stages"][str(k)] for k in (84,85,86)]
    bars(c,["84 搬入","85 FP32 尾块","86 写回"],
         [[r[t] for r in stages] for t in ("P3_ns","RTL_ns")],
         [BLUE,TEAL],221,192,665,44,[0,150,300,450,600,750],fmt=lambda v:f"{v:.1f} ns")
    st=measured["pair"]
    text(c,55,362,INK,15,f"串行无争用的局部差异   {st['P3_serial_no_wait_ns']:.1f} → {st['RTL_serial_no_wait_ns']:.1f} ns",bold=True)
    h=measured["holdout"]
    text(c,55,391,MUTED,13,f"形状留出 {h['array']['sample_count']} 个，绝对误差最大 {h['array']['new_worst_ape_pct']:.2f}%   DMA 留出 {h['dma']['sample_count']} 个，绝对误差最大 {h['dma']['new_worst_ape_pct']:.2f}%")
    line(c,55,413,1065,413)
    key(c,55,448,"原事件时延预测",BLUE)
    key(c,237,448,"回填后条件时延",TEAL)
    items=[rank["candidates"][k] for k in ("A","B")]
    lim=max(x["old_ms"] for x in items)/1000*1.17
    ticks=[0,2,4,6,8,10,12]
    bars(c,[f"{x['sram_KiB']} KiB" for x in items],
         [[x[t]/1000 for x in items] for t in ("old_ms","new_ms")],
         [BLUE,TEAL],221,467,665,49,ticks,hi=lim,fmt=lambda v:f"{v:.3f} s",tick_fmt=lambda v:f"{v:.0f}")
    text(c,55,623,INK,14,f"更新后 640 KiB 预测低 {rank['percent_B_faster_new']:.2f}%。CPU、D2D、DRAM 和时钟仍采用 P3 的有效配置。")
    footer(c,"芯粒排序","TIMING_PAIR_84_85_86.json · AB_RERANK.json · RTL_SERVICE_ERRORS.csv")

def main():
    path=OUTPUT/"NPU_VERIFICATION_CN.pdf"
    assert not path.exists()
    pdf=cairo.PDFSurface(str(path),W,H)
    c=cairo.Context(pdf)
    for painter in (author_page,timing_page):
        painter(c)
        c.show_page()
    pdf.finish()
    print(path, path.stat().st_size)

if __name__=="__main__":
    main()

