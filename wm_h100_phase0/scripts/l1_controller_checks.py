#!/usr/bin/env python3
"""Exercise controller boundaries in a CPU unit check outside natural samples."""

import json
from types import SimpleNamespace

import torch

from l1_episode import Replanner


class BoundaryModel:
    def encode(self, observation, _task):
        return observation

    def next(self, state, action, _task):
        return state + action


class BoundaryAgent:
    cfg = SimpleNamespace(horizon=3)
    device = torch.device("cpu")

    def __init__(self):
        self.model = BoundaryModel()
        self.invocations = 0

    def plan(self, observation, **kwargs):
        self.invocations += 1
        return torch.tensor([[0.1], [0.2], [0.3]])


def invoke(controller, step, state, reason):
    action, record = controller.act(torch.tensor([state]), step)
    assert torch.isfinite(action).all()
    assert record["reason"] == reason
    return record["reason"]


def main():
    args = SimpleNamespace(window=10, epsilon0=0.35, gamma=0.1, alpha_delta=0.2, alpha_l=0.2)
    agent = BoundaryAgent()
    controller = Replanner(agent, "adarep", args)
    sequence = [invoke(controller, 0, 0.0, "episode_reset"),
                invoke(controller, 1, 0.1, "reuse_suffix"),
                invoke(controller, 2, 0.3, "reuse_suffix"),
                invoke(controller, 3, 0.6, "plan_exhausted")]
    controller.nominal[controller.cursor] = torch.tensor([[float("nan")]])
    sequence.append(invoke(controller, 4, 0.7, "nonfinite_monitor"))
    assert not controller.deviations and not controller.sensitivities
    assert agent.invocations == 3
    reset = Replanner(agent, "adarep", args)
    assert reset.last_plan_step is None and reset.action_plan is None
    sequence.append(invoke(reset, 0, 0.0, "episode_reset"))
    print(json.dumps({"evidence_kind": "forced_cpu_boundary_unit_checks", "natural_sample": False,
                      "sequence": sequence, "actual_planner_invocations": agent.invocations,
                      "passed": True}, indent=2))


if __name__ == "__main__":
    main()
