"""Build the follow-up report and evidence index from the recorded run."""
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re

from jsonschema import Draft7Validator

RUN = Path(__file__).resolve().parents[1]
PARENT = RUN.parent / "20261126-wm-chiplet-p0-p3"
RAW = "raw/P2/td_capture"
WORKLOAD = "workloads/tdmpc2_adarep"
PAIR = "derived/PAIR_COMPARISON.json"
QUALIFICATION = f"{RAW}/qualification.json"
EQUIVALENCE = f"{RAW}/equivalence.json"
TESTS = "raw/P3/test_mechanisms.log"
VERIFY = "raw/P3/verify_event_streams.log"
BUDGET = "configs/BUDGET_LOCK.json"


def read(name):
    return json.loads((RUN / name).read_bytes())


def write(name, text):
    (RUN / name).write_text(text.strip() + "\n", encoding="utf-8")


def save(name, value):
    write(name, json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2))


def sha(path):
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def pin(name):
    return {"path": name, "sha256": sha(RUN / name), "description": Path(name).name}


def write_csv(path, keys, rows):
    with path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def update_capability_and_variables():
    parent = f"../{PARENT.name}"
    with (PARENT / "CAPABILITY_MATRIX.csv").open() as inp:
        reader = csv.DictReader(inp)
        capabilities = list(reader)
        keys = reader.fieldnames
    current = {
        "workspace_git_commit_and_dirty_patch": ("blocked", "Git metadata remains unavailable in the workspace. Input bytes and upstream pins verified.", "raw/P0/provenance_and_policy.log;environment/td_source.sha256", "Commit and dirty patch are null"),
        "local_H100_reference": ("verified", "One idle H100 ran three sequential offline passes from the pinned local image", "raw/P2/capture_paired_01.log", "CUDA functional reference"),
        "P3_conditional_event_replay": ("verified", "Two fully qualified same-trace analytic event results passed raw-event checks", VERIFY + ";" + PAIR, "Uncalibrated latency and modeled topology"),
        "P3_tiled_FP32_functional_GEMM": ("verified", "Both physical layouts use the common FP32 subtiles. All individual and rollout gates passed.", EQUIVALENCE, "Scope is the H100 functional reference and observed shapes"),
        "P3_full_trace_reuse": ("verified", "A light A captured and B light match at all 32 steps with paired operator and state evidence", QUALIFICATION, "Same Walker seed window and functional arithmetic only"),
    }
    for row in capabilities:
        cap = row["capability"]
        if cap in current:
            row["status"], row["actual_observation"], row["raw_evidence"], row["scope_or_gap"] = current[cap]
        else:
            row["raw_evidence"] = ";".join(f"{parent}/{p}" for p in row["raw_evidence"].split(";"))
            row["scope_or_gap"] += " (parent audit)"
    write_csv(RUN / "CAPABILITY_MATRIX.csv", keys, capabilities)
    with (PARENT / "VARIABLE_EFFECTS.csv").open() as inp:
        reader = csv.DictReader(inp)
        variables = list(reader)
        fields = reader.fieldnames
    for row in variables:
        if row["variable"] == "M and N tiling":
            row["structure_or_PPA"] = "fixed FP32 arithmetic subtiles with exact paired functional rollout; modeled physical blocks"
        if row["variable"] == "precision weights quality thresholds":
            row["event_and_cost_effect"] = "full fixed FP32 arithmetic layout at both capacities; exact paired results"
            row["structure_or_PPA"] = "paired closure passed for this scenario"
    write_csv(RUN / "VARIABLE_EFFECTS.csv", fields, variables)


