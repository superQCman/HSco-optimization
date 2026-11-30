"""Generate the phase reports, acceptance register and measured budget ledger."""
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re

from jsonschema import Draft7Validator

RUN = Path(__file__).resolve().parents[1]
RUN_ID = RUN.name


def read(path):
    return json.loads((RUN / path).read_bytes())


def put(path, content):
    (RUN / path).write_text(content.strip() + "\n", encoding="utf-8")


def save(path, value):
    put(path, json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False))


def sha(path):
    digest = hashlib.sha256()
    with (RUN / path).open("rb") as file:
        for part in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def evidence(path, description=None):
    return {"path": path, "sha256": sha(path), "description": description or Path(path).name}


def gate(name, result, paths, limitation=None):
    return {"id": name, "result": result, "evidence": [evidence(p) for p in paths], "limitation": limitation}


def scientific(q, status, codes):
    return {"claim": q, "status": status, "evidence_ids": codes}


def phase_status(phase, scope, gates, claims, blockers, steps, costs):
    return {
        "schema_version": "1.0", "phase": phase, "run_id": RUN_ID, "status": "partial",
        "scope": scope, "gates": gates, "science_claims": claims, "blockers": blockers,
        "costs": costs, "next_steps": steps,
    }


def command_costs():
    counts = defaultdict(Counter)
    with (RUN / "cost_ledger.csv").open() as stream:
        for row in csv.DictReader(stream):
            phase = counts[row["phase"]]
            phase["logged_commands"] += 1
            phase["wall_time_s"] += float(row["wall_time_s"])
            phase["command_nonzero_exit_count"] += int(row["exit_code"]) != 0
            if row["user_cpu_s"] and row["system_cpu_s"]:
                phase["logged_child_cpu_s"] += float(row["user_cpu_s"]) + float(row["system_cpu_s"])
            if row["max_rss_kib"]:
                phase["peak_logged_child_rss_kib"] = max(phase["peak_logged_child_rss_kib"], int(row["max_rss_kib"]))
    gpu = {
        "P0": "raw/P0/td_gpu_one_action.log", "P2": "raw/P2/td_paired_capture.log",
        "P3": "raw/P3/tiled_functional_reference.log",
    }
    report = {}
    for k in ("P0", "P1", "P2", "P3"):
        c = counts[k]
        seconds = float(re.search(r"^gpu_container_wall_s=([0-9.]+)", (RUN / gpu[k]).read_text(), re.M)[1]) if k in gpu else 0
        report[k] = {
            "wall_time_s": round(c["wall_time_s"], 6),
            "logged_commands": c["logged_commands"],
            "command_nonzero_exit_count": c["command_nonzero_exit_count"],
            "measured_shell_child_cpu_s": round(c["logged_child_cpu_s"], 3),
            "measured_shell_child_cpu_core_h": round(c["logged_child_cpu_s"] / 3600, 9),
            "peak_measured_shell_child_rss_kib": c["peak_logged_child_rss_kib"],
            "gpu_container_launches": int(k in gpu),
            "single_device_container_allocated_s": seconds,
            "gpu_allocated_h": round(seconds / 3600, 9),
            "container_cpu_s": None if k in gpu else 0,
            "gpu_vram_peak_bytes": None,
            "architectural_runs": 0,
            "rtl_runs": 0,
            "synthesis_runs": 0,
            "analytic_real_replays": 2 if k == "P3" else 0,
            "cache_hits": 0 if k == "P3" else None,
        }
    return report


