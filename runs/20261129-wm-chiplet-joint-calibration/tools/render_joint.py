"""Render the joint calibration evidence as a two-page vector figure."""
import csv
import sys
import cairo
from common import *

ATLAS=RUNS/"20261128-wm-chiplet-evidence-atlas/tools"
sys.path.insert(0,str(ATLAS))
from render_figures import W,H, BLUE,TEAL,INK,MUTED,SLATE,CORAL,header,footer,key,bars,text,line

def table(name):
    with (OUT/name).open(newline="") as f:
        return list(csv.DictReader(f))

def cpu_page(c):
    data=table("CPU_SQ_COMPARISON.csv")
    header(c,"P4 · CPU 写队列","同一真实 LayerNorm，改变写队列容量",
           "Walker-walk seed 106 · 正文 41,579 条指令、17,914 条写微指令 · gem5 O3，名义 2 GHz")
    key(c,55,171,"诊断档位",SLATE)
    key(c,220,171,"封存后留出",TEAL)
    def abs_error(r):
        return abs(float(r["prior_signed_pct"]))
    series=[[abs_error(r) if r["group"]==g else None for r in data]
            for g in ("diagnosis","heldout_capacity")]
    bars(c,[f"{r['sq']} 项 SQ" for r in data],series,[SLATE,TEAL],
         250,196,674,49,[0,2,4,6,8,10],fmt=lambda v:f"{v:.2f}%",threshold=5)
    text(c,250,478, MUTED,13,"Concorde 相对 gem5 的绝对误差（各点均低估周期）")
    line(c,54,506,W-54,506)
    text(c,54,546,INK,17,"32 项 SQ · 在途指令占用的重命名信用，与实际写队列占用分开核对",bold=True)
    text(c,54,575,MUTED,14,"gem5 参考 39,946 周期，预测 36,983 周期。L1 热写回复的中位数是 2 周期。")
    text(c,54,607,MUTED,14,"17,518 次重命名信用不足，231 拍采样占满。虚线标出 5% 验收阈值。")
    footer(c,"CPU 局部对照","CPU_SQ_COMPARISON.csv · CPU_SQ_FORENSICS.json")

def npu_page(c):
    window=read(OUT/"JOINT_WINDOW_COMPARISON.json")
    header(c,"P4 · 两档 SRAM 独立组件参考","两种 DDR 地址映射都支持 640 KiB 排在前面",
           "Walker-walk 32 步 · 22 次重规划 / 10 次复用 · 两档都完成同一批 510.74 G MAC")
    key(c,55,169,"480 KiB / Tile",BLUE)
    key(c,230,169,"640 KiB / Tile",TEAL)
    modes=window["configurations"]
    rows=[[modes[m][hw]["reference"]["npu_total_ticks"]/window["timebase_tick_Hz"] for m in modes] for hw in "AB"]
    bars(c,list(modes),rows,[BLUE,TEAL],239,206,649,80,[0,1,2,3,4,5,6],
         fmt=lambda v:f"{v:.3f} s",tick_fmt=lambda v:f"{v:.0f}")
    text(c,239,417,MUTED,13,"参考 NPU 路径时间（加上两档共同的 CPU 项即得到整窗形式）")
    line(c,54,444,W-54,444)
    rank=window["rank"]
    for i, m in enumerate(modes):
        x=54+i*514
        a=rank[m]["reference"]["A_minus_B_ms"]/1000
        r=rank[m]["analytical_gap_signed_pct"]
        text(c,x,492,TEAL,26,f"{a:.3f} s",bold=True)
        text(c,x,524,INK,14,f"{m} · 640 KiB 减少的时间")
        text(c,x,553,MUTED,14,f"同映射解析估计的领先幅度误差 {r:+.2f}%")
    text(c,54,612,MUTED,13,"独立参考组合使用 RTL 局部周期和 Ramulator2 回执。同一单端口 D2D 假设，目标芯片绝对时延待标定。")
    footer(c,"整窗条件排序","JOINT_WINDOW_COMPARISON.json · STORAGE_SELECTED_EVENTS.csv")

def main():
    output=OUT/"JOINT_CALIBRATION_CN.pdf"
    assert not output.exists()
    pdf=cairo.PDFSurface(str(output),W,H)
    c=cairo.Context(pdf)
    for draw in (cpu_page,npu_page):
        draw(c)
        c.show_page()
    pdf.finish()
    print(relative(output))

if __name__=="__main__":
    main()

