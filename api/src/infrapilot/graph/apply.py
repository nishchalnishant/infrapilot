"""apply and cleanup nodes. Apply runs only after an explicit approval, only against
LocalStack (the runner refuses anything else), and applies the saved plan.bin, so what
runs is exactly what the approver saw."""

import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from infrapilot.graph.state import GraphState, Outcome
from infrapilot.terraform import APPLYABLE_STACKS, PlanRunner, TerraformError


def make_apply(runner: PlanRunner) -> Callable[[GraphState], GraphState]:
    def apply(state: GraphState) -> GraphState:
        # Idempotent: a re-run of this node (resume, retry) must not apply a second time.
        if state.get("applied"):
            return {}
        if state.get("approval") != "approved":  # belt and braces: routing already checks
            return {}
        stack = str(state["resource_type"])
        if stack not in APPLYABLE_STACKS:
            return {
                "outcome": Outcome.ERROR,
                "reason": f"Apply is not available for {stack}: LocalStack's free tier "
                f"doesn't cover it. Approved plan was not applied.",
            }
        try:
            runner.apply(stack, Path(state["workdir"]))
        except TerraformError as e:
            return {"outcome": Outcome.ERROR, "reason": str(e)}
        return {"applied": True, "outcome": Outcome.APPLIED}

    return apply


def remove_workdir(workdir: str | None, work_root: str | None = None) -> None:
    """Delete a run's directory. Refuses anything that isn't one of ours."""
    if not workdir:
        return
    path = Path(workdir).resolve()
    root = Path(work_root).resolve() if work_root else Path(tempfile.gettempdir()).resolve()
    if path.parent != root or not path.name.startswith("infrapilot-"):
        return
    shutil.rmtree(path, ignore_errors=True)


def make_cleanup(work_root: str | None = None) -> Callable[[GraphState], GraphState]:
    def cleanup(state: GraphState) -> GraphState:
        remove_workdir(state.get("workdir"), work_root)
        return {}

    return cleanup
