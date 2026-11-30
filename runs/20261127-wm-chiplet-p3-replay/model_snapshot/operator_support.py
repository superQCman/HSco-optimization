"""Pin exact observed operator support and role counts without generating a score."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

from cpu_cost import cpu_work
from mapping import gemm

run = Path(__file__).resolve().parents[1]
ir = json.loads((run / "workloads/tdmpc2_adarep/logical_ir.json").read_bytes())
pairs = defaultdict(list)
for op in ir["nodes"]:
    name = op["name"]
    if name.startswith("aten."):
        spec = gemm(name, [(p["shape"], p["dtype"]) for p in op["inputs"]], op["scalars"])
        pairs[name, "FP32 output-stationary GEMM" if spec else cpu_work(op)[0]].append((op, spec))
with (run / "OPERATOR_SUPPORT.csv").open("x", newline="") as out:
    writer = csv.writer(out)
    writer.writerow(["operator", "reference_occurrences", "shape_variants", "dtype", "implementation", "fallback",
                     "functional_test", "target_timing", "first_source_event", "status"])
    for (name, family), values in sorted(pairs.items()):
        spec = values[0][1]
        dtypes = sorted({p["dtype"] for op, _ in values for p in op["inputs"] + op["outputs"]})
        variants = set(tuple(tuple(p["shape"]) for p in op["inputs"] + op["outputs"]) for op, _ in values)
        if spec:
            contexts = sorted({(x.batch, x.m, x.n, x.k, x.bias) for _, x in values})
            shape_description = json.dumps(contexts)
            test = "both SRAM profiles pass GEMM and same-trace closed-loop comparisons in the common FP32 functional reference"
            fallback = "unsupported for unlisted GEMM forms"
        else:
            shape_description = f"{len(variants)} input/output tuples; exact shapes in logical_ir.json"
            test = "reference CUDA dispatch observed; target ISA implementation not independently executed"
            fallback = "single CPU lane for captured family only"
        writer.writerow([name, len(values), shape_description, "|".join(dtypes), family, fallback, test,
                         "uncalibrated", values[0][0]["event_id"], "modeled_structural"])
    writer.writerow(["AdaReP_history_threshold_and_branch", len(ir["semantics"]), "sliding window 10", "FP32 inputs and Python scalar",
                     "CPU monitor branch and fixed dispatch cycles", "CPU", "reference controller observed",
                     "uncalibrated", ir["semantics"][0]["visibility_event"], "modeled_structural"])
    writer.writerow(["out_of_scope_operator_or_GEMM_shape", None, "unseen", None, None, "unsupported",
                     "not_run", None, None, "unsupported"])
    writer.writerow(["Cosmos+WorldCache and WorldParticle", None, "audit_only", None, None, "unsupported",
                     "not_run in this evaluation", None, None, "unsupported"])
print("observed modeled operator forms", len(pairs), "covering", sum(map(len, pairs.values())), "ATen calls")
