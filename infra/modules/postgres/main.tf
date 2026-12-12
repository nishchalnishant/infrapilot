locals {
  # Users pick a size, never a raw instance class. This keeps the LLM's job small
  # (fill one enum) and gives the cost table a fixed set of rows.
  sizes = {
    small  = { instance_class = "db.t3.micro", storage_gb = 20 }
    medium = { instance_class = "db.t3.medium", storage_gb = 50 }
    large  = { instance_class = "db.r6g.large", storage_gb = 200 }
  }

  is_prod = var.environment == "prod"

  required_tags = {
    team        = var.team
    environment = var.environment
    managed-by  = "infrapilot"
  }
}

resource "aws_db_instance" "this" {
  identifier     = "${var.environment}-${var.name}"
  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = local.sizes[var.size].instance_class

  allocated_storage = local.sizes[var.size].storage_gb
  storage_encrypted = true

  db_name  = replace(var.name, "-", "_")
  username = "infrapilot_admin"

  # The password lives in Secrets Manager, never in tfvars or state outputs.
  manage_master_user_password = true

  # Hard-coded on purpose. The policy_check node also rejects public databases;
  # this is the second lock on the same door (defence in depth).
  publicly_accessible = false

  backup_retention_period = local.is_prod ? 7 : 1
  deletion_protection     = local.is_prod
  skip_final_snapshot     = !local.is_prod

  # merge() gives later maps precedence, so required tags can't be overridden.
  tags = merge(var.tags, local.required_tags)
}
