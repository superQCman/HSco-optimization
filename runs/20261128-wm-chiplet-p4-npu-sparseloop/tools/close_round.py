"""Create the phase delivery, cost records and final fingerprints."""
import csv
import re
import sys
from collections import Counter
from datetime import datetime, timezone

import jsonschema

from common import *

ART = RUN/"derived"
PHASE = RUN/"phases/P4"
SCHEMA = P3/"configs/task_pack/schemas/phase_status.schema.json"

def allocated(root):
    return sum(p.stat().st_blocks*512 for p in (root,*root.rglob("*")) if not p.is_symlink())

def report(paper,timing,ranking):
    s=timing["stages"]
    t=timing["pair"]
    q=timing["holdout"]
    a,b=[ranking["candidates"][k] for k in ("A","B")]
    fig12=paper["fig12"]["paper_metric"]
    total=sum(paper["successful_cases"].values())
    rem=paper["fig12_remaining_release_points"]
    gap=(f"制品中已复跑 {fig12['actual_mask_layers']} 个真实掩码层，"
         f"其平均相对误差为 {fig12['actual_mask_mape_pct']:.4f}%。"
         if fig12["actual_mask_layers"] else "真实掩码结果仍待取得。")
    if rem:
        gap+=f"剩余 {rem} 个作者结果列为未完成。"
    if (ART/"DIRECT_AND_COMPOSED_RTL_MATCH.json").is_file():
        direct="直接批次停止时输出缓冲写出 18 个完整块，最后一组单独补跑。全部 19 个完整块和 26 个请求均完成交叉复核，沿用原封存预测。 [完整和组合的交叉核验](../../derived/DIRECT_AND_COMPOSED_RTL_MATCH.json)"
    else:
        direct="额外的全形状重复批次停在原始日志，完整块的直接留出为两组，DMA 的 26 个留出逐个运行。 [逐形状重复批次状态](../../derived/DIRECT_FULL_BLOCK_SCOPE.json)"
    output=f"""# P4 · Sparseloop 与真实 FP32 尾块的时序回验

**目标**是先复现论文作者制品，再以真实 GEMM 和 DMA 检验周期公式，把通过的机制接回同一条工作负载轨迹。本轮共复算五组作者实验、{total} 个不同用例。局部 NPU 和 DMA 时序通过配对，现有两档 SRAM 已重算条件排序。目标联合时延和 PPA 处在待验证状态。 [两页验证图](../../derived/NPU_VERIFICATION_CN.pdf)

## 已完成的论文复现

| 组别 | 本地复跑与结果 |
|---|---|
| Fig.1 稀疏表示格式 | 原版 mapper 执行 8 个密度的两种格式，16 点的周期和计算统计与作者参考一致。在释放的数据上，周期和能耗的两种格式交叉点分别位于 40%–80% 与 4%–8% 密度之间 |
| Fig.12 Eyeriss V2 PE | 8 个统计密度层的周期对上制品，针对作者选中的这些层，对论文基线的平均相对误差为 {fig12['uniform_mape_pct']:.2f}%。{gap} |
| 表 7 Eyeriss | AlexNet 五层的压缩比为 1.2、1.4、1.7、1.9、1.9。全部复现论文 Sparseloop 行，以论文芯片对照行计算的平均相对误差为 {paper['table7']['paper_metric']['mape_vs_published_hardware_pct']:.2f}% |
| Fig.13 DSTC | 计算两组 B 密度和五组 A 密度共 10 点。按作者画图取舍和归一化四舍五入口径，8 个绘图点的平均相对误差为 {paper['fig13']['paper_metric']['paper_script_mape_pct']:.2f}% |
| Fig.15 稀疏 Tensor Core | 96 个固定映射点的周期与计算统计和制品一致，所选 ResNet-50 层 2:4 权重点相对稠密基准为 2.00×。本地沿用作者提供的 45 nm 能耗表 |

作者代码、输入、映射、参考统计路径和工具 SHA 写入冻结清单。编译使用工作区中已经核对的同一版本。Fig.11 SCNN 的定制参考仿真器及逐项数值需要额外来源。制品中选定的 MobileNet 层和公开对照单列，以便与论文整网结论区分。 [MICRO 2022 作者制品](https://github.com/Accelergy-Project/micro22-sparseloop-artifact/tree/de0374aa00fdf23c1fe5b0715ceb1cbada6d9661) · [本轮逐点表](../../derived/PAPER_RESULTS.csv) · [论文复现摘要](../../derived/PAPER_SCORES.json)

## 同一个真实 FP32 尾块怎样得到参考

种子 106 的 Walker 第 0 步在锁定的离线镜像重放。场景观察、动作、回报、算子和控制器摘要与归档相符。物理事件 85 执行 1×128×24 尾块。读 DMA 84 传 12,896 B（输入、权重和偏置），写 DMA 86 传 512 B。Icarus 逐拍执行公开 HardFloat 和 AXI DMA 组件。真实的 128 项 FP32 输出满足原容差，最大绝对差为 {read(ART/'REAL_NUMERICAL_MATCH.json')['max_abs_error']:.2e}。实际张量仅供本轮试验使用，持久证据为指纹。 [张量身份](../../derived/REAL_TENSOR_IDENTITY.json) · [功能验收](../../derived/REAL_NUMERICAL_MATCH.json)

| 环节 | P3 预测周期 | 配对 RTL 周期 | 预测相对 RTL |
|---|---|---|---|
| DMA 84 | {s['84']['P3_cycles']} | {s['84']['RTL_cycles']} | {s['84']['P3_signed_pct_error']:+.2f}% |
| NPU 85 | {s['85']['P3_cycles']} | {s['85']['RTL_cycles']} | {s['85']['P3_signed_pct_error']:+.2f}% |
| DMA 86 | {s['86']['P3_cycles']} | {s['86']['RTL_cycles']} | {s['86']['P3_signed_pct_error']:+.2f}% |

相同尾块的原版 Timeloop 再运行得到 3,072 MAC 和 192 个解析周期，对应 8 波各做 24 次的理想迭代。按本轮的事件完成边界补上有效行列数据通过的 120 拍、波间清零 8 拍和偏置处理 8 拍，得到 328 拍，与 RTL 一致。前后 DMA 由独立的描述符和响应时序计费。 [同一映射的 Timeloop 与 RTL 对照](../../derived/REAL_TIMELOOP_VS_RTL.json)

阵列差异主要是停表规则。原模型为 8 个完整物理波次的 432 拍加 1 拍偏置。参考结构每波用 39 拍完成活跃输出，加 1 拍清零，末尾 16 路偏置处理用 8 拍。AXI 侧观察到描述符到首个数据拍 4 拍、末拍到完成 2 拍、相邻 4 KiB 突发之间 1 拍。由这些参数和整数 beat 数推导各 DMA 成本。局部串行无争用耗时按 P3 的 900／600 MHz 换算为 {t['P3_serial_no_wait_ns']:.2f} → {t['RTL_serial_no_wait_ns']:.2f} ns，原预测偏高 {t['P3_signed_pct_error']:.2f}%。D2D、DRAM、共享队列排队和实际时钟属于各自的证据范围。 [原始逐拍日志](../../raw/P4/rtl_simulations/array_real.log) · [DMA 日志](../../raw/P4/rtl_simulations/dma_real_read.log) · [误差明细](../../derived/RTL_SERVICE_ERRORS.csv)

同一实际轨迹的另外 {q['array']['sample_count']} 种形状和 {q['dma']['sample_count']} 种 DMA 请求在封存预测后测试。匹配参考设计的理想供数条件下，解析公式最大误差分别为 {q['array']['new_worst_ape_pct']:.2f}% 和 {q['dma']['new_worst_ape_pct']:.2f}%。阵列留出核对有效 token 和完成握手，真实尾块单列 FP32 算术比对。诊断注入端口拒绝时，同一计算增加 40 拍，同一搬入增加 55 拍，故名义公式适用域明确包含可用端口和无共享停顿。 [冻结 DMA 预测](../../derived/FROZEN_DMA_FORECAST.json) · [留出与边界结果](../../derived/TIMING_PAIR_84_85_86.json) · [服务准入](../../derived/SERVICE_ADMISSION.json)

先按相互独立的 10 种波次、两组完整块和偏置向量边界做组合核对。{direct}

## 重新执行同一条 32 步轨迹

| 每 Tile SRAM | 原 P3 条件时延 | 回填后条件时延 | GEMM 块数 | D2D 有效数据 |
|---|---|---|---|---|
| 480 KiB | {a['old_ms']:.3f} ms | {a['new_ms']:.3f} ms | {a['GEMM_blocks']:,} | {a['D2D_payload_B']/1e9:.3f} GB |
| 640 KiB | {b['old_ms']:.3f} ms | {b['new_ms']:.3f} ms | {b['GEMM_blocks']:,} | {b['D2D_payload_B']/1e9:.3f} GB |

每档的硬件和映射哈希、输入、功能质量证据、有效 MAC 和事件流量均与其原 P3 结果一致。事件执行器用新的局部服务重算预约、依赖和响应时刻。640 KiB 的条件时延低 {ranking['percent_B_faster_new']:.2f}%，原差距为 {ranking['percent_B_faster_old']:.2f}%。较大 SRAM 允许合并分块，仍是减少 D2D 流量的原因。本轮只准入匹配范围的 NPU 和本地 DMA 服务。CPU、D2D、DRAM 和实际频率的不确定性保留，排序仍为 **uncalibrated 条件预测**。 [A/B 复算表与事件 94 争用](../../derived/AB_RERANK.json) · [480 KiB 事件及结果](../../derived/replay_A/evaluation_result.json) · [640 KiB 事件及结果](../../derived/replay_B/evaluation_result.json)

真实尾块的局部服务少了 115 ns。共享 DMA 上的另一个请求仍在工作，写回等待多了 120 ns，片段完工间隔由 1,400 ns 变为 1,405 ns。全轨迹中满尺寸块的清零、偏置和长请求跨突发开销也会增加累计服务，这就是局部尾块变快后两个整窗估计仍小幅上升的原因。 [逐资源归因](../../derived/AB_SERVICE_BREAKDOWN.json)

## 主线的下一轮最小闭环

CPU 选择同一 LayerNorm 写队列路径与实测计时区间；NPU 选择一个供数受限和一个队列争用的真实窗口。逐周期仿真定位暴露在关键路径上的等待，RTL 验证端口、回执以及可实现频率。把证据回填到同一个评估入口，再对小域入围配置做独立整窗排序。按同一硬件哈希继续接入 Cosmos＋WorldCache 和 WorldParticle，并在固定质量下进行 P6–P8 回验。 [三层融合分析和升级条件](../../THREE_FIDELITY_DSE_CN.md)

本轮命令及失败、原始日志、预算和阶段状态均已保留。 [实际命令](../../commands.log) · [成本明细](../../cost_ledger.csv) · [预算实耗](../../derived/BUDGET_USED.json) · [阶段状态](./phase_status.json)
"""
    with (PHASE/"PHASE_REPORT.md").open("x",encoding="utf8") as fd:
        fd.write(output)

