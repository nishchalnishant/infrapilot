# 013. A per-request Terraform working directory and a saved plan file

**Status:** accepted (milestone 2)

## Context
`terraform_plan` runs real Terraform for untrusted-ish input. Concurrent requests must not share state or tfvars, a hung command must not hang the request, and the apply step (milestone 3) must apply exactly what the human approved.

## Decision
`TerraformRunner` copies `infra/` (without `.terraform` or state) into a fresh temp dir per request, writes `terraform.tfvars.json` (deterministic, from `tfvars.py`, never from the LLM), and runs `init`, `plan -out=plan.bin` and `show -json plan.bin` with `subprocess.run` (argv list, no shell), a timeout and `TF_IN_AUTOMATION=1`. Failures become a `TerraformError`, which the node turns into outcome `error` with the stderr tail. The workdir is kept so apply can use `plan.bin`. Nodes depend on a `PlanRunner` protocol, so graph tests use a fake runner and only `-m integration` tests run real Terraform.

## Alternatives
- **Terraform workspaces in one directory.** Less copying, but runs share `.terraform` and lock files, and a bad run can leak into the next.
- **Re-plan at apply time.** Simpler, but what gets applied may differ from what was approved if anything changed in between.
- **Run Terraform in a container per request.** Stronger isolation (filesystem, network); heavier and slower. Worth it before accepting arbitrary users.

## Consequences
- Each plan re-runs `terraform init` (about a minute without a provider cache). Set `TERRAFORM_PLUGIN_CACHE_DIR` to share downloads across runs.
- Workdirs accumulate in the temp dir; cleanup after apply or reject is milestone 3 work.
