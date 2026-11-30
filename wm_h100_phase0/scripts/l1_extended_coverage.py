#!/usr/bin/env python3
"""Evaluate a disclosed normalization and monitoring model on the frozen Walker ranges."""

import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from statistics import median

from l1_analyze import ROOT, read_json, read_jsonl, write_csv
from l1_timeline_analysis import FORMAL, linked_activity, modeled_dense, union_duration


CACHE = ROOT / ".cache/tdmpc2/inductor"
HEADER = re.compile(r"^# Topologically Sorted Source Nodes:.*?Original ATen: \[(.*?)\]", re.M)
DEFINITION = re.compile(r"^(\w+) = async_compile\.triton\(", re.M)
NORMALIZATION = {"aten.native_layer_norm", "aten.mish", "aten._softmax"}
LAYOUT = {
    "triton_poi_fused_addmm_cat_11": (512 * 518, 512 * 520),
    "triton_poi_fused_addmm_12": (512 * 518, 3 * 512 * 520),
    "triton_poi_fused_addmm_24": (512 * 101, 3 * 512 * 104),
    "triton_poi_fused_addmm_25": (101, 3 * 104),
}
SPLIT_SIMNORM = {"triton_per_fused_15", "triton_poi_fused_cat_16", "triton_poi_fused_cat_17"}


def compiler_evidence():
    invocations = defaultdict(list)
    for file in sorted(CACHE.glob("*/*.py")):
        if file.is_symlink():
            continue
        code = file.read_text()
        headers = list(HEADER.finditer(code))
        definitions = DEFINITION.finditer(code)
        cursor = 0
        for match in definitions:
            name = match[1]
            while cursor + 1 < len(headers) and headers[cursor + 1].start() < match.start():
                cursor += 1
            if not headers or headers[cursor].start() >= match.start():
                continue
            ops = set(filter(None, headers[cursor][1].split(", ")))
            if not ops & NORMALIZATION and name not in LAYOUT and name not in SPLIT_SIMNORM:
                continue
            graph = code[headers[cursor].start():match.start()].splitlines()
            end = code.index("''', device_str='cuda')", match.end())
            kernel = code[match.start():end]
            if match.start() < headers[cursor].end() or not re.search(rf"^def {name}\(", kernel, re.M):
                continue
            body = kernel[kernel.index(f"\ndef {name}(") + 1:]
            sizes = {key: int(size) for key, size in re.findall(r"^    (xnumel|r0_numel) = (\d+)\s*$", body, re.M)}
            launches = re.findall(rf"^\s+({name}\.run\(.*\))$", code, re.M)
            layout = LAYOUT.get(name)
            norm_count = sum("= call_function[target=torch.ops.aten.var_mean." in line for line in graph)
            mish_count = sum("= call_function[target=torch.ops.aten.log1p." in line for line in graph)
            stores = body.count("tl.store(")
            if layout:
                if sizes.get("xnumel", 0) * stores != layout[1] or body.count("tl.load(") != 1:
                    continue
                signature = ("linear_padding", *layout)
            elif name in SPLIT_SIMNORM:
                if name == "triton_per_fused_15":
                    groups = sizes.get("xnumel", 0)
                    if sizes.get("r0_numel") != 8 or stores != 2 or "prims.prepare_softmax_online" not in "\n".join(graph):
                        continue
                    signature = ("simnorm_preparation", groups * 8, groups * 2)
                else:
                    width, rows = 518, sizes.get("xnumel", 0) // 518
                    if ops != {"aten.cat"} or stores != 2 or "tl_math.exp" not in body or rows != 512:
                        continue
                    signature = ("simnorm_and_concatenation", rows * (width + 2 * 64), stores * rows * width)
            elif not {"xnumel", "r0_numel"} <= sizes.keys():
                continue
            elif ops <= NORMALIZATION and (norm_count or ops == {"aten._softmax"}):
                signature = ("normalization", sizes["xnumel"], sizes["r0_numel"], norm_count, mish_count, False)
            elif (ops == {"aten.add", "aten.native_layer_norm", "aten.mul", "aten.mish"} and stores == 1
                  and norm_count == mish_count == 1 and any("%bmm)" in line for line in graph)
                  and re.search(r"tmp1 = 1\.0\s+tmp2 = tmp0 \* tmp1\s+tmp4 = tmp2 \+ tmp3", body)):
                signature = ("normalization", sizes["xnumel"], sizes["r0_numel"], norm_count, mish_count, True)
            else:
                continue
            invocations[name].append({"source": str(file.relative_to(ROOT)), "sha256": hashlib.sha256(code.encode()).hexdigest(),
                                      "source_ops": sorted(ops), "signature": signature,
                                      "graph_and_kernel_source": "\n".join(graph) + "\n" + body,
                                      "first_launch": launches[0], "launch_sites": len(launches)})
    return invocations