def account():
    with (RUN/"cost_ledger.csv").open() as fd:
        done=list(csv.DictReader(fd))
    records=[json.loads(line) for line in (RUN/"commands.log").read_text().splitlines()]
    starts={e["id"] for e in records if e["event"]=="start"}
    exits={e["id"] for e in records if e["event"]=="finish"}
    pending=starts-exits
    assert len(pending)==1 and next(iter(pending)).startswith("close_scientific_phase")
    assert exits=={row["id"] for row in done}
    intervals=sorted((datetime.fromisoformat(row["started_cst"]).timestamp(),float(row["wall_time_s"]))
                     for row in done if row["wall_time_s"])
    union=0
    high=0
    for instant,duration in intervals:
        union+=max(0,instant+duration-max(instant,high))
        high=max(high,instant+duration)
    main=268435456
    scratch_cap=1073741824
    scratch=allocated(RUN/"runtime/work")
    used=allocated(RUN)-scratch
    assert used<=main and scratch<=scratch_cap
    each={d:len(list((RAW/d).glob("*.launch.json"))) for d in ("rtl_builds","rtl_simulations")}
    reported_cpu=sum(float(x["user_cpu_s"])+float(x["system_cpu_s"]) for x in done
                     if x["user_cpu_s"] and x["system_cpu_s"])
    superseded_cpu_floor=1675 if (ART/"SUPERSEDED_DEBUG_MODEL.json").is_file() else 0
    value={"recorded_top_level_commands":len(done),
           "host_cpu_reported_seconds":reported_cpu,
           "additional_observed_cpu_seconds_lower_bound":superseded_cpu_floor,
           "host_cpu_seconds_at_least":reported_cpu+superseded_cpu_floor,
           "accounting_scope":"The original superseded child was observed at CPU 27:55 before termination. The child's final CPU usage, the interrupted L07 session, and container-side CPU are unavailable. GPU wrapper wall time includes container startup.",
           "unmeasured_top_level_wall_s_for":[x["id"] for x in done if not x["wall_time_s"]],
           "sum_measured_host_wall_s":sum(float(x["wall_time_s"]) for x in done if x["wall_time_s"]),
           "parallel_elapsed_job_union_s":union,
           "peak_rss_kib":max(int(x["max_rss_kib"]) for x in done if x["max_rss_kib"]),
           "failed_top_level_commands":[x["id"] for x in done if x["exit_code"]!="0"],
           "retained_bytes_before_closure":used, "scratch_bytes_at_close":scratch,
           "limits":{"retained_bytes":main,"scratch_bytes":scratch_cap,"wall_limit":None},
           "public_artifact_commands":read(ART/"VERIFIED.json")["paper_execution_counts"],
           **each, "gpu_jobs":1, "gpu_wrapper_wall_s":next(float(x["wall_time_s"]) for x in done if x["id"]=="capture_one_real_tail"),
           "replays":2,"pure_gemm_timeloop_calls":1,"synthesis_runs":0,"downloads_completed":3}
    write(ART/"BUDGET_USED.json",value)
    print(value)
    return value