def budget_summary():
    locked = read(BUDGET)
    by_phase = defaultdict(lambda: defaultdict(float))
    with (RUN / "cost_ledger.csv").open() as fp:
        for job in csv.DictReader(fp):
            d = by_phase[job["phase"]]
            d["wall_time_s"] += float(job["wall_time_s"])
            d["cpu_core_seconds"] += float(job["user_cpu_s"] or 0) + float(job["system_cpu_s"] or 0)
            d["peak_child_rss_kib"] = max(d["peak_child_rss_kib"], int(job["max_rss_kib"] or 0))
            d["commands"] += 1
            d["nonzero_exits"] += int(job["exit_code"] != "0")
    gpu_log = (RUN / "raw/P2/capture_paired_01.log").read_text()
    gpu_sec = float(re.search(r"^gpu_container_wall_s=([0-9.]+)", gpu_log, re.M)[1])
    actual_launches = len(list((RUN / "raw/P2").glob("capture_paired_*.log")))
    jobs_started = len(re.findall(r"^rollout_started ", gpu_log, re.M))
    assert actual_launches == 1 and jobs_started == 3
    assert gpu_sec < locked["P2"]["launch_timeout_s"] and actual_launches <= locked["P2"]["max_launch_attempts"]
    assert jobs_started <= locked["P2"]["max_started_rollouts"]
    resources = read(f"{RAW}/capture_resources.json")
    times = {name: read(f"derived/candidate_{name}/evaluation_result.json")["cost"] for name in "AB"}
    assert all(time["evaluator_wall_time_s"] < locked["P3"]["evaluator_timeout_s"] for time in times.values())
    measured_scope_cpu_seconds = sum(x["cpu_core_seconds"] for x in by_phase.values()) + resources["process_cpu_s"]
    budget = {
        "locked_file": BUDGET, "script_cost_scope": "Host command CPU and wall time through report start, excluding non-timed preflight.",
        "phase_host_commands": by_phase,
        "real_scenarios": 1, "trace_steps": 32, "functional_rollouts": jobs_started,
        "gpu_container_launches": actual_launches, "peak_concurrent_gpu_jobs": 1,
        "gpu_allocation_seconds": gpu_sec, "gpu_allocation_hours": gpu_sec / 3600,
        "reference_process": resources, "measured_cpu_core_seconds_including_reference_process": measured_scope_cpu_seconds,
        "measured_cpu_core_hours_including_reference_process": measured_scope_cpu_seconds / 3600,
        "detailed_sim_runs": 0, "rtl_runs": 0, "synthesis_runs": 0,
        "analytic_evaluations": times, "mechanism_test_attempts": 1, "event_verifier_attempts": 1,
        "remaining_analytic_evaluations": locked["P3"]["max_real_analytic_evaluations"] - len(times),
    }
    save("derived/BUDGET_USED.json", budget)
    return budget


