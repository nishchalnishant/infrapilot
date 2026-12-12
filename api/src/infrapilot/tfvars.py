"""Turn a validated request into terraform.tfvars.json content. Deterministic, no LLM.

The mapping is deliberately generic: request field name == stack variable name,
except for the few below. tests/test_tfvars.py checks every rendered key against
the stack's variables.tf, which is our guard against Python/Terraform drift.
"""

from typing import Any

from infrapilot.resources import ResourceRequest

# Fields that exist for routing or policy only and must never reach Terraform.
NOT_A_VARIABLE = {"resource_type", "public"}
RENAMED = {"region": "aws_region"}


def render_tfvars(resource: ResourceRequest) -> dict[str, Any]:
    data = resource.model_dump(mode="json", exclude=NOT_A_VARIABLE)
    return dict(sorted((RENAMED.get(k, k), v) for k, v in data.items()))
