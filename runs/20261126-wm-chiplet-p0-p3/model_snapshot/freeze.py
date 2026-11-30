import json
from pathlib import Path
from mapping import classify, digest

run = Path(__file__).resolve().parents[1]
cfg = run / "configs"
profiles = json.loads((cfg / "event_profiles.json").read_text())
scenario = json.loads((cfg / "TD_SCENARIO.json").read_text())
for name, override in profiles["profiles"].items():
    hw = {**profiles["hardware_fixed"], **override}
    policy = profiles["policy"]
    status, detail = classify(hw, policy)
    assert status == "valid", (status, detail)
    effective = {
        "hardware": hw, "policy": policy, "scenario": scenario,
        "model_version": profiles["model_version"], "parameter_version": profiles["parameter_version"],
        "fidelity": "analytic_event",
    }
    result = {"name": name, "hardware_hash": digest(hw), "policy_hash": digest(policy),
              "effective_config_hash": digest(effective), "legality": status,
              "legality_scope": detail, "effective": effective}
    with (cfg / f"effective_{name}.json").open("x") as output:
        json.dump(result, output, sort_keys=True, indent=2)
        output.write("\n")
    print(name, status, result["hardware_hash"], result["effective_config_hash"])
assert classify({**hw, "cpu_cores": 0}, policy)[0] == "invalid"
assert classify({**hw, "cpu_cores": 2}, policy)[0] == "unsupported"