def generate_phases(budget):
    gates = {
        "P0": [
            ("A01", "blocked", ["raw/P0/provenance_and_policy.log", "environment/td_source.sha256"], "Workspace has no Git metadata"),
            ("parent-audit", "pass", ["CAPABILITY_MATRIX.csv", "raw/P0/inherit_audit_evidence.log"], None),
        ],
        "P1": [
            ("A02", "pass", ["VARIABLE_EFFECTS.csv", PAIR], "One active search variable, SRAM per Tile"),
            ("A03", "blocked", ["OPERATOR_SUPPORT.csv", EQUIVALENCE], "FP32 functional checks passed. Target ISA cycle and RTL mechanisms remain unavailable"),
            ("A04", "pass", ["raw/P1/freeze_followup_inputs.log", TESTS], None),
        ],
        "P2": [
            ("A05", "pass", [QUALIFICATION, "raw/P2/capture_paired_01.log"], None),
            ("A06", "pass", [QUALIFICATION, f"{WORKLOAD}/trace_audit.json"], None),
            ("A07", "pass", [EQUIVALENCE, QUALIFICATION], "Paired common-FP32 case only"),
            ("A08", "pass", [f"{WORKLOAD}/state_manifest.json", "configs/TD_SCENARIO.json"], None),
            ("A09", "pass", [f"{RAW}/paired.json", QUALIFICATION], "Ordered single pair"),
        ],
        "P3": [
            ("A10", "pass", [TESTS], None),
            ("A11", "pass", [TESTS, VERIFY], None),
            ("A12", "pass", [TESTS, VERIFY], None),
            ("A13", "pass", [PAIR, VERIFY], "Modeled address-independent memory"),
            ("A14", "pass", [PAIR, QUALIFICATION], None),
            ("A15", "pass", [TESTS, PAIR, VERIFY], "Modeled communication queues"),
            ("A16", "pass", [TESTS, VERIFY], None),
            ("A17", "pass", [PAIR, VERIFY], None),
            ("A18", "pass", [VERIFY, f"{WORKLOAD}/trace_audit.json"], "Offline replay with predecessor visibility gates"),
            ("A32", "pass", [BUDGET, "derived/BUDGET_USED.json"], None),
            ("P3-real-counterfactual-quality", "pass", [EQUIVALENCE, QUALIFICATION, PAIR], None),
        ],
    }
    scopes = {
        "P0": "复验上一轮资产输入、环境与工作区版本。现成目标详细仿真的状态沿用母轮审计。",
        "P1": "冻结 Walker-walk seed 106 的 32 步窗口、两档 SRAM、共享 FP32 算术规则和阶段预算。",
        "P2": "同一环境的 A 轻采、A 详细采与 B 轻采通过逐步比较，输出同一真实连续轨迹及逻辑 IR。",
        "P3": "共享真实轨迹的两个模型级事件回放及独立事件流复算。时延未标定。",
    }
    phases_schema = Draft7Validator(read("configs/task_pack/schemas/phase_status.schema.json"))
    tests = []
    for phase, rows in gates.items():
        status = "partial" if any(result == "blocked" for _, result, _, _ in rows) else "passed"
        blockers = [limit for _, result, _, limit in rows if result == "blocked"]
        claims = {
            "P0": ("上一轮的固定 TD 源码、依赖锁与权重指纹仍一致", "parent-audit"),
            "P1": ("两档 SRAM 使用同一 FP32 算术，产生不同的物理分块", "A02"),
            "P2": ("32 步范围内动作、观测、分支、回报和算子签名匹配", "A07"),
            "P3": ("闭环功能门和声明模型范围内的事件守恒通过", "P3-real-counterfactual-quality"),
        }
        costs = budget["phase_host_commands"][phase]
        phase_status = {
            "schema_version": "1.0", "phase": phase, "run_id": RUN.name, "status": status,
            "scope": scopes[phase],
            "gates": [{"id": key, "result": result, "evidence": [pin(p) for p in paths], "limitation": lim}
                      for key, result, paths, lim in rows],
            "science_claims": [{"claim": claims[phase][0], "status": "supported", "evidence_ids": [claims[phase][1]]}],
            "blockers": blockers, "costs": {
                "wall_time_s": costs["wall_time_s"], "measured_host_cpu_s": costs["cpu_core_seconds"],
                "architectural_runs": 0, "rtl_runs": 0, "synthesis_runs": 0,
                "gpu_allocation_s": budget["gpu_allocation_seconds"] if phase == "P2" else 0,
                "analytic_evaluations": 2 if phase == "P3" else 0,
            },
            "next_steps": ["按后续阶段预算取得独立局部标定数据"] if phase == "P3" else [],
        }
        path = RUN / "phases" / phase
        path.mkdir(exist_ok=True)
        phases_schema.validate(phase_status)
        save(f"phases/{phase}/phase_status.json", phase_status)
        verdicts = []
        for key, result, paths, limit in rows:
            labels = " · ".join(f"[{Path(p).name}](../../{p})" for p in paths)
            verdicts.append(f"| {key} | {result} | {labels} |")
            tests.append({"id": key, "phase": phase, "result": result, "evidence": "|".join(paths), "limitation": limit or ""})
        write(f"phases/{phase}/PHASE_REPORT.md", f"""
# {phase} 阶段报告

状态为 `{status}`。{scopes[phase]}

| 验收 | 结果 | 证据 |
|---|---|---|
{chr(10).join(verdicts)}

{claims[phase][0]}。阶段宿主命令墙钟之和为 {costs['wall_time_s']:.3f} s。原始输出和资源占用可按命令编号复核。[命令](../../commands.log) · [预算实耗](../../derived/BUDGET_USED.json)
""")
    write_csv(RUN / "ACCEPTANCE_RESULTS.csv", ("id", "phase", "result", "evidence", "limitation"), tests)
    return {phase: f"phases/{phase}/phase_status.json" for phase in gates}


