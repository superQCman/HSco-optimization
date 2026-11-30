#!/usr/bin/env python3
"""Write Phase 0 gate evidence from the completed run summaries."""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from fetch_tdmpc2 import sha256


ROOT = Path(__file__).resolve().parents[1]
G4_CAUSE = "没有经过验证且物理预算一致的目标 Chiplet 评价器。"
G3_CAUSE = "缺少满足校验条件的独立资源干预和敏感性实测。"


def read(relative):
    return json.loads((ROOT / relative).read_text())


def evidence(*paths):
    return [{"path": str(path), "sha256": sha256(ROOT / path)} for path in paths if (ROOT / path).is_file()]


def set_gate(record, key, status, reason, *, metrics=(), coverage=None, kind=None, files=()):
    record["gates"][key].update(status=status, reason=reason, metrics=list(metrics), coverage=coverage,
                                evidence_kind=kind, evidence=evidence(*files))


def template(bmk, layer, deployment, quality, implementation, checkpoints):
    record = read("specification/gate_template.json")
    record.update(benchmark=bmk, primary_layer=layer, deployment_status=deployment,
                  quality_status=quality, implementation_kind=implementation, checkpoint_sha256=checkpoints)
    set_gate(record, "G3", "pending", G3_CAUSE)
    set_gate(record, "G4", "blocked", G4_CAUSE, files=("analysis/G4_NOT_ESTABLISHED.md",))
    record["g4_screen_status"] = "blocked"
    return record


def metrics(entry, metric, kind, unit):
    return {"name": metric, "unit": unit, "source_kind": kind, **entry}


