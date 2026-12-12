# 004. Terraform layout: modules + per-resource stacks, plans that run offline

**Status:** accepted (milestone 1)

## Context
The agent fills typed fields; it never writes Terraform (CLAUDE.md section 4). So we need fixed modules with a small, validated variable surface, and a root config that the `terraform_plan` node can copy into a sandbox and plan.

## Decision
- `infra/modules/<resource>/`: reusable module with strict `validation` blocks (enums for `environment` and `size`, regexes for names). Users pick a T-shirt size; the module maps it to an instance class.
- `infra/stacks/<resource>/`: a thin root config that configures the provider (ADR 003) and calls the module. `render_tfvars` writes `terraform.tfvars.json` here.
- Safety-critical settings are fixed in the module, not exposed as variables: `publicly_accessible = false`, `storage_encrypted = true`, the password managed in Secrets Manager. The policy_check node will enforce the same rules in Python; the module is the second lock.
- Required tags (`team`, `environment`, `managed-by`) are merged last, so user tags can't override them.
- The provider sets `skip_credentials_validation`, `skip_metadata_api_check` and `skip_requesting_account_id`. For resources that don't exist yet, plan then makes no API calls, so CI can plan without LocalStack.
- Plans are read with `terraform show -json`, never by scraping the human-readable output.

## Alternatives
- **One root config with all modules and `count` toggles.** Every plan would touch every module, and one bad module would break all requests.
- **Let the LLM generate HCL.** Flexible, but impossible to make safe or testable. Rejected outright.
- **Terragrunt.** Useful at scale for DRY backends; overkill for eight modules and local state.

## Consequences
- The integration test (now `api/tests/test_stack_plans.py`) copies `infra/` into a temp dir, plans, and asserts on the JSON. That is the prototype of the milestone 2 `terraform_plan` node.
- Data sources (e.g. looking up a default VPC) would force API calls during plan. Avoid them in modules, or accept that those plans need LocalStack.
- State is local and lives in the per-request sandbox for now. A remote backend is out of scope.
