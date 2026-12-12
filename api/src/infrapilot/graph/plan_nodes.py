"""render_tfvars and terraform_plan nodes."""

import tempfile
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from infrapilot.graph.state import GraphState, Outcome
from infrapilot.resources import MODELS
from infrapilot.terraform import PlanRunner, TerraformError
from infrapilot.tfvars import render_tfvars as render


def render_tfvars(state: GraphState) -> GraphState:
    resource = MODELS[state["resource_type"]].model_validate(state["resource"])
    return {"tfvars": render(resource)}


def make_terraform_plan(
    runner: PlanRunner, work_root: str | None = None
) -> Callable[[GraphState], GraphState]:
    def terraform_plan(state: GraphState) -> GraphState:
        # One directory per run; kept after the plan so apply can use plan.bin.
        workdir = Path(tempfile.mkdtemp(prefix="infrapilot-", dir=work_root))
        try:
            summary = runner.plan(str(state["resource_type"]), state["tfvars"], workdir)
        except TerraformError as e:
            return {"workdir": str(workdir), "outcome": Outcome.ERROR, "reason": str(e)}
        return {"workdir": str(workdir), "plan": asdict(summary), "outcome": Outcome.PLAN}

    return terraform_plan
