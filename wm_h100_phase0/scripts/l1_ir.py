"""Build the TD-MPC2 task trace and mark opaque operator scopes explicitly."""

import hashlib
import json
from collections import Counter


CODE_SHA = "332f19e4aba4bffe2dc736f45ea7f7bdc585903a"


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def write_jsonl(path, rows):
    with path.open("w") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def footprint(dims, calls, rows):
    """FMA=2. Semantic float32 reads and writes of dense linear operators only."""
    weights = sum(inp * out for inp, out in zip(dims, dims[1:]))
    return [2 * weights * rows, 4 * (calls * (weights + sum(dims[1:])) + rows * sum(dims[:-1])),
            4 * rows * sum(dims[1:])]


def operator_costs(cfg):
    horizon = cfg["horizon"]
    hidden, latent, action = (cfg[key] for key in ("mlp_dim", "latent_dim", "action_dim"))
    iterations, samples, pi_trajs = (cfg[key] for key in ("iterations", "num_samples", "num_pi_trajs"))
    encoder = [cfg["obs_shape"][0]] + [cfg["enc_dim"]] * max(cfg["num_enc_layers"] - 1, 1) + [latent]
    dynamics = [latent + action, hidden, hidden, latent]
    reward = [latent + action, hidden, hidden, cfg["num_bins"]]
    policy = [latent, hidden, hidden, 2 * action]
    critic = reward
    policy_rollout = horizon if pi_trajs else 0
    dynamics_rollout = max(0, policy_rollout - 1)
    q_calls = iterations * cfg["num_q"]
    planner_work = [
        footprint(dynamics, iterations * horizon + dynamics_rollout,
                  iterations * horizon * samples + dynamics_rollout * pi_trajs),
        footprint(reward, iterations * horizon, iterations * horizon * samples),
        footprint(policy, iterations + policy_rollout, iterations * samples + policy_rollout * pi_trajs),
        footprint(critic, q_calls, q_calls * samples),
    ]
    if cfg["method"] != "adarep":
        planner_work.append(footprint(encoder, 1, 1))
    return {
        "plan": [sum(metric) for metric in zip(*planner_work)],
        "encode": footprint(encoder, 1, 1),
        "forecast": footprint(dynamics, horizon, horizon),
    }


