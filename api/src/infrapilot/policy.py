"""Policy rules that run in code after the LLM. [Nis writes this]

The LLM can be talked into anything; these rules can't. They take a request
that has already passed the strict Pydantic model, so every field is typed
and legal. Policy decides whether it is *allowed*.
"""

from dataclasses import dataclass

from infrapilot.resources import Environment, ResourceRequest, Size

# Stable rule ids. Tests, the UI and the eval suite key on these strings.
NO_PUBLIC = "no-public"
STAGING_MAX_SIZE = "staging-max-size"
PROD_COST_CENTER = "prod-cost-center"

REQUIRED_PROD_TAG = "cost-center"


@dataclass(frozen=True)
class Violation:
    rule: str  # one of the ids above
    field: str  # the request field the user would have to change
    message: str  # one sentence a human can act on


def check(resource: ResourceRequest) -> list[Violation]:
    """Return every violation, in the order the rules are listed above.

    An empty list means the request is allowed.
    """
    # ROUGH DRAFT by Claude, at Nis's request. Nis: rewrite or own it before commit.
    violations: list[Violation] = []

    if resource.public:
        violations.append(
            Violation(NO_PUBLIC, "public", "Public access is not allowed for any resource.")
        )

    # S3 has no size field, so read it defensively instead of special-casing types.
    if (
        resource.environment is Environment.STAGING
        and getattr(resource, "size", None) is Size.LARGE
    ):
        violations.append(
            Violation(STAGING_MAX_SIZE, "size", "Staging is limited to small or medium sizes.")
        )

    if (
        resource.environment is Environment.PROD
        and not resource.tags.get(REQUIRED_PROD_TAG, "").strip()
    ):
        violations.append(
            Violation(
                PROD_COST_CENTER,
                "tags",
                f"Production resources need a non-empty '{REQUIRED_PROD_TAG}' tag.",
            )
        )

    return violations