def l1_record():
    directory = "analysis/bmk-l1-tdmpc2-adarep"
    formal = f"{directory}/formal"
    summary = read(f"{formal}/summary.json")
    paired = summary["paired_method_effects"]
    checkpoints = {item["task"]: item["sha256"] for item in read("deployment/bmk-l1-tdmpc2-adarep/checkpoint_manifest.json")}
    gate = template("BMK-L1", "L1", "formal_measured", "fail_on_two_tasks", "paper_reproduction", checkpoints)
    gate["protocol_frozen_sha256"] = sha256(ROOT / "protocol_frozen.json")
    gate["sample_manifest"] = evidence(f"{formal}/samples.json")[0]
    gate["hardware_independence"].update(status="conditional_hw_neutral", hw_feedback_detected=False,
                                         scope="当前 H100 和软件配置的静态审计加同机复跑",
                                         evidence=evidence(f"{directory}/g1_independence.md", f"{formal}/g2_overhead.csv",
                                                           f"{formal}/g1_repeatability.json"))
    observation = summary["natural_dynamicity"]
    gate["scope_by_task"] = {}
    physics_file = f"{formal}/counter_summary.json"
    physics = read(physics_file) if (ROOT / physics_file).is_file() else None
    intervention_file = f"{formal}/g3_summary.json"
    intervention = read(intervention_file) if (ROOT / intervention_file).is_file() else None
    walker_g2 = "inconclusive"
    walker_reason = "阶段耗时与逻辑工作量效应已实测。正式 HBM 覆盖与算子建模覆盖尚待核验。"
    if physics is not None:
        walker_g2 = physics["walker_g2_status"]
        walker_reason = physics["walker_g2_reason"]
    walker_g3 = intervention["status"] if intervention is not None else "pending"
    walker_decision = "replace_or_blocked"
    if walker_g2 == "pass":
        walker_decision = "ready_for_DSE" if walker_g3 == "pass" else "characterization_only"
    for task, values in observation.items():
        quality = paired["adarep_normalized_return_change"]["by_task"][task]
        scope = {
            "quality_status": "pass" if task == "walker-walk" else "outside_threshold_point_estimate",
            "G1": {"walker-walk": "pass", "cheetah-run": "inconclusive", "finger-spin": "fail"}[task],
            "G2": walker_g2 if task == "walker-walk" else {"cheetah-run": "inconclusive", "finger-spin": "fail"}[task],
            "G3": walker_g3 if task == "walker-walk" else "pending", "G4": "blocked",
            "decision": walker_decision if task == "walker-walk" else "replace_or_blocked",
            "natural_observation": values,
            "paired_service_time_reduction": paired["adarep_service_ms_saved"]["by_task"][task],
            "paired_quality_change": quality,
            "paired_dynamics_calls_reduction": paired["adarep_dynamics_calls_saved"]["by_task"][task],
        }
        gate["scope_by_task"][task] = scope
    set_gate(gate, "G1", "fail", "三个任务都达到适用路径频率要求。质量约束仅 Walker 达标，Finger 明确未达标，Cheetah 区间跨门槛。",
             metrics=(metrics(observation, "natural_adarep_path_distribution", "observed_logic", "steps_and_rate"),),
             kind="official_checkpoint_and_fixed_controller_events",
             coverage="3 个任务 × 10 个独立 seed，90 个有质量配对的轻量回合",
             files=(f"{formal}/g1_dynamic.csv", f"{formal}/g1_path_distribution.csv", f"{directory}/g1_independence.md"))
    effects = [metrics(summary["matched_natural_controller_time_saved"], "natural_controller_time_reduction", "measured_h100_wall", "fraction"),
               metrics(summary["matched_natural_modeled_demand"], "natural_dense_linear_work_reduction", "analytic_logical", "fraction"),
               metrics(paired["adarep_service_ms_saved"], "paired_adarep_full_episode_time_reduction", "measured_h100_wall", "fraction")]
    if physics:
        effects.append(metrics(physics["per_path"], "walker_matched_action_hbm", "measured_h100_ncu", "bytes"))
    set_gate(gate, "G2", "fail", f"完整 L1 矩阵未满足质量前置要求。Walker 单任务为 {walker_g2}，{walker_reason}",
             kind="measured_h100_and_analytic_logical",
             metrics=effects,
             coverage="270 个正式 T0 和 90 个轻量回合，真实 HBM 证据以单任务报告为准",
             files=(f"{formal}/g2_natural_matched.csv", f"{formal}/g2_timing.csv", f"{formal}/g2_quality.csv",
                    f"{formal}/g2_hbm.csv", f"{formal}/g2_coverage.csv", f"{formal}/g2_extended_action_demand.csv",
                    f"{formal}/g2_extended_operator_coverage.json", physics_file))
    gate["core_decision"] = "replace_or_blocked"
    gate["decision_reason"] = "保留 Walker 作为单任务候选。Cheetah 和 Finger 不进入现冻结配置的核心 DSE 负载。"
    gate["limitations"] = ["质量门槛按任务，使用回报除以 1000", "逻辑权重读写与 HBM 分表",
                           "仅单 H100 位置验证", "NaN 与终止状态诊断证据独立于正式统计"]
    if physics is not None:
        gate["walker_profile"] = physics
    if intervention is not None:
        delta = intervention["effect_fraction"]["delta_replan_minus_reuse"]
        n = len(intervention["independent_seeds"])
        set_gate(gate, "G3", "inconclusive",
                 f"Walker 单任务为 {walker_g3}。受限条件下重规划与复用的减速差为 {100 * delta['estimate']:+.2f} 个百分点，"
                 f"95% CI 为 [{100 * delta['ci_95'][0]:+.2f}, {100 * delta['ci_95'][1]:+.2f}]。其他两项因质量门槛未进入资源试验。",
                 coverage=f"Walker {n} 个独立训练 seed，{intervention['complete_episode_count']} 个回合",
                 metrics=(metrics(delta, "walker_replan_minus_reuse_cpu_quota_slowdown", "measured_h100_host_cpu", "fraction"),),
                 kind=intervention["source_kind"], files=(f"{formal}/g3_design.json", f"{formal}/g3_calibration.csv",
                                                        f"{formal}/g3_intervention.csv", f"{formal}/g3_sensitivity.csv", intervention_file))
        gate["walker_cpu_intervention"] = intervention
    proxy_file = f"{formal}/g4_h100_proxy_summary.json"
    if (ROOT / proxy_file).is_file():
        proxy = read(proxy_file)
        gate["g4_screen_status"] = proxy["g4_screen_status"]
        gate["walker_h100_proxy"] = proxy
        set_gate(gate, "G4", "blocked", G4_CAUSE,
                 files=("analysis/G4_NOT_ESTABLISHED.md", f"{formal}/g4_validation.md", proxy_file,
                        f"{formal}/g4_h100_proxy_predictions.csv", f"{formal}/g4_h100_proxy_frozen.json"))
    supplement = f"{directory}/release-supplement"
    gate["walker_release_supplement"] = evidence(f"{supplement}/summary.json", f"{supplement}/quota_timeline_summary.json",
                                                 f"{supplement}/normal_trace_equal_work_pairs.csv",
                                                  "figures/Fig_L1_release_and_quota.pdf")
    return gate


