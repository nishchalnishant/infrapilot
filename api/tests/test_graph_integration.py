"""Request in, plan out: the full graph with a fake LLM and real `terraform plan` (offline)."""

import shutil

import pytest
from fakes import FakeLLM

from infrapilot.graph.build import build_graph
from infrapilot.graph.state import Outcome
from infrapilot.terraform import TerraformRunner

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("terraform") is None, reason="terraform not installed"),
]


@pytest.mark.parametrize(
    ("request_text", "slots", "address"),
    [
        (
            "Postgres in staging for payments, small",
            {"name": "payments-db", "environment": "staging", "team": "payments", "size": "small"},
            "module.postgres.aws_db_instance.this",
        ),
        (
            "an s3 bucket in dev for the payments team",
            {"name": "payments-files", "environment": "dev", "team": "payments"},
            "module.s3_bucket.aws_s3_bucket.this",
        ),
    ],
)
def test_request_in_plan_out(tmp_path, request_text, slots, address):
    graph = build_graph(FakeLLM(slots), TerraformRunner(), threshold=0.7, work_root=str(tmp_path))
    final = graph.invoke({"request": request_text})
    assert final["outcome"] is Outcome.PLAN, final.get("reason")
    assert final["plan"]["add"] >= 1
    assert address in [r["address"] for r in final["plan"]["resources"]]