def write_logical_ir(output, summary, cfg, step_rows, args):
    out = output / "logical_ir"
    out.mkdir(exist_ok=False)
    tasks, task_edges, ops, op_edges, events, decisions, metrics = ([] for _ in range(7))
    objects = {}
    costs = operator_costs(cfg)
    active_plan = None
    mode = cfg["method"]

    def event(kind, step, entity, revealed=(), decision=None, **payload):
        name = f"ev:{len(events)}"
        events.append({"event_id": name, "event_type": kind, "logical_step": step,
                       "entity_ref": entity, "causal_predecessors": [events[-1]["event_id"]] if events else [],
                       "revealed_fields": list(revealed), "decision_ref": decision, "payload": payload})
        return name

    def task(name, kind, step, inputs, outputs, visible):
        tasks.append({"task_id": name, "parent_task_id": "episode" if name != "episode" else None,
                      "task_type": kind, "logical_step": step, "instance_index": step,
                      "input_refs": inputs, "output_refs": outputs, "op_template_id": kind,
                      "status": "complete", "visibility_event_id": visible})

    def obj(ref, shape, producer, at, *, dtype="float32", alias=None):
        data_id, version = ref.split(":", 1)
        byte_count = None
        if shape is not None:
            byte_count = 4
            for dim in shape:
                byte_count *= dim
        objects[ref] = {"data_id": data_id, "version": int(version), "logical_bytes": byte_count,
                        "shape": shape, "dtype": dtype, "layout_if_semantic": None,
                        "storage_alias_id": alias, "producer_ref": producer, "consumer_refs": [],
                        "create_event": at, "last_known_use_event": None, "release_event": None}

    def consume(ref, consumer, at):
        entry = objects[ref]
        entry["consumer_refs"].append(consumer)
        entry["last_known_use_event"] = at

    def op(name, owner, kind, inputs, outputs, visible):
        flops, read, written = costs.get(kind, (None, None, None))
        ops.append({"op_id": name, "task_id": owner, "op_type": kind, "template_id": kind,
                    "attrs": {"coverage": "dense_linear_only" if kind in costs else "opaque"},
                    "input_refs": inputs, "output_refs": outputs, "dtype": cfg["dtype"],
                    "shape_in": [objects[ref]["shape"] for ref in inputs],
                    "shape_out": [objects[ref]["shape"] for ref in outputs],
                    "logical_flops": flops, "logical_read_bytes": read, "logical_write_bytes": written,
                    "demand_model_id": "tdmpc2_dense_linear_1" if kind in costs else None,
                    "access_descriptor": "tensor semantics" if kind in costs else None,
                    "unknown_reason": "Non-linear, sampler, and reduction costs omitted" if kind in costs else "Opaque scope",
                    "visibility_event_id": visible})
        for ref in inputs:
            consume(ref, name, visible)

    def dep(src, dst, kind, data_ref, visible):
        task_edges.append({"src_task": src, "dst_task": dst, "edge_kind": kind,
                           "data_ref": data_ref, "visibility_event_id": visible})

    begin = event("create", -1, "episode")
    task("episode", "episode", -1, ["checkpoint:0"], [], begin)
    obj("checkpoint:0", None, "external:official_checkpoint", begin, dtype=None)
    begin_reset = event("ready", -1, "reset")
    end_reset = event("complete", -1, "reset")
    task("reset", "environment_reset", -1, [], ["obs:0"], begin_reset)
    obj("obs:0", cfg["obs_shape"], "reset", end_reset)
    previous_env = "reset"

    for row in step_rows:
        step = row["step"]
        obs, next_obs = f"obs:{step}", f"obs:{step + 1}"
        observation = event("data_use", step, obs, ("observation",))
        current = obs
        if mode == "adarep":
            current = f"actual_latent:{step}"
            name = f"encode:{step}"
            obj(current, [cfg["latent_dim"]], name, observation)
            op(name, "episode", "encode", [obs, "checkpoint:0"], [current], observation)

        branch_inputs = [current]
        if active_plan is not None and mode == "adarep":
            branch_inputs.extend((f"forecast:{active_plan}", f"actual_latent:{step - 1}", f"action:{step - 1}"))
        if active_plan is not None and mode != "baseline":
            branch_inputs.append(f"plan:{active_plan}")
        decision = f"decision:{step}"
        visible = event("resolve_branch", step, current, ("selected_path",), decision, path=row["path"])
        decisions.append({"decision_id": decision, "event_id": visible, "layer": "L1",
                          "trigger": row["reason"], "selected_path": row["path"], "input_refs": branch_inputs,
                          "logical_score": row["deviation"], "logical_threshold": row["threshold"],
                          "reason": row["reason"], "hw_feedback_flag": False,
                          "boundary": row["reason"] in {"episode_reset", "plan_exhausted"},
                          "cursor_before": row["cursor_before"], "cursor_after": row["cursor_after"],
                          "plan_step": row["plan_step"], "sensitivity": row["sensitivity"]})
        for ref in branch_inputs:
            consume(ref, decision, visible)

        if row["path"] == "replan":
            planner = f"planner:{step}"
            planner_input = [current, "checkpoint:0"]
            prior = active_plan if active_plan is not None and row["cursor_before"] < cfg["horizon"] else None
            if prior is not None:
                planner_input.append(f"warm_start:{prior}")
            active_plan = step
            plan_ref, warm = f"plan:{step}", f"warm_start:{step}"
            ready = event("ready", step, planner, ("task_id", "input_refs"))
            solved = event("complete", step, planner, ("plan",))
            plan_shape = [cfg["action_dim"]] if mode == "baseline" else [cfg["horizon"], cfg["action_dim"]]
            obj(plan_ref, plan_shape, planner, solved)
            obj(warm, [cfg["horizon"], cfg["action_dim"]], planner, solved)
            task(planner, "tdmpc2_planner", step, planner_input, [plan_ref, warm], ready)
            op(f"solve:{step}", planner, "plan", planner_input, [plan_ref, warm], ready)
            dep(previous_env, planner, "data", obs, ready)
            if prior is not None:
                dep(f"planner:{prior}", planner, "data", f"warm_start:{prior}", ready)
            if mode == "adarep":
                name, forecast = f"predict:{step}", f"forecast:{step}"
                forecast_at = event("data_create", step, forecast, ("predicted_latent_sequence",))
                obj(forecast, [cfg["horizon"], cfg["latent_dim"]], name, forecast_at)
                op(name, "episode", "forecast", [current, plan_ref, "checkpoint:0"], [forecast], forecast_at)

        assert active_plan == row["plan_step"]
        action = f"action:{step}"
        plan_ref = f"plan:{active_plan}"
        select = f"select:{step}"
        chosen = event("data_create", step, action, ("action",))
        obj(action, [cfg["action_dim"]], select, chosen, alias=plan_ref)
        op(select, "episode", "select_action", [plan_ref], [action], chosen)

        env = f"env:{step}"
        ready = event("ready", step, env, ("task_id", "input_refs"))
        finished = event("complete", step, env, ("observation", "reward"))
        result = [next_obs, f"reward:{step}"]
        task(env, "environment_step", step, [obs, action], result, ready)
        obj(next_obs, cfg["obs_shape"], env, finished)
        obj(result[-1], [], env, finished)
        op(f"simulate:{step}", env, "mujoco_step", [obs, action], result, ready)
        dep(previous_env, env, "control", None, ready)
        dep(f"planner:{active_plan}", env, "data", plan_ref, ready)
        previous_env = env

    event("complete", len(step_rows), "episode")
    table = {"tasks": tasks, "task_edges": task_edges, "operators": ops, "op_edges": op_edges,
             "objects": list(objects.values()), "events": events, "decisions": decisions, "metrics": metrics}
    for field, metric, unit in (("logical_flops", "modeled_dense_linear_flops", "FLOP"),
                                ("logical_read_bytes", "modeled_dense_linear_reads", "byte"),
                                ("logical_write_bytes", "modeled_dense_linear_writes", "byte")):
        metrics.append({"scope_id": "episode", "metric": metric,
                        "value": sum(op[field] for op in ops if op[field] is not None), "unit": unit,
                        "source_kind": "analytic_logical", "formula_version": "tdmpc2_dense_linear_1",
                        "coverage": "dense_linear_subset", "missing_reason": "Opaque operators and non-linear arithmetic"})
    metrics.append({"scope_id": "episode", "metric": "actual_planner_tasks", "value": summary["replans"],
                    "unit": "count", "source_kind": "analytic_logical", "formula_version": "task_count_1",
                    "coverage": "episode", "missing_reason": None})

    # The snapshot of the root episode does not reveal future state or future branches.
    signature_fields = {key: table[key] for key in ("tasks", "task_edges", "operators", "op_edges", "objects")}
    signature_fields["decision_paths"] = [[d["selected_path"], d["reason"], d["cursor_before"]] for d in decisions]
    signature = hashlib.sha256(json.dumps(signature_fields, sort_keys=True).encode()).hexdigest()
    for name, rows in table.items():
        write_jsonl(out / f"{name}.jsonl", rows)

    config_sha = hashlib.sha256((output / "config.json").read_bytes()).hexdigest()
    inputs = f"{summary['task']}:{summary['seed']}"
    write_json(out / "manifest.json", {"schema_version": "1.0", "run_id": output.name, "bmk": "BMK-L1",
                                       "code_sha": CODE_SHA, "patch_sha": args.patch_sha256,
                                       "checkpoint_sha256": args.checkpoint_sha256, "config_sha256": config_sha,
                                       "input_id": inputs, "dataset_split": args.dataset_splits.get(str(summary["seed"]), summary["phase"]),
                                       "protocol_sha256": args.protocol_sha256, "seed": summary["seed"],
                                       "logical_config": cfg, "capture_mode": summary["capture"],
                                       "coverage": {"L1": "planning and step boundaries",
                                                    "L2": "opaque operator groups, exact op edges unextracted",
                                                    "L3": "shape of named boundary objects"},
                                       "quality_status": "valid_rollout_quality_comparison_pending",
                                       "logical_signature": signature})
    recomputed = Counter(t["task_type"] for t in tasks)
    task_order = {row["task_id"]: index for index, row in enumerate(tasks)}
    checks = {"planner_counts_match": recomputed["tdmpc2_planner"] == summary["replans"],
              "step_counts_match": recomputed["environment_step"] == summary["steps"],
              "every_object_reference_exists": all(r in objects for t in tasks + ops
                                                    for r in t["input_refs"] + t["output_refs"]),
              "unique_task_ids": len(task_order) == len(tasks),
              "task_edges_forward": all(task_order[edge["src_task"]] < task_order[edge["dst_task"]]
                                        for edge in task_edges)}
    write_json(out / "ir_validation.json", {"checks": checks, "logic_signature": signature,
                                            "opaque": ["L2 dependencies", "mujoco internals", "non-linear GPU operators"]})
    if not all(checks.values()):
        raise ValueError("Logical trace validation failed")