def l2_record():
    folder = "deployment/bmk-l2-cosmos-worldcache"
    keys = ("diffusion", "vae", "text_encoder", "cosmos_guardrail", "qwen_text_guardrail", "siglip_video_guardrail")
    assets = {key: read(f"{folder}/asset_{key}.json") for key in keys}
    checkpoint = {key: d["files"][0]["upstream_sha256"] for key, d in assets.items() if len(d.get("files", [])) == 1}
    gate = template("BMK-L2", "L2", "partial", "blocked", "author_worldcache", checkpoint)
    gate["assets"] = {key: {field: asset.get(field) for field in ("repo", "requested_revision", "commit", "status", "size_bytes")}
                      for key, asset in assets.items()}
    snapshot = f"{folder}/authenticated_assets_snapshot.json"
    (ROOT / snapshot).write_text(json.dumps({"captured_utc": datetime.now(timezone.utc).isoformat(),
                                            "assets": assets}, ensure_ascii=False, indent=2) + "\n")
    gate["asset_evidence"] = evidence(snapshot)
    gate["sample_manifest"] = evidence(f"{folder}/SMOKE_INPUT_SHA256SUMS")[0]
    gate["pilot_input_evidence"] = evidence(f"{folder}/pai_bench/input_candidate_manifest.json",
                                            f"{folder}/pai_bench/pilot/prepared_inputs.json")
    missed = [key for key, item in assets.items() if item["status"] != "verified"]
    runtime_path = f"{folder}/runtime_validation.json"
    runtime = read(runtime_path) if (ROOT / runtime_path).is_file() else {}
    runtime_ready = runtime.get("cuda_bf16_flashattention_passed") and runtime.get("torchinductor_cuda_compilation_passed")
    gate["runtime_evidence"] = evidence(runtime_path, f"{folder}/runtime_image.txt", f"{folder}/uv.lock",
                                        f"{folder}/compiler_header_validation.log")
    baseline = "runs/bmk-l2-cosmos-worldcache/smoke-baseline/smoke_validation.json"
    worldcache = "runs/bmk-l2-cosmos-worldcache/smoke-worldcache/smoke_validation.json"
    smoke = all((ROOT / path).is_file() and read(path)["passed"] for path in (baseline, worldcache))
    pilot_path = "analysis/bmk-l2-cosmos-worldcache/pilot/summary.json"
    pilot = read(pilot_path) if (ROOT / pilot_path).is_file() else None
    if smoke and pilot:
        gate.update(deployment_status="pilot_verified", quality_status=pilot["formal_quality_status"])
        status, why = "inconclusive", "已完成作者示例配对烟测和六个 PAI-Bench-G 场景 pilot。正式物理一致性评分等待资源。"
        gate["pilot_summary"] = pilot
    elif smoke:
        gate.update(deployment_status="smoke_verified", quality_status="partial")
        status, why = "inconclusive", "作者两个示例生成完整视频，正式场景覆盖和物理一致性评估待做。"
    else:
        status = "blocked"
        missing = [text for present, text in ((not missed, "完整模型权重"), (runtime_ready, "CUDA 运行环境验证"),
                                               (smoke, "真实配对视频烟测")) if not present]
        why = "授权已核实。仍待" + "、".join(missing) + "。"
    set_gate(gate, "G1", status, why, files=(f"{folder}/SOURCE_AUDIT.md", runtime_path, baseline, worldcache, pilot_path))
    set_gate(gate, "G2", status, why, files=(runtime_path, baseline, worldcache, pilot_path,
                                           "analysis/bmk-l2-cosmos-worldcache/pilot/paired_scene_effects.csv"))
    gate["core_decision"] = "replace_or_blocked"
    gate["decision_reason"] = why
    gate["limitations"] = ["PAI-Bench-G 数据和物理质量评估尚未进入正式冻结",
                           "厂商安全模型保持启用", "没有通过数据与质量门槛之前不进入正式准入"]
    return gate