def gate(k,result,files,reason):
    return {"id":k,"result":result,"limitation":reason,
            "evidence":[{"path":f,"sha256":sha(RUN/f),"description":reason} for f in files]}

def status(paper,timing,ranking):
    costs=account()
    gates=[
        gate("SPARSELOOP_PUBLIC_CORE","pass",["derived/PAPER_SCORES.json","derived/PAPER_RESULTS.csv"],
             "Five groups of author artifact and provided references, bounded to public cases."),
        gate("SPARSELOOP_FULL_SCNN_REFERENCE","blocked",[],"SCNN Fig.11 custom independent reference missing from the public artifact."),
        gate("REAL_GEMM_DMA_IDENTITY","pass",["derived/REAL_TENSOR_IDENTITY.json","derived/REAL_NUMERICAL_MATCH.json"],"Same real P3 tile, original numerical tolerance, no GPU timing imported."),
        gate("LOCAL_ARRAY_DMA_HELDOUT","pass",["derived/TIMING_PAIR_84_85_86.json","derived/SERVICE_ADMISSION.json"],"Matched local reference under declared clocks and supply. No target frequency or whole chip validation."),
        gate("REPLAY_CONDITIONAL_AB","pass",["derived/AB_RERANK.json"],"Independent service checks then original event scheduling. Overall ranking remains conditional."),
        gate("INDEPENDENT_WHOLE_TARGET_TIMING_PPA","not_run",[],"New hardware implementation, independent end-to-end timing, target clock and PPA absent."),
    ]
    if paper["fig12_remaining_release_points"]:
        gates.append(gate("FIG12_REMAINING_MASK_RUNS","blocked",["derived/PAPER_SCORES.json","derived/L07_INTERRUPTION.json"],"L07 exact mask left no statistics after the session exited. The frozen mask launch limit was reached."))
    result={"schema_version":"1.0","phase":"P4","run_id":RUN.name,"status":"partial",
            "scope":"Official analytical reproduction, actual FP32 local RTL evidence, qualified two-candidate event replay, and three-level DSE analysis. Whole-target evaluation remains open.",
            "gates":gates,
            "science_claims":[
                {"claim":"Local mechanism-derived array and DMA durations meet 5% on prospective supported keys.","status":"supported","evidence_ids":["REAL_GEMM_DMA_IDENTITY","LOCAL_ARRAY_DMA_HELDOUT"]},
                {"claim":"The preferred SRAM size is determined for the physical target.","status":"inconclusive","evidence_ids":["REPLAY_CONDITIONAL_AB","INDEPENDENT_WHOLE_TARGET_TIMING_PPA"]}],
            "blockers":["SCNN exact paper baseline not in author artefact.","Full target support and independent timing including CPU, SRAM service, D2D, DRAM and PPA pending."],
            "costs":{"wall_time_s":costs["parallel_elapsed_job_union_s"],
                     "architectural_runs":sum(costs["public_artifact_commands"].values())+3,
                     "rtl_runs":costs["rtl_simulations"],"synthesis_runs":0},
            "next_steps":["Measure realistic shared-port and DDR/D2D count and response time on a true window.",
                          "Reconcile exposed CPU SQ/writes and verify native timer, then validate a new natural reuse interval.",
                          "Freeze full-workload quality and independently check candidate rankings before P6/P8 claims."]}
    jsonschema.Draft7Validator(read(SCHEMA)).validate(result)
    write(PHASE/"phase_status.json",result)