def generate_report():
    pair, qual, eq = read(PAIR), read(QUALIFICATION), read(EQUIVALENCE)
    audit, paired = read(f"{WORKLOAD}/trace_audit.json"), read(f"{RAW}/paired.json")
    a, b = pair["candidates"]
    profiles = {name: read(f"configs/effective_{name}.json") for name in "AB"}
    ta, tb = (candidate["traffic_and_work"] for candidate in (a, b))
    paths = qual["paths"]
    budget = budget_summary()
    update_capability_and_variables()
    phases = generate_phases(budget)
    candidates = [read(f"derived/candidate_{name}/evaluation_result.json") for name in "AB"]
    step_completion = [c["conditional_event_replay"]["step_action_completion_ticks"] for c in candidates]
    tick_hz = pair["candidates"][0]["tick_hz"]

    def step_latency(completion, step):
        return completion[str(step)] - (completion[str(step - 1)] if step else 0)

    reuse_equal = all(step_latency(step_completion[0], s) == step_latency(step_completion[1], s) for s in qual["reuse_steps"])
    assert reuse_equal
    reuse_us = step_latency(step_completion[0], qual["reuse_steps"][0]) / tick_hz * 1e6
    table = f"""
| 同一轨迹与软件模板 | A | B |
|---|---:|---:|
| 每 Tile SRAM | 480 KiB | 640 KiB |
| 每 Tile 峰值驻留 | {a['peak_bytes_by_pool']['sram.0']:,} B | {b['peak_bytes_by_pool']['sram.0']:,} B |
| 物理 GEMM 块数 | {ta['gemm_blocks']:,} | {tb['gemm_blocks']:,} |
| 有效 FP32 MAC | {ta['npu_macs']:,} | {tb['npu_macs']:,} |
| D2D 有效负载 | {ta['d2d_message_payload_bytes']:,} B | {tb['d2d_message_payload_bytes']:,} B |
| D2D 线传字节 | {ta['d2d_wire_bytes']:,} B | {tb['d2d_wire_bytes']:,} B |
| 目标动作末尾 tick | {a['makespan_ticks']:,} | {b['makespan_ticks']:,} |
| 目标模型时延 `uncalibrated` | {a['valid_target_latency_s']:.9f} s | {b['valid_target_latency_s']:.9f} s |
| 事件行数 | {a['event_count']:,} | {b['event_count']:,} |
""".strip()
    idxs = ", ".join(str(s) for s in qual["reuse_steps"])
    write(f"{WORKLOAD}/DYNAMICITY_EVIDENCE.md", f"""
# 配对真实轨迹动态性

Walker-walk seed 106 从冷启动执行第 0–31 步。{paths['episode_reset']} 次初始规划，{paths['deviation_exceeded']} 次偏差重规划，{paths['plan_exhausted']} 次计划耗尽重规划，{paths['reuse_suffix']} 次复用。复用步为 {idxs}。非有限监控触发未观察到。规划路径每步 1,845–1,857 次 ATen 调用、14 种 GEMM 形状，复用路径每步 23 次调用、2 种 GEMM 形状。轨迹保留 {sum(s['recorded_index_lists'] for s in audit['per_step'])} 份动态索引数组与存储依赖，缺失步数为 {audit['missing_control_steps']}。

A 轻采、A 详细采及 B 轻采的动作、观测和回报位模式完全相同。分支、游标、MuJoCo 和控制器状态、随机数状态、ATen 形状、标量参数与索引签名逐步一致。新参考的前 16 步与上一轮 A 分块功能回放逐位匹配。32 步部分回报为 {audit['partial_return']:.9f}，正式 500 步回报未知。

[语义轨迹](semantic_trace.jsonl) · [逻辑 IR](logical_ir.json) · [原始配对证据](../../{EQUIVALENCE})
""")
    wall = paired["source_only_wall_s"]
    write(f"{WORKLOAD}/PROFILE_OVERHEAD.md", f"""
# 配对采集开销

A 轻采 {wall['A_light']:.3f} s，A 详细采集 {wall['A_capture']:.3f} s，差 {wall['A_capture'] - wall['A_light']:.3f} s（{100 * (wall['A_capture'] / wall['A_light'] - 1):.2f}%）。B 轻采 {wall['B_light']:.3f} s。三次均包含 GPU 功能参考、逐 GEMM 数值检查、状态签名和 MuJoCo 反馈。固定顺序的一次配对仅描述本次采集成本。位模式摘要为 `{qual['rollout_sha256']}`。[采集原始日志](../../raw/P2/capture_paired_01.log) · [配对结果](../../{RAW}/paired.json)
""")
    delta = pair["B_minus_A"]
    write("NEXT_ROUND_REPORT.md", f"""
# TD-MPC2＋AdaReP P3 复验

**本轮 P2、P3 通过。** 一个真实 32 步窗口完成了功能配对、逻辑 IR 和两档 SRAM 的模型评价。最小闭环使用共同的 FP32 参考，目标时延字段已填入未标定的解析事件估计。

## 范围与能力

Walker-walk、seed 106、原作者权重、AdaReP 参数、FP32 和比较容差均沿用上一轮。时间窗由 16 步延长为预先冻结的 32 步，覆盖重置后的观测 0 至动作 31。A 的分块规则固定共同的算术子块，每个输出使用完整 K。B 在 640 KiB 物理块内组合相同的算术子块。目标为单 CPU chiplet 和一个双 Tile NPU chiplet，计时边界排除 MuJoCo 执行与模型加载。

目标 CPU/NPU 指令与详细时序后端、物理 D2D/DRAM、RTL 和综合沿用上一轮的缺项。Cosmos＋WorldCache 与 WorldParticle 仍为资产审计范围。工作区 Git commit 和 dirty patch 仍无法取得，实际源文件、配置和权重指纹已复验。[能力清单](CAPABILITY_MATRIX.csv) · [变量与机制](VARIABLE_EFFECTS.csv) · [算子支持](OPERATOR_SUPPORT.csv) · [冻结配置](configs/TD_SCENARIO.json)

## 真实动态性与功能闭环

32 步中有 {paths['episode_reset']} 次初始规划、{paths['deviation_exceeded']} 次偏差重规划、{paths['plan_exhausted']} 次计划耗尽重规划、{paths['reuse_suffix']} 次自然复用。非有限触发未观察到。{qual['aten_calls']:,} 次 ATen 调用及状态依赖形成同一逻辑 IR。两个候选各通过 {eq['A']['gemm_comparisons']:,} 个 GEMM 的既定 FP32 容差比较。三条闭环的动作、观测、回报、分支、计划游标、随机数和控制器状态逐步匹配。[功能对照]({EQUIVALENCE}) · [轨迹证据]({WORKLOAD}/DYNAMICITY_EVIDENCE.md)

## 两档物理事件结果

{table}

时基为 {tick_hz:,} ticks/s。B 减少 {abs(delta['d2d_payload_bytes']):,} B D2D 负载，B−A 为 {delta['event_model_latency_s']:.9f} s（{delta['event_model_percent_of_A']:.2f}%）。在本窗口的十个复用步，两档逐步模型时延相同，首次复用步均为 {reuse_us:.6f} µs。时延差出现在规划路径。两个候选均为 `approximate / uncalibrated`，独立后端标定、完整控制质量、PPA 和选型验证尚无本轮证据。

- 共同轨迹 SHA-256 为 `{a['trace_hash']}`。
- A 生效配置 SHA-256 为 `{profiles['A']['effective_config_hash']}`，B 为 `{profiles['B']['effective_config_hash']}`。

[复算对照]({PAIR}) · [A 事件](derived/candidate_A/physical_events.jsonl.gz) · [B 事件](derived/candidate_B/physical_events.jsonl.gz)

## 验收、预算与复现

8 项机制单测通过。独立复核扫描 {a['event_count'] + b['event_count']:,} 条事件，核对前驱、存储版本、Tile 容量、MAC、协议流量、精确时钟及末动作。一个真实场景、三次配对执行、两个候选，单卡容器占用 {budget['gpu_allocation_seconds']:.3f} s（{budget['gpu_allocation_hours']:.5f} GPU·h）。容器 Python 进程测得 {budget['reference_process']['process_cpu_s']:.3f} 核秒，设备全局峰值显存未知。详细仿真、RTL、综合均为 0 次。

[实际命令](commands.log) · [预算](derived/BUDGET_USED.json) · [验收表](ACCEPTANCE_RESULTS.csv) · [复现](REPRODUCE.md) · [证据索引](EVIDENCE_INDEX.csv)

下一阶段最小目标是冻结 P4 预算并取得可独立验证的 CPU/GEMM、搬移与存储局部时序样本，先校准事件服务参数。
""")
    manifest = read("manifest.json")
    manifest.update({
        "qualification_path": QUALIFICATION, "trace_sha256": a["trace_hash"],
        "effective_configs": {name: profiles[name]["effective_config_hash"] for name in "AB"},
        "reports": phases, "comparison": PAIR, "artifact_index": "EVIDENCE_INDEX.csv",
    })
    save("manifest.json", manifest)
    files = [
        "manifest.json", "NEXT_ROUND_REPORT.md", "REPRODUCE.md", "CAPABILITY_MATRIX.csv",
        "VARIABLE_EFFECTS.csv", "OPERATOR_SUPPORT.csv", "ACCEPTANCE_RESULTS.csv",
        BUDGET, "derived/BUDGET_USED.json", "environment/td_source.sha256", "environment/frozen_inputs.sha256", PAIR,
        "configs/TD_SCENARIO.json", "configs/effective_A.json", "configs/effective_B.json",
        "raw/P2/capture_paired_01.log", QUALIFICATION, EQUIVALENCE,
        f"{RAW}/paired.json", f"{RAW}/reference_config.json", f"{RAW}/capture_resources.json", TESTS, VERIFY,
    ]
    files.extend(str(f.relative_to(RUN)) for f in sorted((RUN / RAW).glob("*")) if f.name not in {"qualification.json", "equivalence.json", "paired.json", "capture_resources.json", "reference_config.json"})
    files.extend(str(f.relative_to(RUN)) for directory in (RUN / WORKLOAD, RUN / "phases", RUN / "model_snapshot") for f in sorted(directory.rglob("*")) if f.is_file())
    files.extend(f"derived/candidate_{name}/{file}" for name in "AB" for file in ("evaluation_result.json", "physical_events.jsonl.gz"))
    assert len(files) == len(set(files))
    with (RUN / "EVIDENCE_INDEX.csv").open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(("path", "sha256", "bytes"))
        for file in files:
            p = RUN / file
            writer.writerow((file, sha(p), p.stat().st_size))
    print(json.dumps({"status": "P3 passed", "trace": a["trace_hash"], "differences": delta, "budget": budget["gpu_allocation_seconds"]}, ensure_ascii=False))


if __name__ == "__main__":
    generate_report()
