# Root stack: wires the s3_bucket module to an AWS provider pointed at LocalStack.
# The agent's render_tfvars node writes terraform.tfvars.json next to this file
# (in a per-request copy), then terraform_plan runs init + plan here.

terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region     = var.aws_region
  access_key = "test"
  secret_key = "test"

  # These three skips mean plan makes no AWS API calls for new resources,
  # so plans work in CI with no LocalStack running (ADR 004).
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true

  # LocalStack serves S3 at localhost:4566/<bucket>, not <bucket>.localhost.
  s3_use_path_style = true

  # Every service the InfraPilot modules use goes to LocalStack, never to AWS.
  endpoints {
    ec2            = var.localstack_endpoint
    elasticache    = var.localstack_endpoint
    iam            = var.localstack_endpoint
    rds            = var.localstack_endpoint
    route53        = var.localstack_endpoint
    s3             = var.localstack_endpoint
    secretsmanager = var.localstack_endpoint
    sqs            = var.localstack_endpoint
    sts            = var.localstack_endpoint
  }
}

module "s3_bucket" {
  source = "../../modules/s3_bucket"

  name        = var.name
  environment = var.environment
  team        = var.team
  versioning  = var.versioning
  tags        = var.tags
}