def seal():
    events=[json.loads(line) for line in (RUN/"commands.log").read_text().splitlines()]
    assert Counter(x["event"] for x in events)["start"]==Counter(x["event"] for x in events)["finish"]
    work=RUN/"runtime/work"
    assert not any(work.rglob("*.f32")) and not any(work.rglob("*.memh"))
    for path in [RUN/"THREE_FIDELITY_DSE_CN.md",PHASE/"PHASE_REPORT.md",RUN/"REPRODUCE.md"]:
        for link in re.findall(r"\[[^\]]+\]\(([^)]+)\)",path.read_text()):
            if "://" not in link:
                assert (path.parent/link).exists(),(path,link)
    files={str(p.relative_to(RUN)):{"bytes":p.stat().st_size,"sha256":sha(p)}
           for p in sorted(RUN.rglob("*")) if p.is_file() and not p.is_symlink()
           and work not in p.parents and p!=RUN/"manifest.json"}
    write(RUN/"manifest.json",{"run_id":RUN.name,"date_utc":datetime.now(timezone.utc).isoformat(),
                               "bytes_retained_including_manifest_metadata":allocated(RUN)-allocated(work),
                               "artifacts":files,"closure_argv":[sys.executable,"-B","tools/close_round.py","seal"]})
    for name,p in files.items():
        assert sha(RUN/name)==p["sha256"],name
    print("Manifest validated",len(files),"files",allocated(RUN)-allocated(work),"retained bytes")

def main():
    if sys.argv[1]=="seal":
        seal()
    else:
        a,b,c=[read(ART/n) for n in ("PAPER_SCORES.json","TIMING_PAIR_84_85_86.json","AB_RERANK.json")]
        status(a,b,c)
        report(a,b,c)

if __name__ == "__main__":
    main()