def match_actions(db, action, method_index):
    rows = db.execute("SELECT start,end,globalTid FROM NVTX_EVENTS WHERE text=? ORDER BY start", (action,)).fetchall()
    start, stop, thread = rows[method_index]
    activity = linked_activity(db, start, stop, thread, "KERNEL")
    monitor = db.execute("SELECT start,end FROM NVTX_EVENTS WHERE text='phase0_monitor' AND start>=? AND end<=?",
                         (start, stop)).fetchone()
    monitor_kernels = {key for _, _, key, _ in linked_activity(db, *monitor, thread, "KERNEL")}
    return activity, monitor_kernels


def eager_monitor_family(name):
    if "NormTwoOps" in name:
        return "latent_or_action_vector_norm"
    if any(token in name for token in ("CUDAFunctor_add<float>", "CUDAFunctorOnSelf_add<float>", "DivFunctor<float>")):
        return "latent_subtraction_or_sensitivity_arithmetic"
    if "CatArrayBatchedCopy" in name:
        return "stack_two_monitor_scalars"
    return None


def attribution(name, correlation_id, monitor_kernels, signatures):
    if name.startswith("triton"):
        return signatures[name][0] if name in signatures else None
    if modeled_dense(name):
        return "dense_linear"
    if "vectorized_layer_norm_kernel" in name:
        return "layer_norm"
    if "softmax_warp_forward" in name:
        return "simnorm"
    if "::mish_kernel(" in name:
        return "mish"
    if correlation_id in monitor_kernels:
        return eager_monitor_family(name)
    return None


def logical_model(config, replan):
    horizon, iterations = config["horizon"], config["iterations"]
    samples, pi, q = config["num_samples"], config["num_pi_trajs"], config["num_q"]
    hidden, latent, enc, action = (config[name] for name in ("mlp_dim", "latent_dim", "enc_dim", "action_dim"))
    encoder_hidden = [enc] * max(config["num_enc_layers"] - 1, 1)
    normalization_groups = [(1, 1, encoder_hidden + [latent])]
    mish_groups = [(1, encoder_hidden)]
    simnorm_rows = 1
    if replan:
        dynamic = iterations * horizon * samples + (horizon - 1) * pi + horizon
        prior = iterations * samples + horizon * pi
        reward = iterations * horizon * samples
        critic = iterations * q * samples
        normalization_groups += [
            (dynamic, iterations * horizon + horizon - 1 + horizon, [hidden, hidden, latent]),
            (prior, iterations + horizon, [hidden, hidden]),
            (reward, iterations * horizon, [hidden, hidden]),
            (critic, iterations * q, [hidden, hidden]),
        ]
        mish_groups += [(dynamic + prior + reward + critic, [hidden, hidden])]
        simnorm_rows += dynamic
    norm_rows = sum(rows * len(widths) for rows, _, widths in normalization_groups)
    norm_elements = sum(rows * sum(widths) for rows, _, widths in normalization_groups)
    norm_params = sum(2 * calls * sum(widths) for _, calls, widths in normalization_groups)
    mish_elements = sum(rows * sum(widths) for rows, widths in mish_groups)
    simplex = latent // 8
    reduced_components = 2 * latent + action
    arithmetic = {
        "layer_norm_add_mul_div": 7 * norm_elements + norm_rows,
        "mish_ordinary_multiplications": mish_elements,
        "simnorm_add_sub_div": simnorm_rows * (3 * latent - simplex),
        "latent_monitor_add_sub_mul_div": 2 * reduced_components - 3 + 2 * latent + 2,
    }
    simnorm_elements = simnorm_rows * latent
    traffic = {
        "layer_norm": [4 * (norm_elements + norm_params), 4 * norm_elements],
        "mish": [4 * mish_elements, 4 * mish_elements],
        "simnorm": [4 * simnorm_elements, 4 * simnorm_elements],
        "latent_monitor_including_stack": [4 * (6 * latent + action + 5), 4 * (2 * latent + 7)],
    }
    return {
        "normalization_vectors": norm_rows,
        "normalization_elements": norm_elements,
        "mish_elements": mish_elements,
        "simnorm_groups_of_eight": simnorm_rows * simplex,
        "monitor_vector_components": reduced_components,
        "modeled_add_sub_mul_div": arithmetic,
        "special_operations": {"layer_norm_inverse_square_roots": norm_rows, "mish_function_evaluations": mish_elements,
                               "simnorm_exponentials": simnorm_elements, "vector_norm_square_roots": 3},
        "logical_bytes_read_write_by_family": traffic,
    }


