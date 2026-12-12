# 008. Typed resource models are the contract between the LLM and Terraform

**Status:** accepted (milestone 2)

## Context
The LLM fills fields; it never writes Terraform (CLAUDE.md section 4). Something has to define which fields exist for each resource type, which values are legal, and what happens when the LLM returns something extra or wrong. The milestone 2 scope is two types, postgres and s3_bucket. Two is the smallest set that makes routing, per-type schemas (S3 has `versioning`, no `size`) and the "no public resources" rule all non-trivial. More types add volume, not new ideas, so they wait for the classifier milestone.

## Decision
- One Pydantic v2 model per resource type in `api/src/infrapilot/resources.py`, sharing a `ResourceRequest` base (`name`, `environment`, `team`, `region`, `public`, `tags`). `MODELS` maps `ResourceType` to the model class.
- `extra="forbid"`: an invented field fails validation instead of being silently dropped. `frozen=True`: nodes after `validate` can't mutate the request.
- Enums for environment, size, region and engine version; regexes for names copied from the Terraform `validation` blocks. Python fails first with a message we can turn into a clarifying question; Terraform validation stays as the backstop.
- Allowed regions are a type (the `Region` enum), not a policy rule: an illegal region can't be represented at all.
- `public: bool` exists even though no module accepts it. A request for public access must be *represented* so `policy_check` can reject it with a reason. Without the field, "make it public" would either fail as an unknown field (wrong outcome: looks like a bug, not a policy decision) or vanish silently (worse: the user thinks they got a public resource).
- `region` defaults to `us-east-1` as a documented org default. Other fields have no defaults when a wrong guess has a real cost (size, environment, team).

## Alternatives
- **JSON Schema files as the source of truth.** Language-neutral, but we'd write validation and a Python type separately. Pydantic exports the JSON schema for structured output from the same class.
- **One flat model with optional fields for every type.** Simpler dispatch, but `size` on an S3 bucket would be legal, and each type's required fields would be enforced by hand-written checks.
- **A discriminated union (`Annotated[Postgres | S3, Field(discriminator="resource_type")]`).** Elegant, but the classifier already picks the type before extraction, so we know which model to build. Explicit `MODELS[type]` is easier to read and test. Revisit if the LLM ever picks the type itself.

## Consequences
- Rules live in two places (Pydantic and the Terraform variables). Contract tests (`tests/test_resources.py`) and plan tests (`tests/test_stack_plans.py`) catch drift on each side, but nothing yet checks one against the other automatically.
- Adding a resource type means one model, one module, one stack, and one entry in `MODELS`. The registry test fails if the enum and the registry drift.
- The S3 stack sets `s3_use_path_style = true` so the milestone 3 apply against LocalStack works. Plan doesn't need it.