def l3_records():
    deploy = "deployment/bmk-l3-smart-prosim"
    demo = "analysis/bmk-l3-prosim/pilot-v1"
    smart = template("BMK-L3-SMART", "L3", "blocked", "blocked", "official_candidate", None)
    smart_reason = "官方 release 无可下载权重，本机缺少可验证的作者预训练权重及获准的 Waymo Motion 验证子集。"
    for key in ("G1", "G2"):
        set_gate(smart, key, "blocked", smart_reason, files=(f"{deploy}/asset_probe_v2.json", f"{deploy}/IMPLEMENTATION.md"))
    smart.update(core_decision="replace_or_blocked", decision_reason=smart_reason)
    pilot = read(f"{demo}/summary.json")
    check = read(f"{deploy}/checkpoint_manifest.json")
    candidate = template("BMK-L3-ProSim", "L3", "pilot_verified", "demo_valid_formal_pending",
                         "author_no_text_unconditional", check["sha256"])
    candidate["sample_manifest"] = evidence("runs/bmk-l3-prosim/pilot-v1/episodes/sample_manifest.json")[0]
    candidate["hardware_independence"].update(status="conditional_hw_neutral", hw_feedback_detected=False,
                                              scope="相同模型和逻辑算子模板下实测边数",
                                              evidence=evidence(f"{demo}/scene_metrics.csv"))
    set_gate(candidate, "G1", "inconclusive", "同一算子模板得到实际边数变化，但仅有 12 个 pilot 和 3 个烟测作者示例。",
             kind="measured_demo_sparse_shapes", coverage="12 个独立作者 pilot 场景，80 步",
             metrics=(metrics(pilot["distributions"]["effective_sparse_edge_instances"],
                              "attention_effective_edge_instances", "observed_logic", "edges"),),
             files=(f"{demo}/scene_metrics.csv", f"{demo}/summary.json", "analysis/bmk-l3-prosim/pilot_gpu_attention_stage.json",
                    "analysis/bmk-l3-prosim/pilot-deterministic-v1/summary.json",
                    "analysis/bmk-l3-prosim/pilot-deterministic-repeatability.json"))
    set_gate(candidate, "G2", "inconclusive", "前向耗时变化幅度较小。端到端差异主要与 CPU 数据预处理相关，物理 HBM 与正式覆盖缺少证据。",
             kind="measured_h100_observational_demo", coverage="12 个场景各 3 次 T0",
             metrics=(metrics(pilot["distributions"]["forward_ms"], "model_forward_wall", "measured_h100_wall", "ms"),
                      metrics(pilot["distributions"]["preprocess_ms"], "cpu_preprocess_wall", "measured_cpu_wall", "ms")),
             files=(f"{demo}/scene_metrics.csv", f"{demo}/summary.json"))
    candidate["core_decision"] = "replace_or_blocked"
    candidate["decision_reason"] = "历史负载表征备选。现行 L3 采用 SceneStreamer 和 WorldParticle 有限预筛。"
    candidate["limitations"] = ["作者训练分区示例，场景层覆盖小", "只有稀疏注意力逻辑子图",
                                "未测 HBM 读写及资源受限敏感性"]
    return smart, candidate


