"""Typed resource requests: the contract between the LLM and Terraform.

The LLM only ever fills these fields (extract_slots). `validate` builds one of these
models; `policy_check` and `render_tfvars` only accept a validated model. So nothing
reaches Terraform that didn't pass through here. See ADR 008.

The constraints mirror the Terraform module `validation` blocks on purpose: failing
here gives the user a clarifying question; failing in Terraform gives a stack trace.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class ResourceType(StrEnum):
    POSTGRES = "postgres"
    S3_BUCKET = "s3_bucket"


class Environment(StrEnum):
    DEV = "dev"
    STAGING = "staging"
    PROD = "prod"


class Size(StrEnum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class Region(StrEnum):
    # The allowed-regions policy is enforced here by the type, not by a rule:
    # a region outside this list can't even be represented.
    US_EAST_1 = "us-east-1"
    EU_WEST_1 = "eu-west-1"
    AP_SOUTH_1 = "ap-south-1"


# Same regexes as infra/modules/*/variables.tf.
Name = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{2,39}$")]
Team = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,39}$")]
TagKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,62}$")]


class ResourceRequest(BaseModel):
    """Fields every resource type shares."""

    # forbid: an LLM that invents a field ("iops": 9000) fails validation instead
    # of being silently dropped. frozen: nodes can't mutate a validated request.
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Name
    environment: Environment
    team: Team
    # A documented org default, not an LLM guess: users rarely say the region.
    region: Region = Region.US_EAST_1
    # The modules hard-code private access, so this field never reaches Terraform.
    # It exists so a request for public access is *represented* and policy_check
    # can reject it with a clear reason, instead of it vanishing silently.
    public: bool = False
    tags: dict[TagKey, str] = Field(default_factory=dict)


class PostgresRequest(ResourceRequest):
    resource_type: Literal[ResourceType.POSTGRES] = ResourceType.POSTGRES
    size: Size
    engine_version: Literal["15", "16", "17"] = "16"


class S3BucketRequest(ResourceRequest):
    resource_type: Literal[ResourceType.S3_BUCKET] = ResourceType.S3_BUCKET
    versioning: bool = False


MODELS: dict[ResourceType, type[ResourceRequest]] = {
    ResourceType.POSTGRES: PostgresRequest,
    ResourceType.S3_BUCKET: S3BucketRequest,
}