def shape_audit(launch_counts, signatures, replan, config, model):
    latent, hidden, enc = (config[key] for key in ("latent_dim", "mlp_dim", "enc_dim"))
    encoder_hidden = [enc] * max(config["num_enc_layers"] - 1, 1)
    eager_norm = encoder_hidden + [latent] + ([hidden, hidden, latent] * config["horizon"] if replan else [])
    eager_mish = encoder_hidden + ([hidden, hidden] * config["horizon"] if replan else [])
    observed = Counter()
    auxiliary = Counter()
    for name, count in launch_counts.items():
        family, rows, width, *extra = signatures[name]
        if family == "normalization":
            norm, mish, bias = extra
            observed["normalization_vectors"] += count * rows * norm
            observed["normalization_elements"] += count * rows * width * norm
            observed["mish_elements"] += count * rows * width * mish
            if bias:
                auxiliary["linear_bias_adds_already_modeled_by_dense_fma"] += count * rows * width
            if not norm:
                observed["simnorm_groups_of_eight"] += count * rows
        else:
            auxiliary[f"{family}_modeled_read_bytes"] += 4 * count * rows
            auxiliary[f"{family}_modeled_write_bytes"] += 4 * count * width
            if family == "simnorm_preparation":
                observed["simnorm_groups_of_eight"] += count * rows // 8
    observed.update({"normalization_vectors": len(eager_norm), "normalization_elements": sum(eager_norm),
                     "mish_elements": sum(eager_mish), "simnorm_groups_of_eight": (latent // 8) * (1 + replan * config["horizon"])})
    return {"actual_reconciled_counts": dict(observed),
            "all_counts_match_semantic_model": all(model[key] == value for key, value in observed.items()),
            "compiler_auxiliary_model": dict(auxiliary)}


def dense_stage_demand(episode, step):
    fields = ("logical_flops", "logical_read_bytes", "logical_write_bytes")
    ops = [op for op in read_jsonl(episode / "logical_ir/operators.jsonl")
           if op["logical_flops"] is not None and int(op["op_id"].rsplit(":", 1)[1]) == step]
    return dict(zip(fields, (sum(op[field] for op in ops) for field in fields)))


def main():
    if not CACHE.is_dir():
        raise FileNotFoundError("The pinned TorchInductor source cache is required for this coverage audit")
    compiler_sources = compiler_evidence()
    signatures = {name: versions[0]["signature"] for name, versions in compiler_sources.items()
                  if len({version["signature"] for version in versions}) == 1}
    counters = defaultdict(list)
    for counter in csv.DictReader((FORMAL / "g2_hbm.csv").open()):
        if counter["all_action_and_logical_signatures_match"] != "True":
            raise ValueError("The range counters did not reproduce the frozen controller path")
        counters[(int(counter["seed"]), int(counter["step"]))].append(
            int(counter["hbm_device_read_bytes"]) + int(counter["hbm_device_write_bytes"]))
    measured = []
    modeled = []
    used_compiler_symbols = set()
    kernels = []
    for row in csv.DictReader((FORMAL / "g2_coverage.csv").open()):
        seed, step = int(row["seed"]), int(row["step"])
        sqlite_path = ROOT / row["sqlite"]
        directory = sqlite_path.parent / "episodes"
        attempts = read_json(directory / "attempts.json")
        method_index = next(index for index, attempt in enumerate(attempts) if attempt[2] == "adarep")
        episode = directory / f"walker-walk-{seed}-adarep-0"
        config = read_json(episode / "config.json")
        if (config["dtype"], config["latent_dim"], config["mlp_dim"], config["action_dim"], config["num_samples"], config["num_bins"]) != (
                "torch.float32", 512, 512, 6, 512, 101):
            raise ValueError("The model covers the frozen FP32 Walker workload only")
        with sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True) as db:
            observed, monitor = match_actions(db, f"phase0_act_{step}", method_index)
        groups = defaultdict(list)
        launches = Counter()
        for start, end, correlation_id, name in observed:
            family = attribution(name, correlation_id, monitor, signatures)
            if family and name in signatures:
                used_compiler_symbols.add(name)
                launches[name] += 1
            groups[family].append((start, end))
            kernels.append({"seed": seed, "role": row["role"], "step": step, "name": name,
                            "cuda_correlation_id": correlation_id, "duration_ns": end - start,
                            "modeled_family": family or "opaque"})
        covered = union_duration((start, end) for family, spans in groups.items() if family for start, end in spans)
        total = union_duration((start, end) for start, end, _, _ in observed)
        counts = Counter({key or "opaque": len(values) for key, values in groups.items()})
        measured.append({"seed": seed, "role": row["role"], "step": step, "covered_gpu_busy_ns": covered,
                         "observed_gpu_busy_ns": total, "fraction": covered / total,
                         "kernel_family_counts": dict(sorted(counts.items())), "timeline": row["sqlite"]})
        replan = row["role"] == "replan"
        logical = logical_model(config, replan)
        audit = shape_audit(launches, signatures, replan, config, logical)
        if not audit["all_counts_match_semantic_model"] or counts["latent_or_action_vector_norm"] != 3:
            raise ValueError(f"The auxiliary model could not reconcile all traced shapes: {audit}")
        dense = dense_stage_demand(episode, step)
        flops = dense["logical_flops"] + sum(logical["modeled_add_sub_mul_div"].values())
        traffic = logical["logical_bytes_read_write_by_family"].values()
        read, write = [dense[field] + sum(family[i] for family in traffic)
                       for i, field in enumerate(("logical_read_bytes", "logical_write_bytes"))]
        measured_hbm = median(counters[(seed, step)])
        modeled.append({"seed": seed, "role": row["role"], "step": step,
                        "logical_ordinary_flops": flops, "logical_read_bytes": read, "logical_write_bytes": write,
                        "logical_arithmetic_intensity_flops_per_byte": flops / (read + write),
                        "median_actual_hbm_bytes": measured_hbm,
                        "hbm_arithmetic_intensity_flops_per_byte": flops / measured_hbm,
                        "analytic_logical_components": logical, "shape_audit": audit})
    scope = [{key: row[key] for key in ("seed", "role", "step", "logical_ordinary_flops", "logical_read_bytes",
                                       "logical_write_bytes", "logical_arithmetic_intensity_flops_per_byte",
                                       "median_actual_hbm_bytes", "hbm_arithmetic_intensity_flops_per_byte")}
             for row in modeled]
    write_csv(FORMAL / "g2_extended_action_demand.csv", scope, scope[0].keys())
    report = {
        "status": "coverage_audit_supporting_evidence",
        "scope": "The same frozen natural action intervals. No controller, sample, threshold, or physical measurement was changed.",
        "coverage_basis": "Kernel busy union matched through CUDA correlation IDs. Triton names are corroborated by source graph fragments, launch sizes and tensor counts. Pure padding kernels count as modeled layout work.",
        "logical_demand_model": "FMA=2 with the bias inside the dense affine convention. LayerNorm uses shared centered values, counts rsqrt separately, and reads scale/bias once per semantic invocation. Mish counts its multiplication and separately records evaluations. SimNorm uses the stable softmax formulation with group width 8. Tensor reads and writes count each semantic operator boundary, with no claim of residency or physical traffic. Compiler padding and split SimNorm materialization are reported separately.",
        "opaque_scope": "Random number generation, elite selection, sampler and policy postprocessing, returns reduction, and unaudited copies remain outside the logical demand estimate. Shape reconciliation verifies the normalization family, not every GPU operation or complete object lifetimes.",
        "runtime_coverage": measured, "analytic_components": modeled,
        "inductor_operator_evidence": {name: compiler_sources[name] for name in sorted(used_compiler_symbols)},
    }
    (FORMAL / "g2_extended_operator_coverage.json").write_text(json.dumps(report, indent=2) + "\n")
    write_csv(FORMAL / "g2_extended_kernel_attribution.csv", kernels, kernels[0].keys())
    for row, demand in zip(measured, scope):
        print(row["seed"], row["role"], f"{row['fraction']:.3%}", demand)


if __name__ == "__main__":
    main()
