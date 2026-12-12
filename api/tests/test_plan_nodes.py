from fakes import FakeRunner

from infrapilot.graph.plan_nodes import make_terraform_plan, render_tfvars
from infrapilot.graph.state import Outcome
from infrapilot.resources import ResourceType
from infrapilot.terraform import PlanSummary, TerraformError

RESOURCE = {
    "name": "payments-db",
    "environment": "dev",
    "team": "payments",
    "size": "small",
}
STATE = {"request": "x", "resource_type": ResourceType.POSTGRES}


def test_render_tfvars_node():
    out = render_tfvars({**STATE, "resource": RESOURCE})
    assert out["tfvars"]["aws_region"] == "us-east-1"
    assert "public" not in out["tfvars"]


def test_plan_node_success(tmp_path):
    runner = FakeRunner(
        PlanSummary(1, 0, 0, [{"address": "a", "type": "t", "actions": ["create"]}])
    )
    out = make_terraform_plan(runner, str(tmp_path))({**STATE, "tfvars": {"name": "x"}})
    assert out["outcome"] is Outcome.PLAN
    assert out["plan"]["add"] == 1
    assert runner.calls[0]["stack"] == "postgres"
    assert out["workdir"].startswith(str(tmp_path))


def test_plan_node_turns_terraform_error_into_outcome(tmp_path):
    runner = FakeRunner(error=TerraformError("init failed"))
    out = make_terraform_plan(runner, str(tmp_path))({**STATE, "tfvars": {}})
    assert out["outcome"] is Outcome.ERROR
    assert "init failed" in out["reason"]
