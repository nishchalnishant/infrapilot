locals {
  is_prod = var.environment == "prod"

  required_tags = {
    team        = var.team
    environment = var.environment
    managed-by  = "infrapilot"
  }
}

resource "aws_s3_bucket" "this" {
  # Max 48 chars (7 + 1 + 40), inside S3's 63-char limit.
  bucket = "${var.environment}-${var.name}"

  # Non-prod buckets can be torn down even with objects in them.
  force_destroy = !local.is_prod

  tags = merge(var.tags, local.required_tags)
}

# Hard-coded on purpose, like publicly_accessible on postgres: there is no variable
# that can make a bucket public. policy_check rejects public requests too.
resource "aws_s3_bucket_public_access_block" "this" {
  bucket = aws_s3_bucket.this.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  bucket = aws_s3_bucket.this.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "this" {
  bucket = aws_s3_bucket.this.id

  versioning_configuration {
    # "Disabled" is only valid on a bucket that never had versioning on.
    status = var.versioning ? "Enabled" : "Suspended"
  }
}
