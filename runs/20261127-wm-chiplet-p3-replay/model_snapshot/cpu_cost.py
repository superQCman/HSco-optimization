"""The explicitly covered ATen families and their uncalibrated CPU service models."""
from math import prod


OP_FAMILIES = {
    "metadata": "t view select expand unsqueeze slice transpose _unsafe_view squeeze split unbind lift_fresh empty empty_like",
    "elementwise": "mul add sub div rsub sign abs neg clamp relu nan_to_num",
    "special": "mish exp tanh pow log sqrt",
    "reduce": "native_layer_norm sum _softmax linalg_vector_norm max argmax",
    "data_movement": "cat copy_ _to_copy repeat stack",
    "indexing": "index index_select",
    "sampling": "randn_like randn randperm exponential_",
    "initialization": "zeros full linspace",
    "selection": "topk",
}
FAMILY = {name: family for family, names in OP_FAMILIES.items() for name in names.split()}
# Per logical element, assumed effective cycles for the current purpose and single CPU lane.
CYCLES_PER_UNIT = {"elementwise": 1, "special": 8, "reduce": 4, "data_movement": 1,
                   "indexing": 2, "sampling": 10, "initialization": 1, "selection": 2}


def numel(view):
    return prod(view["shape"])


def byte_count(views):
    return sum(numel(view) * view["item_bytes"] for view in views)


def cpu_work(row):
    op = row["name"].split(".")[1]
    family = FAMILY.get(op)
    if family is None:
        raise LookupError(f"unmodeled CPU operator {row['name']}")
    if family == "metadata":
        return family, 0, 0, 0
    inputs = row["inputs"]
    outputs = row["outputs"]
    reads = byte_count(inputs)
    writes = byte_count(outputs)
    use = max([numel(view) for view in inputs + outputs] or [0])
    if family == "indexing":
        reads = writes + byte_count(inputs[1:])
        use = max([numel(v) for v in inputs[1:] + outputs] or [0])
    if op in {"copy_", "exponential_"}:
        reads = byte_count(inputs[1:])
    if family == "selection":
        use *= max(1, int(row["scalars"]["k"]).bit_length())
    return family, use, reads, writes