def l3_small_screen_records():
    folder = "analysis/bmk-l3-screen"
    summary_path = f"{folder}/summary.json"
    if not (ROOT / summary_path).is_file():
        return []
    data = read(summary_path)
    scene = data["scenestreamer"]
    streamer = template("BMK-L3-SceneStreamer", "L3", "pilot_verified", "author_examples_valid",
                        "official_full_large", "21e1ccb7b87a65c00920eaab776a6f4c3a3e21f5266c3192407714201a1fac8b")
    streamer["sample_manifest"] = evidence(f"{scene['source']}/run_config.json")[0]
    streamer["pre_screen"] = scene
    streamer["core_decision"] = "replace_or_blocked"
    streamer["decision_reason"] = "优先保留跨场景 L3 负载候选。作者示例支持同一步的稀疏规模变化，公开入口未验证自主加入与退出。"
    streamer["recorded_replay"] = evidence("analysis/bmk-l3-scenestreamer/ONLINE_REPLAY_REPORT.md",
                                          "analysis/bmk-l3-scenestreamer/recorded-replay/summary.json",
                                          "analysis/bmk-l3-scenestreamer/recorded-replay/activity_kernel_metrics.csv")
    set_gate(streamer, "G1", "inconclusive", streamer["decision_reason"], kind="observed_author_example_sparse_edges",
             metrics=(metrics(scene["results"]["motion_edge_instances"], "motion_sparse_edge_instances", "observed_logic", "edges"),),
             coverage="6 个作者训练示例，每个 19 个 Motion 步",
             files=(summary_path, f"{folder}/scenestreamer_same_step_edges.csv", f"{folder}/screen_plan.json"))
    probe = data.get("scenestreamer_motion_probe")
    streamer["matched_motion_probe"] = probe
    set_gate(streamer, "G2", "inconclusive", "真实 H100 证据限小样本预筛和匹配动作范围，正式质量和覆盖未进行。",
             kind="measured_h100_small_screen", coverage="6 个 pilot 场景，两组代表性单步范围采集 HBM",
             files=(summary_path, f"{folder}/scenestreamer_scene_metrics.csv",
                                                       f"{folder}/scenestreamer_motion_probe.csv" if probe else summary_path))
    result = [(streamer, "analysis/bmk-l3-scenestreamer", "按作者公开版本与独立数据验证选定的 L3 机制",
               f"Motion rollout edge P90/P10 {scene['results']['motion_edge_instances']['p90_p10']:.2f}x")]
    world = data.get("worldparticle")
    if world:
        particle = template("BMK-L3-WorldParticle", "L3", "pilot_verified", "finite_rollout_repeatability_limited",
                            f"official_fancy_fluid_{world['backend']}",
                            "1dce523ef994b6ca80d3cd9de7572de117c1c87ba36d51bf5fcf913be24938d9")
        particle["sample_manifest"] = evidence("deployment/bmk-l3-worldparticle/verified_validation_assets.json")[0]
        particle["pre_screen"] = world
        particle["core_decision"] = "replace_or_blocked"
        particle["decision_reason"] = "保留为同粒子规模、不同邻接的对照。有限预筛的实际 GPU 耗时差异较小，重复轨迹存在数值差异。"
        set_gate(particle, "G1", "inconclusive", "三组独立验证场景只覆盖固定粒子数量与固定 Attention 形状，卷积边数变化较小。",
                 kind="observed_continuous_convolution_small_screen", coverage="3 个作者验证场景，9 个自然窗口",
                 metrics=(metrics(world["results"]["continuous_conv_edge_instances"], "continuous_conv_edges", "observed_logic", "edges"),),
                 files=(summary_path, f"{folder}/worldparticle_window_metrics.csv"))
        set_gate(particle, "G2", "inconclusive", "有限预筛未显示达到物理计数触发条件的耗时差异。",
                 kind="measured_h100_small_screen", files=(summary_path, f"{folder}/worldparticle_gpu_activity.csv",
                                                           f"{folder}/worldparticle_reproducibility.json"))
        stream = world["results"].get("gpu_stream_window_ms")
        result.append((particle, "analysis/bmk-l3-worldparticle", "保留对照并按后端记录适用范围",
                       f"GPU stream P90/P10 {stream['p90_p10']:.3f}x" if stream else "NA"))
    return result


