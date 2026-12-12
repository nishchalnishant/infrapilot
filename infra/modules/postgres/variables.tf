variable "name" {
  description = "Short database name, e.g. payments-db. Becomes part of the instance identifier."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,39}$", var.name))
    error_message = "name must be 3-40 chars: lowercase letters, digits and hyphens, starting with a letter."
  }
}

variable "environment" {
  description = "Deployment environment."
  type        = string

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod."
  }
}

variable "team" {
  description = "Owning team, used for the required 'team' tag."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,39}$", var.team))
    error_message = "team must be lowercase letters, digits and hyphens."
  }
}

variable "size" {
  description = "T-shirt size. Maps to an instance class and storage in main.tf."
  type        = string

  validation {
    condition     = contains(["small", "medium", "large"], var.size)
    error_message = "size must be one of: small, medium, large."
  }
}

variable "engine_version" {
  description = "Major Postgres version."
  type        = string
  default     = "16"
}

variable "tags" {
  description = "Extra tags. Required tags (team, environment, managed-by) always win."
  type        = map(string)
  default     = {}
}