def reports():
    audit = "workloads/tdmpc2_adarep/trace_audit.json"
    trace = "workloads/tdmpc2_adarep/semantic_trace.jsonl"
    paired = "raw/P2/td_capture/paired.json"
    state = "workloads/tdmpc2_adarep/state_manifest.json"
    tile = "raw/P3/tiled_reference/equivalence.json"
    checks = "raw/P3/mechanism_suite.log"
    res_a = "derived/candidate_A/evaluation_result.json"
    res_b = "derived/candidate_B/evaluation_result.json"
    pair_path = "derived/PAIR_COMPARISON.json"
    event_check = "raw/P3/verify_event_streams.log"
    pair = read(pair_path)
    td = read(audit)
    num = read(tile)
    a, b = pair["candidates"]
    costs = command_costs()
    gates = {
        "P0": [
            gate("A01", "blocked", ["manifest.json", "environment/td_source.sha256", "raw/P0/direct_git_provenance.log"],
                 "The workspace has no Git commit or reconstructable dirty patch. Input-byte and vendor pins are available."),
            gate("P0-seed106-smoke", "pass", ["raw/P0/td_gpu_one_action.log"]),
            gate("P0-assets", "pass", ["CAPABILITY_MATRIX.csv", "EXISTING_EVIDENCE_INDEX.csv", "raw/P0/particle_artifacts.log"]),
            gate("A32", "pass", ["configs/BUDGET_LOCK.yaml", "raw/P0/td_gpu_one_action.log"]),
        ],
        "P1": [
            gate("A02", "pass", ["VARIABLE_EFFECTS.csv", checks, pair_path],
                 "SRAM is the only varied hardware parameter. Tiling derives from the feasible capacity."),
            gate("A03", "blocked", ["OPERATOR_SUPPORT.csv", "ARCHITECTURE_SPEC.md", "raw/P0/backend_inventory.log"],
                 "FP32 source/reference arithmetic verified. CPU ISA timing backend and target FP32 RTL are absent."),
            gate("A04", "pass", ["raw/P1/freeze_design_and_scope.log", checks]),
        ],
        "P2": [
            gate("A05", "pass", [audit, "raw/P0/td_source_historical_hash.log", "raw/P2/td_paired_capture.log"]),
            gate("A06", "pass", [audit, trace, "raw/P2/derive_real_ir.log"]),
            gate("A07", "fail", [paired, tile],
                 "Instrumented source is exact, tiled reference rollouts differ from the captured source from step 3."),
            gate("A08", "pass", [state, "configs/TD_SCENARIO.json"]),
            gate("A09", "pass", [paired, pair_path],
                 "One ordered pair. Bitwise value digest is archived. Wall-time overhead is descriptive."),
        ],
        "P3": [
            gate("A10", "pass", [checks]),
            gate("A11", "pass", [checks, event_check]),
            gate("A12", "pass", [checks, pair_path, event_check]),
            gate("A13", "pass", [event_check, pair_path], "Addressless DRAM storage and scope-boundary retirements."),
            gate("A14", "pass", [checks, pair_path, tile], "Exact blocking and isolated GEMM tolerance checked. Full control quality gate below failed."),
            gate("A15", "pass", [checks, event_check, pair_path], "Event queue and FIFO proof in assumed model. Detailed fabric/DRAM backend still missing."),
            gate("A16", "pass", [checks, event_check], "Separate transfer events and queue duration, no calibrated target CPI."),
            gate("A17", "pass", [event_check, pair_path]),
            gate("A18", "pass", [event_check, audit],
                 "Offline trace replay. Branch bodies release after monitor visibility; mapper receives only current call shape and fixed config."),
            gate("P3-real-counterfactual-quality", "fail", [tile, res_a, res_b]),
            gate("A32", "pass", ["configs/BUDGET_LOCK.yaml", "raw/P3/tiled_functional_reference.log", pair_path]),
        ],
    }
    claims = {
        "P0": [scientific("已有单卡环境和本地 Walker 权重可执行", "supported", ["P0-seed106-smoke"])],
        "P1": [scientific("SRAM 档位改变实际分块与搬移", "supported", ["A02"]),

               scientific("目标芯片 ISA 时序与 PPA", "inconclusive", ["A03"])],
        "P2": [scientific("本次轨迹实际出现偏差重规划和计划复用", "supported", ["A06"]),
               scientific("计划耗尽和非有限监控触发", "not_observed", ["A06"]),
               scientific("原始 H100 与分块参考语义轨迹可复用", "contradicted", ["A07"])],
        "P3": [scientific("两个 SRAM 档在相同输入图上产生可复算的条件性事件差异", "supported", ["A14", "A15", "A17"]),
               scientific("原始分支序列可作为两个候选的闭环功能轨迹", "contradicted", ["P3-real-counterfactual-quality"]),
               scientific("模型时延准确与选型质量", "inconclusive", ["A17"])],
    }
    scopes = {
        "P0": "工作区资产、原始证据、实际单步模型烟测。目标后端按已找到的资产核验。",
        "P1": "冻结 16 步早期窗口、两档 SRAM、一个软件模板、FP32 功能比对和预算。合法性限声明的事件拓扑。",
        "P2": "H100 Walker-walk seed 106 真连续轨迹和 55 类 ATen 的逻辑 IR。",
        "P3": "同一真实轨迹的两个条件性 CPU/NPU 事件展开、逐事件复核及两候选数值回放。",
    }
    blockers = {
        "P0": ["工作区没有 Git 元数据。", "未发现现成的目标 CPU/NPU/D2D/DRAM 后端、RTL 或综合库。",
               "Cosmos＋WorldCache 的配对复用记录未建立，WorldParticle 本轮只做资产审计。"],
        "P1": ["目标 CPU 指令/CPI、FP32 阵列 RTL 和工艺参数缺失。PPA 约束和独立准确性未知。"],
        "P2": ["源采集精确复现。闭环分块参考在 3 步开始超容差，源分支复用不通过。"],
        "P3": ["两候选的闭环质量门未过，target_latency_s=null。目标服务参数均未标定。",
               "闭环对调度和累加数值顺序敏感，缺乏可信的目标实现或等价映射。"],
    }
    nexts = {
        "P0": ["有可用 Git 检出时补齐工作区 commit 和 dirty patch。"],
        "P1": ["先固定一个共同 FP32 执行语义并核对两个 SRAM 档的质量。保留现有硬件范围。"],
        "P2": ["在下一轮预算内用两候选共同的分块功能语义采一次原生连续轨迹，保留未观察到的分支。"],
        "P3": ["确认共同 FP32 参考、两档闭环逐步一致与采集无扰动后，再对同一新轨迹重算两档。"],
    }
    details = {
        "P0": "三种 TD checkpoint 摘要一致，Walker 单步运行通过。H100 在当前主机直连已验证。Cosmos 核心快照与 WorldCache 源码、WorldParticle 作者代码、权重、数据与历史 CSR 证据均已登记。",
        "P1": "仅 npu_sram_bytes_per_tile 放开。A 480 KiB、B 640 KiB。两组有效配置的完整哈希由冻结入口写出。CPU 单核运行、D2D、DRAM、阵列与 FP32 数值语义固定在声明范围。",
        "P2": f"{td['steps']} 个连续控制步、{td['aten_operator_count']:,} 次 ATen 调用。初次规划 1，偏差重规划 14，复用 1。参考采集配对动作、观测、回报和分支一致。",
        "P3": f"A 核对 {a['event_count']:,} 个事件，B 核对 {b['event_count']:,} 个事件。两个流对应同一真实逻辑窗口。由于功能复核失败，两项只保留 uncalibrated 条件性时延与机制差异。",
    }
    phase_links = {
        "P0": "../../ENVIRONMENT_AUDIT.md",
        "P1": "../../ARCHITECTURE_SPEC.md",
        "P2": "../../workloads/tdmpc2_adarep/DYNAMICITY_EVIDENCE.md",
        "P3": "../../P3_TD_MINIMAL_LOOP.md",
    }
    manifest = read("manifest.json")
    manifest["git"]["reason"] = "Direct host has no .git directory at the root, and root and historical project both fail git rev-parse."
    manifest["p0_direct_git_evidence"] = "raw/P0/direct_git_provenance.log"
    manifest["source_fingerprint_list_sha256"] = sha("environment/td_source.sha256")
    manifest["effective_config_hashes"] = {x["candidate"]: x["effective_config_hash"] for x in (a,b)}
    manifest["trajectory_sha256"] = pair["candidates"][0]["trace_hash"]
    manifest["logical_ir_file_sha256"] = pair["logical_ir_file_sha256"]
    manifest["phase_status_paths"] = {p: f"phases/{p}/phase_status.json" for p in scopes}
    manifest["artifact_index"] = "EVIDENCE_INDEX.csv"
    # P0's manifest checksum must refer to this final manifest.
    save("manifest.json", manifest)
    gates["P0"][0]["evidence"][0] = evidence("manifest.json")
    schema = Draft7Validator(read("configs/task_pack/schemas/phase_status.schema.json"))
    for p in scopes:
        item = phase_status(p, scopes[p], gates[p], claims[p], blockers[p], nexts[p], costs[p])
        schema.validate(item)
        save(f"phases/{p}/phase_status.json", item)
        verdict = ["| 验收 | 结果 | 证据 |", "|---|---|---|"]
        for g in gates[p]:
            urls = "、".join(f"[{Path(e['path']).name}](../../{e['path']})" for e in g["evidence"])
            verdict.append(f"| {g['id']} | {g['result']} | {urls} |")
        science = "\n".join(f"- {c['status']} · {c['claim']}" for c in claims[p])
        gaps = "\n".join("- " + gap for gap in blockers[p])
        next_tasks = "\n".join("- " + n for n in nexts[p])
        cost = costs[p]
        put(f"phases/{p}/PHASE_REPORT.md", f"""
# {p} 阶段报告

本阶段为 `partial`。{scopes[p]}

{details[p]} [对应材料]({phase_links[p]})

## 实际命令与结果

{chr(10).join(verdict)}

完整命令、实际返回码和原始日志索引见 [commands.log](../../commands.log)。

## 科学状态

{science}

## 成本

已计量命令墙钟之和 {cost['wall_time_s']:.3f} s，宿主命令进程 CPU {cost['measured_shell_child_cpu_s']:.3f} core·s，单 GPU 容器时段 {cost['single_device_container_allocated_s']:.3f} s。各行 RSS 指宿主计量进程，GPU 峰值与容器进程实际 CPU 未测。实际架构详细仿真、RTL 与综合均为 0 次。详见 [预算汇总](../../derived/BUDGET_USED.json) 和 [成本流水](../../cost_ledger.csv)。

## 阻塞与下一步

{gaps}

{next_tasks}
""")
    budget = {
        "first_invocation_lock": "configs/BUDGET_LOCK.yaml",
        "meter_scope": "Command ledger through report generation. Counts exclude unmetered attachment preflight and this reporting command.",
        "cpu_core_hours_scope": "Recorded host child user + system seconds; Docker process CPU and peak RSS/VRAM unavailable.",
        "gpu_hours_scope": "Dedicated device allocation from container launch through exit, not active kernel time.",
        "phases": costs,
        "totals": {
            "actual_real_smoke_scenarios_by_workload": {"tdmpc2_adarep": 1, "cosmos_worldcache": 0, "worldparticle": 0},
            "hardware_configs_evaluated": 2,
            "architectural_smoke_runs": 0,
            "rtl_runs": 0,
            "synthesis_runs": 0,
            "gpu_container_launches": 3,
            "gpu_job_peak_concurrency": 1,
            "gpu_container_allocated_s": round(sum(x["single_device_container_allocated_s"] for x in costs.values()), 6),
            "gpu_allocated_h": round(sum(x["single_device_container_allocated_s"] for x in costs.values()) / 3600, 9),
            "measured_shell_child_cpu_core_h": round(sum(x["measured_shell_child_cpu_s"] for x in costs.values()) / 3600, 9),
            "peak_measured_shell_child_rss_kib": max(x["peak_measured_shell_child_rss_kib"] for x in costs.values()),
            "paid_cloud_resources": 0,
            "uploaded_weights_bytes": 0,
        },
        "consumed_and_remaining": {
            "P0_jobs": [1, 0],
            "P2_paired_passes": [2, 0],
            "P3_tiled_passes": [2, 0],
            "P3_real_analytic_evaluations": [2, 0],
            "architectural_smoke_first_invocation": [0, 8],
        },
    }
    save("derived/BUDGET_USED.json", budget)
    positions = defaultdict(list)
    for phase, phase_gates in gates.items():
        for g in phase_gates:
            positions[g["id"]].append((phase, g))
    with (RUN / "ACCEPTANCE_RESULTS.csv").open("w", newline="") as stream:
        output = csv.writer(stream)
        output.writerow(["acceptance_id", "phase", "result", "evidence", "limitation"])
        for i in range(1, 33):
            key = f"A{i:02d}"
            if not positions[key]:
                output.writerow([key, "later", "not_run", "", "Outside the authorized P0–P3 run; no stage pass asserted"])
            for phase, g in positions[key]:
                output.writerow([key, phase, g["result"], "|".join(e["path"] for e in g["evidence"]), g["limitation"]])
        for k in ("P0-seed106-smoke", "P0-assets", "P3-real-counterfactual-quality"):
            for phase, g in positions[k]:
                output.writerow([k, phase, g["result"], "|".join(e["path"] for e in g["evidence"]), g["limitation"]])
    by_work_a, by_work_b = a["traffic_and_work"], b["traffic_and_work"]
    delta = pair["B_minus_A"]
    table = f"""
| 项目 | 候选 A | 候选 B |
|---|---:|---:|
| 每 Tile SRAM 配置 | 480 KiB | 640 KiB |
| 单 Tile 峰值驻留 | {a['peak_bytes_by_pool']['sram.0']:,} B | {b['peak_bytes_by_pool']['sram.0']:,} B |
| 有效配置哈希 | `{a['effective_config_hash']}` | `{b['effective_config_hash']}` |
| GEMM 输出块数 | {by_work_a['gemm_blocks']:,} | {by_work_b['gemm_blocks']:,} |
| 有效 FP32 MAC | {by_work_a['npu_macs']:,} | {by_work_b['npu_macs']:,} |
| D2D 有效负载 | {by_work_a['d2d_message_payload_bytes']:,} B | {by_work_b['d2d_message_payload_bytes']:,} B |
| D2D 线传字节 | {by_work_a['d2d_wire_bytes']:,} B | {by_work_b['d2d_wire_bytes']:,} B |
| 事件完成时刻 | {a['makespan_ticks']:,} ticks | {b['makespan_ticks']:,} ticks |
| 未标定的条件性窗口时延 | {a['conditional_s']:.9f} s | {b['conditional_s']:.9f} s |
| 通过质量门的目标时延 | null | null |
""".strip()
    put("P3_TD_MINIMAL_LOOP.md", f"""
# P3 最小目标事件回放

两档在声明的结构和容量内均可展开。统一输入逻辑轨迹哈希为 `{a['trace_hash']}`，逻辑 IR 文件哈希为 `{pair['logical_ir_file_sha256']}`。软件模板、权重、精度和 16 步控制窗口一致。所有时间解算使用 36,000,000,000 ticks/s。

{table}

B 少 41,760 个块，D2D 有效负载少 10,849,511,520 B。对逻辑 op 204 的真实 512×512×512 带偏置 GEMM，M×N 的子块由 64×128 改为 128×128。两者均为 134,217,728 MAC，32→16 个块，D2D 负载 13,647,872→9,445,376 B。容量影响可追至配置读取、分块、逐块重复权重和 DMA/D2D 服务。两档最终 DRAM 语义存储峰值相同，812,562,172 B，释放按采集到的作用域边界保守处理。

事件复核逐行读取两份原始压缩 JSONL，累计 A {a['event_count']:,}、B {b['event_count']:,} 行。检查内容包括前驱就绪、数据版本、Tile 容量与释放、二维分块覆盖、通信协议字节、资源竞争、时钟与动作完成。D2D 队列的服务结束事件约束后续 DMA 和计算。定向合成套件 7 项通过。指标由最终动作时间得到，队列合计独立记录。

每个候选各比较 {num['A']['gemm_comparisons']:,} 个实际分块 GEMM，均满足预设容差。闭环动作在第 3 步超容差，14–15 步的分支或游标不一致。A 和 B 的分块功能序列逐步相同，均没有观测到复用。原始 eager 轨迹在第 14 步有自然复用。两组结果的 `functional=infeasible`、`result_status=invalid`，`target_latency_s=null`。上表仅计算固定原轨迹的条件性机制差异，B−A 为 {delta['conditional_s']:.9f} s（{delta['conditional_percent_of_A']:.2f}%）。CPU、NPU、DMA、D2D、DRAM 服务参数未标定，面积、能量、功耗与 PPA 可行性未知。

[候选 A 评价](derived/candidate_A/evaluation_result.json) · [候选 B 评价](derived/candidate_B/evaluation_result.json) · [原始 A 事件](derived/candidate_A/physical_events.jsonl.gz) · [原始 B 事件](derived/candidate_B/physical_events.jsonl.gz) · [复算](derived/PAIR_COMPARISON.json) · [闭环数值证据]({tile})
""")
    put("FIRST_DELIVERY.md", f"""
# 首轮 P0–P3 交付

## 实际完成与未完成

真实完成资产审计、范围与预算冻结、16 步 TD-MPC2＋AdaReP 源采集、逻辑 IR、两个候选的条件性物理执行、功能与事件验收。各阶段为 `partial`。最小闭环质量门失败，两个候选的有效目标时延均为空。目标后端标定、PPA、完整控制质量、DSE 选型与独立复核尚未完成。

## 能力审计

| 能力 | 状态 | 实际验证 |
|---|---|---|
| 现成目标 CPU / NPU 后端 | missing | 工作区与工具入口均未找到 |
| 现成 NoC/D2D/DRAM 与反馈 | missing | 新增的地址无关事件机制有守恒证据 |
| TD-MPC2＋AdaReP | verified | 真实 rollout、采集配对、实际重规划与复用 |
| Cosmos＋WorldCache | present_unverified | 本地权重、提交与旧 Cosmos baseline 已查，缺同版本 WorldCache 复用原始记录 |
| WorldParticle | present_unverified | fancy_fluid 作者代码、权重、NPZ 和原始历史 CSR 已查，本轮未运行 |
| RTL / 综合库 | missing | 工具、关键 RTL 与库未发现 |

[完整能力表](CAPABILITY_MATRIX.csv) · [环境审计](ENVIRONMENT_AUDIT.md) · [历史原证据](EXISTING_EVIDENCE_INDEX.csv)

## 两个候选的最小配对

`uncalibrated`，使用同一 16 步逻辑轨迹、固定 FP32 和一个软件模板。逻辑轨迹 SHA-256 为 `{a['trace_hash']}`。

{table}

[复算明细](P3_TD_MINIMAL_LOOP.md) · [机器可读差异](derived/PAIR_COMPARISON.json) · [软件与硬件变量](VARIABLE_EFFECTS.csv) · [算子支持](OPERATOR_SUPPORT.csv)

## 动态性与风险

初次规划 1 次，偏差重规划 14 次，复用 1 次。计划耗尽、非有限触发未观察。采集配对精确一致。候选每个 GEMM 达到容差，闭环分支在两个步发生偏离，两个候选共同的功能轨迹不能沿用原始 eager trace 作有效时延评分。未校准的条件性结果可用于核对机制。完整 500 步回报、PPA、误差与选型可靠性仍无本轮证据。详见 [动态性](workloads/tdmpc2_adarep/DYNAMICITY_EVIDENCE.md) 与 [采集开销](workloads/tdmpc2_adarep/PROFILE_OVERHEAD.md)。

## 命令、证据与成本

本地根目录没有 Git 元数据。上游 TD-MPC2 声明版本为 `332f19e4aba4bffe2dc736f45ea7f7bdc585903a`，实际源码、补丁、权重与环境由字节 SHA-256 和镜像 ID 固定。1 个真实场景，2 个硬件配置，0 次详细架构仿真、RTL、综合。3 次单卡容器共 {budget['totals']['gpu_container_allocated_s']:.3f} s（{budget['totals']['gpu_allocated_h']:.5f} GPU·h）。单卡占用时段与宿主计量分列，容器 CPU 与 GPU 峰值未测。

[命令](commands.log) · [预算](derived/BUDGET_USED.json) · [成本流水](cost_ledger.csv) · [验收表](ACCEPTANCE_RESULTS.csv) · [复现](REPRODUCE.md) · [证据索引](EVIDENCE_INDEX.csv)

## 下一轮最小目标

先冻结新预算，用 A/B 已呈一致的分块 FP32 功能语义重新采一条配对真实轨迹。验证原生动作、分支和观测跨 A/B 保持一致，自然分支照实保留。通过后重算有资格的两档目标事件，再开启局部校准。
""")
    selection = [
        "manifest.json", "environment/td_source.sha256", "environment/git_snapshot.txt",
        "ARCHITECTURE_SPEC.md", "CAPABILITY_MATRIX.csv", "EXISTING_EVIDENCE_INDEX.csv", "QUALITY_AND_SCOPE.md",
        "configs/BUDGET_LOCK.yaml", "configs/effective_A.json", "configs/effective_B.json",
        "OPERATOR_SUPPORT.csv", "VARIABLE_EFFECTS.csv", "ACCEPTANCE_RESULTS.csv",
        "raw/P0/direct_git_provenance.log", "raw/P0/td_gpu_one_action.log", trace, paired, state,
        "workloads/tdmpc2_adarep/logical_ir.json", audit, checks, tile, event_check, pair_path,
        res_a, res_b, "derived/candidate_A/physical_events.jsonl.gz", "derived/candidate_B/physical_events.jsonl.gz",
        "P3_TD_MINIMAL_LOOP.md", "FIRST_DELIVERY.md", "derived/BUDGET_USED.json", "REPRODUCE.md",
    ]
    selection.extend(f"phases/{p}/{name}" for name in ("phase_status.json", "PHASE_REPORT.md") for p in scopes)
    selection.extend(str(f.relative_to(RUN)) for f in (RUN / "model_snapshot").glob("*") if f.is_file())
    with (RUN / "EVIDENCE_INDEX.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("path", "sha256", "bytes"))
        for p in selection:
            writer.writerow((p, sha(p), (RUN / p).stat().st_size))
    print(json.dumps(budget["totals"], ensure_ascii=False))


if __name__ == "__main__":
    reports()
