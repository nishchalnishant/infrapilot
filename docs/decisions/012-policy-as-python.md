# 012. Policy rules as plain Python, after the LLM

**Status:** accepted (milestone 2)

## Context
Some requests must be refused no matter how they are phrased: public resources, large sizes in staging, prod resources without a cost-center tag. The LLM can be talked into anything (prompt injection), so the rules can't live in the prompt. They need to be deterministic, testable, and run on the typed, validated request.

## Decision
`policy.py` exposes `check(resource) -> list[Violation]`, a pure function of the validated Pydantic model. The `policy_check` node runs it after `validate` and before `render_tfvars`; any violation ends the run with outcome `reject` and every violation listed (not just the first), so the user can fix them all at once. Each `Violation` carries a stable rule id, the field it concerns and a one-sentence message. The modules also hard-code private access, so "public" is blocked twice: in policy (with a clear reason) and in Terraform (defence in depth).

## Alternatives
- **Rules in the system prompt.** Zero code, but not enforceable: one injected sentence can override it. Rejected.
- **OPA / Rego.** The industry standard for policy as code: policies live outside the app, can be shared across services and evaluated against the Terraform plan JSON itself. It adds a language, a binary and a JSON boundary for three rules. Worth it when policies are owned by another team, shared across tools, or must check the plan (computed values) rather than the request.
- **Checking the plan JSON instead of the request.** Catches anything a module might do, but runs after a slow `terraform plan` and gives worse error messages. Possible later as a second layer.

## Consequences
- Rules are fast, unit-tested (`tests/test_policy.py`) and reviewed like any other code.
- Adding a rule means a code change and a deploy; non-engineers can't edit policy. Revisit (OPA) if that becomes a requirement.
- The graph test `test_injection_cannot_bypass_policy` feeds a fake LLM that returns `public: true` and asserts the request is rejected and Terraform never runs.