def write_record(record, directory):
    folder = ROOT / directory
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "gate.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")


def main():
    l1, l2 = l1_record(), l2_record()
    smart, prosim = l3_records()
    directories = ("analysis/bmk-l1-tdmpc2-adarep", "analysis/bmk-l2-cosmos-worldcache",
                   "analysis/bmk-l3-smart", "analysis/bmk-l3-prosim")
    records = (l1, l2, smart, prosim)
    rows = []
    next_actions = ("保留经验证的 Walker 单任务结果与另外两项任务的质量门槛结果",
                    "完成权重校验与 CUDA 环境后跑两组配对烟测",
                    "取得可验证的官方权重和获准的 Waymo 验证数据",
                    "保留历史表征及替换证据")
    entries = [(record, directory, action, "NA") for record, directory, action in zip(records, directories, next_actions)]
    entries.extend(l3_small_screen_records())
    for record, directory, action, effect in entries:
        write_record(record, directory)
        row = {"bmk": record["benchmark"], "primary_layer": record["primary_layer"],
               "deployment_status": record["deployment_status"], "quality_status": record["quality_status"],
               **{name: data["status"] for name, data in record["gates"].items()},
               "G3_evidence_kind": record["gates"]["G3"]["evidence_kind"] or "NA",
               "G4_screen_status": record["g4_screen_status"], "core_decision": record["core_decision"],
               "effect": effect, "ci95": "NA", "scope_and_limit": record["decision_reason"], "next_action": action,
               "evidence": f"{directory}/gate.json"}
        if record is l1:
            scope = l1["scope_by_task"]["walker-walk"]
            time = scope["paired_service_time_reduction"]
            row.update(effect=f"Walker paired service reduction {time['estimate']:.4%}",
                       ci95=" to ".join(f"{item:.4%}" for item in time["ci_95"]))
            rows.append(row)
            detail = l1.get("walker_profile", {}).get("walker_g2_reason", "动作范围仍待核验。")
            reason = f"Walker 单任务。{detail}"
            if "walker_cpu_intervention" in l1:
                prefix = "受限条件下"
                reason += prefix + l1["gates"]["G3"]["reason"].split(prefix, 1)[1].split("其他两项因", 1)[0]
            row = {**row, "bmk": "BMK-L1-Walker", "quality_status": scope["quality_status"],
                   **{key: scope[key] for key in ("G1", "G2", "G3", "G4")},
                   "core_decision": scope["decision"], "scope_and_limit": reason,
                   "next_action": "取得验证过的 Chiplet 评价器并做独立留出集比较" if scope["G3"] == "pass" else
                                  "保留为已验证的 L1 动态负载表征"}
        elif record is prosim:
            p = prosim["gates"]["G1"]["metrics"][0]["p90_p10"]
            row.update(effect=f"Pilot effective attention edge P90/P10 {p:.2f}x")
        elif record is l2:
            if "pilot_summary" in l2:
                value = l2["pilot_summary"]["median_paired_e2e_reduction_fraction"]
                row.update(effect=f"Pilot paired median E2E reduction {value:.2%}", next_action="待官方或已验证的质量评分资源")
            elif l2["deployment_status"] == "smoke_verified":
                row.update(next_action="完成六个独立场景的配对 pilot")
        rows.append(row)
    with (ROOT / "BENCHMARK_DECISION.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
